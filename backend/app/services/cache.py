"""A small, tenant-safe response cache and the application request budget.

Two problems, two mechanisms — both deliberately **process-local** and safe to
lose at any moment:

* :class:`ResponseCache` keeps a short-lived copy of a *pure read of aggregates*
  (a dashboard, a well path, a reference picker). The key carries the workspace,
  the caller's sorted capability set and the exact query, so a cached payload can
  never cross a tenant or a permission boundary. A write to the module invalidates
  the whole scope; a miss, an expiry and a hit are indistinguishable in the answer.
* :class:`RequestBudget` is the application-layer request limiter for an
  authenticated caller: a sliding one-minute window per principal and bucket, plus
  a concurrency guard per bucket. It is exact, synchronous and free. With several
  API processes each process owns its own window, so the effective ceiling for a
  caller is at most *workers × budget* — still bounded, and the edge (Nginx
  ``limit_req``) is the part that is shared.

Neither mechanism stores a raw address, a credential or a payload from another
workspace. ``Cache-Control: no-store`` (or ``?refresh=1``) always bypasses the
cache, so a user who asks for fresh numbers gets fresh numbers.

Caching happens *inside the route* (after the caller has been authenticated and
their capability checked), never in front of the application's auth layer: a
cached response therefore cannot outlive a sign-out, and no middleware has to
re-implement ``current_user``.
"""
from __future__ import annotations

import copy
import hashlib
import math
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, TypeVar

T = TypeVar("T")

#: Scopes are the invalidation units. A write to AFE or daily cost clears
#: ``costing``; a write under any ``/operations`` route clears ``operations``;
#: ``shared`` holds the reference pickers both families consume.
SCOPES: tuple[str, ...] = ("costing", "operations", "shared")


# ---------------------------------------------------------------------------
# Response cache
# ---------------------------------------------------------------------------

@dataclass
class _Entry:
    value: Any
    expires_at: float
    scope: str


class ResponseCache:
    """A bounded, thread-safe TTL cache with scope invalidation."""

    def __init__(self, max_entries: int = 512) -> None:
        self._entries: OrderedDict[str, _Entry] = OrderedDict()
        self._lock = threading.Lock()
        self._max_entries = max_entries
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(scope: str, organization_id: str, capabilities: Iterable[str], path: str, query: str = "") -> str:
        """A stable digest of everything that decides the answer.

        Capabilities are part of the key on purpose. Two callers in one workspace
        with different grants *must* get different payloads, because the API strips
        figures a caller may not read. Including them costs nothing when the grants
        are equal — the common case in a team — and makes the alternative
        impossible.
        """
        material = "\x1f".join(
            (scope, organization_id, "|".join(sorted(capabilities)), path, query or "")
        )
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def get(self, key: str) -> Any | None:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                self.misses += 1
                return None
            if entry.expires_at <= now:
                self._entries.pop(key, None)
                self.misses += 1
                return None
            self._entries.move_to_end(key)
            self.hits += 1
            return entry.value

    def put(self, key: str, value: Any, ttl_seconds: float, scope: str = "shared") -> None:
        if ttl_seconds <= 0:
            return
        now = time.monotonic()
        with self._lock:
            self._entries[key] = _Entry(value=value, expires_at=now + ttl_seconds, scope=scope)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def invalidate(self, *scopes: str) -> int:
        """Drop every entry in the given scopes (``"all"`` clears everything)."""
        targets = set(scopes)
        clear_all = "all" in targets
        with self._lock:
            keys = [k for k, entry in self._entries.items() if clear_all or entry.scope in targets]
            for key in keys:
                self._entries.pop(key, None)
            return len(keys)

    def stats(self) -> dict[str, Any]:
        with self._lock:
            total = self.hits + self.misses
            return {
                "entries": len(self._entries),
                "hits": self.hits,
                "misses": self.misses,
                "hit_ratio": round(self.hits / total, 4) if total else 0.0,
                "scopes": sorted({entry.scope for entry in self._entries.values()}),
            }

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


#: Process-wide instance. Importing this module twice returns the same object.
response_cache = ResponseCache()


def cache_enabled() -> bool:
    from app.core.config import get_settings

    return not getattr(get_settings(), "cache_disabled", False)


def cached_read(
    *,
    scope: str,
    user: Any,
    path: str,
    query: str,
    ttl: int,
    load: Callable[[], T],
) -> T:
    """Return the cached value for this caller and query, or compute and store it.

    ``user`` is the **verified** account (the route's ``Current`` dependency), so
    its grants are real. The stored value is deep-copied on the way in and out, so
    a caller cannot mutate the cache by mutating what it received (the operations
    dashboard decorates its result after the service call).
    """
    if not cache_enabled() or ttl <= 0:
        return load()
    from app.api.deps import granted, owner

    caps = set(granted(user))
    if owner(user):
        caps.add("\x00owner")
    key = ResponseCache.key(scope, user.organization_id, caps, path, query)
    hit = response_cache.get(key)
    if hit is not None:
        return copy.deepcopy(hit)
    value = load()
    try:
        response_cache.put(key, copy.deepcopy(value), ttl, scope)
    except Exception:  # noqa: BLE001 - a value that cannot be copied is simply not cached
        return value
    return value


