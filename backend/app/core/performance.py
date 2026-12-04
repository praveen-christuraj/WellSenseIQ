"""ASGI middleware for the performance trio: budgets, scale-safety, invalidation.

The cache itself is spent *inside* the routes (``app.services.cache.cached_read``)
after the caller has been authenticated and their capability checked, so a cached
payload can never outlive a sign-out and no middleware has to re-implement
``current_user``. This module owns the two jobs that genuinely belong at the edge
of the application:

1. :class:`RequestBudgetMiddleware` — classify the path, resolve the caller from
   its bearer token, spend a budget unit and attach ``X-RateLimit-*`` headers.
   Over budget it answers **429 + ``Retry-After``** in the same ``{"detail": …}``
   shape as every other failure, so the existing pop-up explains it.
2. :class:`CacheInvalidationMiddleware` — after a successful non-safe request,
   clear the scopes its module affects. Constant-time, no I/O.

Credential routes (``/api/v1/auth/``) are exempt: they keep their existing
database ledger, account lockout and Nginx zones. Loopback clients (the container
health probe, the test client) never spend a person's budget, and the ``test``
environment is exempt entirely so the test suite is unaffected.
"""
from __future__ import annotations

import logging
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings
from app.services import cache as cache_service

log = logging.getLogger("app.performance")

API_PREFIX = "/api/v1"

#: Paths a budget must never block: the health probe, documentation, and the
#: credential routes that already have their own ledger.
_EXEMPT_PREFIXES = ("/api/health", "/docs", "/redoc", "/openapi.json", "/api/v1/auth/")
_LOOPBACK = {"127.0.0.1", "::1", "testclient"}

#: Prefixes whose writes invalidate the costing projection. The paths are the
#: real router prefixes (see ``app/main.py``); a new router must be added here,
#: which is deliberate: invalidation that guesses is worse than invalidation that
#: is coarse.
_COSTING_PREFIXES = (
    "/afe", "/daily-cost", "/rig-well", "/invoice-processing", "/costing-sets",
    "/record-templates", "/master-data", "/sow-adjustment", "/mud-cost", "/cost-reconciliation",
    "/lih-cost", "/fuel-cost", "/ndt-inspections", "/cost-intelligence",
    "/report-builder", "/catalogue",
)


def _bearer_claims(request: Request) -> dict | None:
    """Decode the bearer token without trusting anything else about the request.

    A malformed or expired token yields ``None``; the route's own dependency then
    answers 401 as it always did. Decoding here only decides *whose* budget is
    spent.
    """
    header = request.headers.get("authorization") or ""
    if not header.lower().startswith("bearer "):
        return None
    token = header[7:].strip()
    if not token:
        return None
    try:
        from app.core.security import decode_access_token

        return decode_access_token(token)
    except Exception:  # noqa: BLE001 - any decode failure means "anonymous"
        return None


def invalidate_for(method: str, path: str) -> int:
    """Clear the scopes a completed write can have changed.

    A write to one module legitimately moves both dashboards (the portfolio view
    reads costing *and* operations), so the rule is coarse and explicit: any
    costing write clears ``costing`` and ``shared``; any operations write clears
    ``operations`` and ``shared``.
    """
    if not path.startswith(API_PREFIX) or method.upper() in {"GET", "HEAD", "OPTIONS"}:
        return 0
    stripped = path.removeprefix(API_PREFIX)
    removed = 0
    if stripped.startswith(_COSTING_PREFIXES):
        removed += cache_service.response_cache.invalidate("costing", "shared")
    if stripped.startswith("/operations"):
        removed += cache_service.response_cache.invalidate("operations", "shared")
    return removed


class RequestBudgetMiddleware(BaseHTTPMiddleware):
    """Per-principal request budgets with a concurrency guard.

    A single place no router can forget. It speaks for *authenticated* traffic;
    anonymous traffic is the credential routes' and Nginx's business.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        settings = get_settings()
        path = request.url.path
        if (
            getattr(settings, "rate_limit_disabled", False)
            or settings.environment == "test"
            or request.method == "OPTIONS"
            or path.startswith(_EXEMPT_PREFIXES)
            or not path.startswith(API_PREFIX)
        ):
            return await call_next(request)

        claims = _bearer_claims(request)
        if claims is None:
            return await call_next(request)

        client = request.client.host if request.client else ""
        if client in _LOOPBACK:
            # The container probe, a local browser and the test client never
            # spend a person's budget.
            return await call_next(request)

        bucket = cache_service.bucket_for(path.removeprefix(API_PREFIX))
        key = f"{cache_service.principal_key(settings.secret_key, str(claims.get('sub', '')))}:{bucket}"
        retry_after = cache_service.request_budget.take(key, bucket)
        if retry_after is not None:
            log.warning("Request budget exceeded: bucket=%s user=%s path=%s", bucket, claims.get("sub"), path)
            return JSONResponse(
                status_code=429,
                content={
                    "detail": (
                        f"This account is making too many {bucket} requests. "
                        f"Wait {retry_after} second{'s' if retry_after != 1 else ''} and try again. "
                        "If a page is polling by itself, close the extra tabs."
                    )
                },
                headers={"Retry-After": str(retry_after)},
            )
        try:
            response = await call_next(request)
        finally:
            cache_service.request_budget.release(key)
        limit, concurrency = cache_service.BUDGETS.get(bucket, cache_service.BUDGETS["read"])
        response.headers["X-RateLimit-Bucket"] = bucket
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Concurrency"] = str(concurrency)
        return response


class CacheInvalidationMiddleware(BaseHTTPMiddleware):
    """Invalidate after a successful write, never before it.

    A 2xx on a non-safe method is the only signal needed. The sweep is a
    dictionary scan, so it adds no measurable latency to the write itself.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        response = await call_next(request)
        if 200 <= response.status_code < 300:
            invalidate_for(request.method, request.url.path)
        return response