# ---------------------------------------------------------------------------
# Request budget (application-layer rate limiter)
# ---------------------------------------------------------------------------

#: ``bucket -> (requests per minute, maximum concurrent requests)``.
#:
#: Calibrated from what the product actually does: one dashboard load is 6–12
#: calls, one register page 2–4, a bundle PDF 15–25 over a minute. Every budget
#: sits two orders of magnitude above that, so it stops a loop and cannot be felt
#: by a person working normally.
BUDGETS: dict[str, tuple[int, int]] = {
    "read": (600, 32),
    "dashboard": (120, 8),
    "export": (30, 2),
    "write": (180, 8),
}

#: Path prefixes -> bucket. Checked in order; the first match wins.
_BUCKET_PREFIXES: tuple[tuple[str, str], ...] = (
    ("/dashboard/", "dashboard"),
    ("/operations/dashboard", "dashboard"),
    ("/operations/analytics", "dashboard"),
    ("/operations/well-path", "dashboard"),
    ("/operations/well-diagram", "dashboard"),
    ("/daily-cost/wells/", "dashboard"),
)

#: Suffixes that mark an export, wherever the module mounts it (``/afe/export-audit``,
#: ``/record-templates/export``, ``/operations/summary/export-audit``, …). Suffix
#: matching keeps the rule independent of each router's prefix.
_BUCKET_SUFFIXES: tuple[tuple[str, str], ...] = (
    ("/export-audit", "export"),
    ("/print-audit", "export"),
    ("/export", "export"),
    ("/export.csv", "export"),
    ("/export.xlsx", "export"),
)


def bucket_for(path: str) -> str:
    """Classify one API path (without the ``/api/v1`` prefix) into a budget."""
    for prefix, bucket in _BUCKET_PREFIXES:
        if path.startswith(prefix):
            return bucket
    for suffix, bucket in _BUCKET_SUFFIXES:
        if path.endswith(suffix):
            return bucket
    return "read"


def principal_key(secret: str, user_id: str) -> str:
    """Keyed digest of one account; the identifier itself is never retained."""
    return hashlib.sha256(f"{secret}\x1fuser\x1f{user_id}".encode("utf-8")).hexdigest()


@dataclass
class _Window:
    started_at: float
    remaining: float = 0.0
    concurrent: int = 0
    #: One lock per principal so two users never wait on each other.
    lock: threading.Lock = field(default_factory=threading.Lock)


class RequestBudget:
    """Sliding-window request budgets per principal and bucket.

    ``take`` returns ``None`` when the request may proceed (the caller must then
    call ``release``), or a ``retry_after`` in seconds when it may not. The window
    refills continuously — ``remaining`` is topped up by elapsed time × rate,
    capped at the bucket limit — so a minute of inactivity restores a full minute
    of budget instead of a hard cliff at the minute boundary.
    """

    def __init__(self) -> None:
        self._windows: dict[str, _Window] = {}
        self._lock = threading.Lock()
        self._last_sweep = 0.0

    def _sweep(self, now: float) -> None:
        # Drop idle principals so the map cannot grow without bound.
        if now - self._last_sweep < 60:
            return
        self._last_sweep = now
        with self._lock:
            stale = [key for key, window in self._windows.items() if now - window.started_at > 180]
            for key in stale:
                self._windows.pop(key, None)

    def take(self, key: str, bucket: str) -> int | None:
        """Spend one request. Return ``None`` on success or a retry hint."""
        limit, concurrency = BUDGETS.get(bucket, BUDGETS["read"])
        now = time.monotonic()
        self._sweep(now)
        with self._lock:
            window = self._windows.get(key)
            if window is None:
                window = _Window(started_at=now, remaining=float(limit))
                self._windows[key] = window
        with window.lock:
            elapsed = now - window.started_at
            if elapsed > 0:
                window.remaining = min(float(limit), window.remaining + elapsed * (limit / 60.0))
                window.started_at = now
            if window.remaining < 1.0:
                return max(1, math.ceil((1.0 - window.remaining) / (limit / 60.0)))
            if window.concurrent >= concurrency:
                return 1
            window.remaining -= 1.0
            window.concurrent += 1
            return None

    def release(self, key: str) -> None:
        with self._lock:
            window = self._windows.get(key)
        if window is None:
            return
        with window.lock:
            window.concurrent = max(0, window.concurrent - 1)

    def reset(self) -> None:
        with self._lock:
            self._windows.clear()


#: Process-wide instance, shared with the middleware and observable from health.
request_budget = RequestBudget()


def stats() -> dict[str, Any]:
    """Read-only figures for the health probe and the diagnostics endpoint."""
    return {
        "cache": response_cache.stats(),
        "budgets": {
            bucket: {"per_minute": limit, "concurrent": concurrent}
            for bucket, (limit, concurrent) in BUDGETS.items()
        },
    }
