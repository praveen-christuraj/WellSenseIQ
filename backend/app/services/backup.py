"""Backup & Recovery service.

Design decisions, and why they differ from a plain ``pg_dump``:

* **Portable archives.** A backup is a gzip-compressed JSON-lines file written
  through SQLAlchemy from the workspace's own scoped tables. It restores on
  SQLite and on PostgreSQL alike, needs no PostgreSQL client tools on the API
  host. Workspace backups use the Database Browser's tenant scopes as a
  baseline, with a backup-only scope for the workflow task and event tables.
* **Column-wise manifest.** Per-table row counts live in
  ``backup_job_tables`` / ``backup_validation_tables``; the file itself is the
  only place a per-row payload exists.
* **Two-person restore.** Request → approval (second capability) → validation
  (checksum + schema fit + a savepoint dry run that is always rolled back) →
  execution (typed confirmation, automatic pre-restore safety backup, one
  transaction).
* **The audit trail is never replaced.** ``audit_logs`` and the backup module's
  own tables are excluded from the replace phase, so the record of who did
  what survives a restore. Sessions are never archived, so every user signs in
  again after a restore.
* **Full-database scope is single-tenant only.** Returning another tenant's
  rows through a workspace-scoped download permission would cross a tenant
  boundary, so a deployment with more than one workspace is refused.

Timestamps are UTC (the whole application stores UTC).
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import zlib
import contextlib
import base64
import gzip
import hashlib
import hmac
import io
import json
import logging
import math
import binascii
import errno
import os
import shutil
import stat
import threading
import time
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import UUID

from sqlalchemy import (
    JSON, Boolean, Date, DateTime, Float, Integer, Numeric, String, Text, Time,
    bindparam, cast, delete, func, select, text, update,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal, engine as default_engine
from app.core.version import API_VERSION
from app.core.migrations import current_revision
from app.models import (
    BackupJob,
    BackupJobTable,
    BackupRestoreRequest,
    BackupSettings,
    BackupValidation,
    BackupValidationTable,
    Organization,
    User,
)
from app.services import audit
from app.services.database_browser import _scope_for, browsable_tables, module_group, reflect

log = logging.getLogger("app.backup")

ARCHIVE_KIND = "wellcostiq-backup"
ARCHIVE_FORMAT_VERSION = 1
ARCHIVE_SUFFIX = ".jsonl.gz"
CHUNK_ROWS = 500
MAX_ARCHIVE_BYTES = 4 * 1024 * 1024 * 1024  # refuse to read a file bigger than 4 GiB
RESTORE_CONFIRM_PREFIX = "RESTORE"
# Never archived: migration bookkeeping, sessions (users must sign in again),
# credential material (password hashes/history, reset codes and attempt ledgers)
# and this module's own history. An archive is a *business data* copy; it must not
# become a portable credential dump, and restoring it must never roll an account's
# password or role assignments back to an older, weaker state.
CREDENTIAL_TABLES = frozenset({
    "users", "roles", "permissions", "user_roles", "role_permissions",
    "password_history", "password_reset_requests", "password_reset_attempts",
    "refresh_sessions",
})
EXCLUDED_TABLES = frozenset({"alembic_version"}) | CREDENTIAL_TABLES
EXCLUDED_PREFIXES = ("backup_",)
WORKFLOW_TASKS = "workflow_tasks"
WORKFLOW_TASK_EVENTS = "workflow_task_events"
# Manifest scope label distinguishes an authoritative empty task set from the
# zero rows written by old workspace archives using the Browser's personal filter.
WORKFLOW_TASK_SCOPE = "workspace workflow tasks"
# Replaced by neither the delete nor the insert phase of a restore:
# * audit_logs — the trail of who did what must survive (and record) a restore;
# * organizations — the tenant anchor itself. Restoring it would cascade-delete
#   this module's own history through the workspace foreign key, and an archive
#   is never allowed to rewrite which workspace it belongs to.
PRESERVED_TABLES = frozenset({"audit_logs", "organizations"}) | CREDENTIAL_TABLES
PENDING_REQUEST_STATUSES = ("pending_approval", "approved", "validation_running", "validated", "restore_running")
PROTECTED_REQUEST_STATUSES = PENDING_REQUEST_STATUSES + ("validation_failed", "restore_failed")
RUNNING_JOB_STATUSES = ("pending", "running")
SCHEDULE_MODES = ("minutes", "hours", "daily", "weekly")


class BackupError(Exception):
    """A rejected operation, carrying the HTTP status the router should answer."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


# ---------------------------------------------------------------------------
# Paths and small helpers
# ---------------------------------------------------------------------------


def _configured_root() -> Path:
    """The configured archive root. Only folders beneath it are ever writable."""
    configured = (get_settings().backup_directory or os.getenv("BACKUP_DIRECTORY", "")).strip()
    root = Path(configured).expanduser() if configured else Path.cwd() / "backups"
    return Path(os.path.abspath(root))


def backup_root() -> Path:
    root = _configured_root()
    with _directory_fd(root, create=True):
        return root


def folder_name(settings: BackupSettings | None, slug: str) -> str:
    """Safe, per-workspace folder; a caller-supplied name can never escape the root."""
    candidate = (settings.backup_directory if settings else "") or slug or "workspace"
    candidate = "".join(character for character in candidate if character.isalnum() or character in "-_ ").strip()
    return candidate.replace(" ", "-")[:80] or "workspace"


@contextlib.contextmanager
def _directory_fd(directory: Path, *, create: bool = False):
    """Pin the directory from / down, refusing links and untrusted writers."""
    root = _configured_root()
    if not directory.is_relative_to(root) or ".." in directory.parts or root == Path("/"):
        raise BackupError(422, "The backup directory is outside the configured location.")
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        raise BackupError(503, "Secure backup writes need POSIX directory handles.")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    current = os.open("/", flags)
    try:
        for index, part in enumerate(directory.parts[1:], 1):
            try:
                child = os.open(part, flags, dir_fd=current)
            except FileNotFoundError:
                if not create:
                    raise
                with contextlib.suppress(FileExistsError):
                    os.mkdir(part, mode=0o700, dir_fd=current)
                child = os.open(part, flags, dir_fd=current)
            os.close(current)
            current = child
            if index >= len(root.parts) - 1:
                info = os.fstat(current)
                if info.st_uid not in (os.geteuid(), 0) or info.st_mode & 0o022:
                    raise BackupError(422, "The backup folder must be owned by the service or root and restrict writes.")
                if create and index == len(directory.parts) - 1 and directory != root:
                    if info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) != 0o700:
                        os.fchmod(current, 0o700)
        yield current
    finally:
        os.close(current)


def _exclusive_file(parent: int, name: str):
    if name in {"", ".", ".."} or "/" in name:
        raise BackupError(422, "Invalid archive filename.")
    fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
    return os.fdopen(fd, "w+b")


def private_temp_file(directory: Path):
    """Unlink before any data is written. Closing the descriptor releases storage."""
    with _directory_fd(directory, create=True) as parent:
        name = ".tmp-" + os.urandom(16).hex()
        handle = _exclusive_file(parent, name)
        try:
            os.unlink(name, dir_fd=parent)
            if os.fstat(handle.fileno()).st_nlink:
                raise BackupError(409, "Backup temporary file could not be isolated.")
        except BaseException:
            handle.close()
            raise
        return handle


def probe_directory(directory: Path) -> None:
    with private_temp_file(directory) as probe:
        probe.write(b"ok")
        probe.flush()


@dataclass(frozen=True)
class _Snapshot:
    """Anonymous file reused in sequential, bounded passes."""
    handle: io.BufferedRandom


def archive_directory(settings: BackupSettings | None, slug: str, organization_id: str) -> Path:
    directory = _configured_root() / "workspaces" / str(UUID(organization_id)) / folder_name(settings, slug)
    with _directory_fd(directory, create=True):
        return directory


def _matches(parent, name, identity):
    try:
        current = os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return os.path.samestat(current, identity)


def _discard_created(path: Path, identity: os.stat_result) -> None:
    """Do not delete an earlier job's file when exclusive creation failed."""
    try:
        with _directory_fd(path.parent) as parent:
            if _matches(parent, path.name, identity):
                os.unlink(path.name, dir_fd=parent)
    except (BackupError, OSError):
        log.warning("Failed to clean up an incomplete archive")


@dataclass
class _Publication:
    handle: io.BufferedRandom
    identity: os.stat_result | None = None
    checksum: str = ""


@contextlib.contextmanager
def _publish_archive(path: Path):
    """Exclusive staging and no-clobber publish through the same pinned folder."""
    partial = path.name + ".partial"
    with _directory_fd(path.parent, create=True) as parent:
        with _exclusive_file(parent, partial) as raw:
            initial = os.fstat(raw.fileno())
            artifact = _Publication(raw)
            try:
                yield artifact
                raw.flush()
                os.fsync(raw.fileno())
                raw.seek(0)
                artifact.checksum = hashlib.file_digest(raw, "sha256").hexdigest()
                if not _matches(parent, partial, initial) or os.fstat(raw.fileno()).st_nlink != 1:
                    raise BackupError(409, "Archive staging identity changed.")
                try:
                    os.link(partial, path.name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
                    artifact.identity = os.fstat(raw.fileno())
                except FileExistsError as error:
                    raise BackupError(409, "An archive already exists at this unique destination.") from error
                except OSError as error:
                    if error.errno not in {errno.EPERM, errno.EOPNOTSUPP, errno.ENOTSUP}:
                        raise
                    # Some mounted volumes do not support hard links.
                    with _exclusive_file(parent, path.name) as target:
                        artifact.identity = os.fstat(target.fileno())
                        raw.seek(0)
                        shutil.copyfileobj(raw, target)
                        target.flush()
                        os.fsync(target.fileno())
                        artifact.identity = os.fstat(target.fileno())
                if not _matches(parent, path.name, artifact.identity):
                    raise BackupError(409, "Published archive identity changed.")
            except BaseException:
                if artifact.identity is not None and _matches(parent, path.name, artifact.identity):
                    os.unlink(path.name, dir_fd=parent)
                raise
            finally:
                if _matches(parent, partial, initial):
                    os.unlink(partial, dir_fd=parent)


def ensure_within_root(path: Path) -> Path:
    """Reject traversal and aliases. Each I/O operation walks the directories again."""
    root = _configured_root()
    if not path.is_relative_to(root) or path == root or ".." in path.parts or path.is_symlink():
        raise BackupError(422, "Invalid backup file location.")
    if path.exists() and not path.is_file():
        raise BackupError(422, "The backup file must be a regular file.")
    return path


def open_archive_read(path: Path | _Snapshot):
    """Read an anonymous snapshot or a regular file beneath the backup root."""
    if isinstance(path, _Snapshot):
        path.handle.flush()
        duplicate = os.fdopen(os.dup(path.handle.fileno()), "rb")
        duplicate.seek(0)
        return duplicate
    safe = ensure_within_root(path)
    with _directory_fd(safe.parent) as parent:
        fd = os.open(safe.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=parent)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise BackupError(422, "The backup file must be a regular file.")
    return os.fdopen(fd, "rb")


def unlink_archive(path: Path, *, missing_ok: bool = True) -> None:
    """Unlink under the configured root without following a swapped symlink."""
    safe = ensure_within_root(path)
    try:
        with _directory_fd(safe.parent) as parent:
            os.unlink(safe.name, dir_fd=parent)
    except FileNotFoundError:
        if not missing_ok:
            raise


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open_archive_read(path) as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


@contextlib.contextmanager
def verified_archive_snapshot(path: Path, expected_checksums: tuple[str, ...]):
    """Copy a no-follow opened archive into a private snapshot while hashing it.

    Restore parsing uses this exact snapshot, not a path reopened after checksum
    verification, closing the hash/parse TOCTOU window without loading the archive
    into memory.
    """
    digest = hashlib.sha256()
    size = 0
    with private_temp_file(_configured_root() / ".restore-staging") as target:
        with open_archive_read(path) as source:
            while block := source.read(1024 * 1024):
                size += len(block)
                if size > ARCHIVE_POLICY.compressed_bytes:
                    raise _invalid_archive()
                digest.update(block)
                target.write(block)
        actual = digest.hexdigest()
        if not expected_checksums or any(not hmac.compare_digest(actual, expected) for expected in expected_checksums):
            raise BackupError(409, "The archive changed after approval or validation.")
        target.flush()
        yield _Snapshot(target)


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes; everything in this app is stored as UTC."""
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def display_name(user: User | None) -> str:
    if user is None:
        return "System scheduler"
    return user.full_name or user.email


def workspace_slug(db: Session, organization_id: str) -> str:
    organization = db.get(Organization, organization_id)
    return organization.slug if organization else organization_id


def organization_count(db: Session) -> int:
    return int(db.scalar(select(func.count()).select_from(Organization)) or 0)


def next_number(db: Session, model, column, organization_id: str, prefix: str) -> str:
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    stem = f"{prefix}-{today}-"
    used = db.scalars(select(column).where(model.organization_id == organization_id, column.like(f"{stem}%"))).all()
    highest = 0
    for value in used:
        tail = str(value).rsplit("-", 1)[-1]
        if tail.isdigit():
            highest = max(highest, int(tail))
    return f"{stem}{highest + 1:04d}"


def calculate_next_run(settings: BackupSettings, from_time: datetime | None = None) -> datetime | None:
    """The next scheduled run in UTC, or None when the schedule is off."""
    if not settings.enabled:
        return None
    moment = as_utc(from_time) or datetime.now(timezone.utc)
    mode = (settings.schedule_mode or "daily").lower()
    interval = max(1, int(settings.interval_value or 1))
    if mode == "minutes":
        return moment + timedelta(minutes=interval)
    if mode == "hours":
        return moment + timedelta(hours=interval)
    run_time = (settings.run_time or "02:00")[:5]
    try:
        hour, minute = (int(part) for part in run_time.split(":"))
    except ValueError:
        hour, minute = 2, 0
    candidate = moment.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if mode == "weekly":
        # Same weekday next week; if today's slot is still ahead, use it.
        if candidate <= moment:
            candidate += timedelta(days=7)
        return candidate
    if candidate <= moment:
        candidate += timedelta(days=1)
    return candidate


def get_or_create_settings(db: Session, organization_id: str) -> BackupSettings:
    settings = db.scalar(select(BackupSettings).where(BackupSettings.organization_id == organization_id))
    if settings:
        return settings
    settings = BackupSettings(organization_id=organization_id)
    settings.next_run_at = calculate_next_run(settings)
    db.add(settings)
    db.flush()
    return settings


def lease_duration():
    return timedelta(seconds=get_settings().backup_lease_seconds)


class WorkerLease:
    """updated_at identifies the claim. Heartbeats explicitly preserve that version."""

    def __init__(self, db, row):
        self.engine = db.get_bind()
        self.model = type(row)
        self.key = row.id
        self.org = row.organization_id
        self.state = row.status
        self.version = row.updated_at

    def renew(self, db):
        # In the caller's final transaction this also fences the terminal write.
        model = self.model
        now = datetime.now(timezone.utc)
        changed = db.execute(
            update(model).where(
                model.id == self.key, model.organization_id == self.org,
                model.status == self.state, model.updated_at == self.version,
                model.lease_expires_at > now,
            ).values(heartbeat_at=now, lease_expires_at=now + lease_duration(), updated_at=self.version)
            .execution_options(synchronize_session=False)
        )
        if changed.rowcount != 1:
            raise BackupError(409, "This worker no longer owns the operation.")

    @contextlib.contextmanager
    def pumping(self):
        stop = threading.Event()
        interval = min(60, lease_duration().total_seconds() / 4)

        def pulse():
            while not stop.wait(interval):
                try:
                    with Session(self.engine) as separate:
                        self.renew(separate)
                        separate.commit()
                except BackupError:
                    return
                except SQLAlchemyError:
                    # SQLite permits one writer. Never commit restore data for a heartbeat.
                    log.warning("Worker lease renewal unavailable. Will retry before expiry.")

        thread = threading.Thread(target=pulse, daemon=True, name="backup-heartbeat")
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join(timeout=2)


def _claim_expiry(db, row):
    # Check the last observed deadline too. A concurrent pulse or another reaper wins safely.
    model = type(row)
    changed = db.execute(update(model).where(
        model.id == row.id, model.status == row.status, model.updated_at == row.updated_at,
        model.lease_expires_at == row.lease_expires_at,
    ).values(lease_expires_at=None).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        raise BackupError(409, "The operation changed while checking expiry.")


def ensure_no_job_running(db: Session, organization_id: str) -> None:
    now = datetime.now(timezone.utc)
    running = db.scalar(
        select(BackupJob)
        .where(BackupJob.organization_id == organization_id, BackupJob.status.in_(RUNNING_JOB_STATUSES))
        .order_by(BackupJob.created_at.desc()).with_for_update().execution_options(populate_existing=True)
    )
    lease_deadline = (as_utc(running.lease_expires_at) if running else None)
    if running and lease_deadline is None:
        lease_deadline = (as_utc(running.started_at or running.created_at) or now) + timedelta(hours=24)
    if running and lease_deadline <= now:
        _claim_expiry(db, running)
        running.status = "failed"
        running.completed_at = now
        running.lease_expires_at = None
        running.error_message = "The backup worker lease expired before the job completed."
        running.updated_at = now
        audit.record(
            db, organization_id=organization_id, actor=None, action="backup_worker_expired",
            entity_type="backup", entity_id=running.id, entity_label=running.backup_number,
            summary=f"Marked backup {running.backup_number} failed after its worker lease expired",
        )
        db.commit()
        running = None
    if running:
        raise BackupError(409, f"Backup {running.backup_number} is still {running.status}. Wait for it to finish before starting another.")


# ---------------------------------------------------------------------------
# Backup plan (which tables, which rows)
# ---------------------------------------------------------------------------


class PlanTable:
    __slots__ = ("name", "table", "scope", "group", "scope_label")

    def __init__(self, name: str, table, scope, group: str, scope_label: str):
        self.name = name
        self.table = table
        self.scope = scope
        self.group = group
        self.scope_label = scope_label

    @property
    def columns(self) -> list:
        return [column for column in self.table.columns]

    @property
    def primary_key(self) -> list[str]:
        return [column.name for column in self.table.primary_key.columns]


def backup_plan(db: Session, scope: str, organization_id: str) -> dict[str, PlanTable]:
    """The tables and row filters one archive covers."""
    bind = db.get_bind()
    if scope == "workspace":
        plan: dict[str, PlanTable] = {}
        for name, browsable in browsable_tables(bind, internal=True).items():
            if name in EXCLUDED_TABLES or name in PRESERVED_TABLES or name.startswith(EXCLUDED_PREFIXES):
                continue
            plan[name] = PlanTable(name, browsable.table, browsable.scope, browsable.group, browsable.scope_label)
        if task_plan := plan.get(WORKFLOW_TASKS):
            # Backup is workspace-wide, not a personal Task Manager view. Keep
            # all other Browser-derived scopes untouched.
            tasks = task_plan.table

            def task_scope(org):
                return tasks.c.organization_id == org

            task_plan.scope = task_scope
            task_plan.scope_label = WORKFLOW_TASK_SCOPE
            if event_plan := plan.get(WORKFLOW_TASK_EVENTS):
                events = event_plan.table

                def event_scope(org):
                    return (events.c.organization_id == org) & events.c.task_id.in_(
                        select(tasks.c.id).where(task_scope(org))
                    )

                event_plan.scope = event_scope
                event_plan.scope_label = "organization_id + task_id → workflow_tasks"
        return plan
    if scope != "full":
        raise BackupError(422, "Backup scope must be workspace or full")
    metadata = reflect(bind)
    plan = {}
    for name, table in metadata.tables.items():
        if name in EXCLUDED_TABLES or name in PRESERVED_TABLES or name.startswith(EXCLUDED_PREFIXES):
            continue
        plan[name] = PlanTable(name, table, None, module_group(name), "all rows")
    return plan


def table_order(tables: dict[str, PlanTable]) -> list[str]:
    """Parents before children, so inserts satisfy declared foreign keys."""
    parents: dict[str, set[str]] = {name: set() for name in tables}
    children: dict[str, set[str]] = {name: set() for name in tables}
    for name, plan in tables.items():
        for constraint in plan.table.foreign_key_constraints:
            target = next(iter(constraint.elements), None)
            if target is None:
                continue
            parent = target.column.table.name
            if parent in tables and parent != name:
                parents[name].add(parent)
                children[parent].add(name)
    ready = sorted(name for name, values in parents.items() if not values)
    ordered: list[str] = []
    while ready:
        name = ready.pop(0)
        ordered.append(name)
        for child in sorted(children[name]):
            parents[child].discard(name)
            if not parents[child] and child not in ordered and child not in ready:
                ready.append(child)
        ready.sort()
    # A reference cycle is rare; keeping the remaining tables (with deferred
    # constraints where the dialect supports it) beats silently dropping them.
    ordered.extend(sorted(name for name in tables if name not in ordered))
    return ordered


def self_reference_columns(table) -> list:
    """Single-column foreign keys a table holds to itself (inserted null, updated after)."""
    found = []
    for constraint in table.foreign_key_constraints:
        if len(constraint.columns) != 1:
            continue
        target = next(iter(constraint.elements)).column
        if target.table is table:
            found.append(next(iter(constraint.columns)))
    return found


# ---------------------------------------------------------------------------
# Serialisation
# ---------------------------------------------------------------------------


def to_json_value(value):
    """Plain JSON, keeping decimals exact and binary payloads intact."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if value == value and value not in (float("inf"), float("-inf")) else None
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date, datetime_time)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"__bytes__": base64.b64encode(bytes(value)).decode("ascii")}
    return str(value)


def to_column_value(value, column):
    """Coerce an archived JSON value back to the column's own Python type."""
    if value is None:
        return None
    type_ = column.type
    if isinstance(value, dict) and "__bytes__" in value:
        return base64.b64decode(value["__bytes__"], validate=True)
    if isinstance(value, str) and value == "" and not isinstance(type_, String):
        return None
    try:
        if isinstance(type_, Boolean):
            if isinstance(value, bool):
                return value
            text = str(value).strip().lower()
            return text in {"1", "true", "yes", "y"}
        if isinstance(type_, DateTime):
            return value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
        if isinstance(type_, Date):
            if isinstance(value, datetime):
                return value.date()
            if isinstance(value, date):
                return value
            return date.fromisoformat(str(value)[:10])
        if isinstance(type_, Time):
            return value if isinstance(value, datetime_time) else datetime_time.fromisoformat(str(value))
        if isinstance(type_, Numeric):
            return Decimal(str(value))
        if isinstance(type_, Integer):
            return int(value)
        if isinstance(type_, Float):
            return float(value)
        if isinstance(type_, String):
            return value if isinstance(value, str) else str(value)
    except (ValueError, TypeError, InvalidOperation) as error:
        raise BackupError(
            422,
            f"A stored value in {column.table.name}.{column.name} could not be restored ({error}). "
            "The archive was probably edited outside WellSenseIQ.",
        ) from error
    return value


# ---------------------------------------------------------------------------
# Writing an archive
# ---------------------------------------------------------------------------


def _archive_metadata(db: Session, scope: str, organization_id: str) -> dict:
    organization = db.get(Organization, organization_id)
    return {
        "kind": ARCHIVE_KIND,
        "format_version": ARCHIVE_FORMAT_VERSION,
        "scope": scope,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "application": get_settings().app_name,
        "schema_revision": current_revision(db.get_bind()) or "",
        "organization": {
            "id": organization_id,
            "slug": organization.slug if organization else "",
            "name": organization.name if organization else "",
        },
    }


def write_archive(
    db: Session,
    job: BackupJob,
    plan: dict[str, PlanTable],
    organization_id: str,
    *,
    compress: bool = True,
) -> dict:
    """Stream the archive to disk; return the counted manifest facts."""
    if not job.file_path:
        raise BackupError(500, "The backup destination has not been prepared")
    final_path = ensure_within_root(Path(job.file_path))
    order = table_order(plan)
    metadata = _archive_metadata(db, job.scope, organization_id)
    metadata["compression"] = "gzip" if compress else "none"
    metadata["tables"] = [
        {
            "name": name,
            "group": plan[name].group,
            "scope": plan[name].scope_label,
            "columns": [column.name for column in plan[name].columns],
            "primary_key": plan[name].primary_key,
        }
        for name in order
    ]
    counts: dict[str, int] = {}
    total = 0
    audit_rows = 0
    with _publish_archive(final_path) as artifact:
        raw = artifact.handle
        stream = gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=6) if compress else raw
        text = io.TextIOWrapper(stream, encoding="utf-8", newline="\n")
        try:
            text.write(json.dumps({"type": "manifest", **metadata}, ensure_ascii=False, default=to_json_value) + "\n")
            for name in order:
                plan_table = plan[name]
                # Preserve JSON numbers directly from the database. The archive
                # framing accepts scalar strings, never Python repr(dict).
                statement = select(*(
                    cast(col, Text).label(col.name) if isinstance(col.type, JSON) else col
                    for col in plan_table.columns
                ))
                if plan_table.scope is not None:
                    statement = statement.where(plan_table.scope(organization_id))
                if plan_table.primary_key:
                    statement = statement.order_by(*(plan_table.table.c[column] for column in plan_table.primary_key))
                result = db.execute(statement, execution_options={"yield_per": 1000})
                names = [column.name for column in plan_table.columns]
                row_count = 0
                chunk: list[dict] = []
                for record in result:
                    chunk.append({key: to_json_value(value) for key, value in zip(names, record)})
                    row_count += 1
                    if len(chunk) >= CHUNK_ROWS:
                        text.write(json.dumps({"type": "table", "table": name, "rows": chunk}, ensure_ascii=False) + "\n")
                        chunk = []
                if chunk:
                    text.write(json.dumps({"type": "table", "table": name, "rows": chunk}, ensure_ascii=False) + "\n")
                counts[name] = row_count
                total += row_count
                if name == "audit_logs":
                    audit_rows = row_count
            text.write(json.dumps({"type": "trailer", "tables": counts, "rows": total}, ensure_ascii=False) + "\n")
        finally:
            text.flush()
            text.detach()
            if compress:
                stream.close()
    return {
        "counts": counts,
        "total_rows": total,
        "audit_rows": audit_rows,
        "tables": len(counts),
        "file_size": artifact.identity.st_size,
        "identity": artifact.identity,
        "checksum": artifact.checksum,
        "metadata": metadata,
    }


# ---------------------------------------------------------------------------
# Reading / inspecting an archive
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ArchivePolicy:
    compressed_bytes: int = MAX_ARCHIVE_BYTES
    expanded_bytes: int = 32 * 1024**3
    manifest_bytes: int = 4 * 1024**2
    record_bytes: int = 64 * 1024**2
    expansion_ratio: int = 1000
    records: int = 2_000_000
    tables: int = 2048
    columns: int = 2048
    rows_per_table: int = 10_000_000
    total_rows: int = 50_000_000


ARCHIVE_POLICY = ArchivePolicy()
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def _invalid_archive():
    return BackupError(422, "The archive is malformed or exceeds the server's validation limits.")


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise _invalid_archive()
        result[key] = value
    return result


def _archive_records(path: Path | _Snapshot):
    """Bound reads before UTF-8 decoding or JSON allocation, on every pass."""
    if not isinstance(path, _Snapshot) and not path.is_file():
        raise BackupError(404, "The backup file is not on the server any more.")
    try:
        with open_archive_read(path) as raw:
            yield from _records_from_file(raw)
    except OSError as error:
        raise _invalid_archive() from error


def _records_from_file(raw):
    """Apply the same framing and input limits to disk files and private snapshots."""
    policy = ARCHIVE_POLICY
    size = os.fstat(raw.fileno()).st_size
    if size > policy.compressed_bytes:
        raise _invalid_archive()
    budget = min(policy.expanded_bytes, max(size, 1) * policy.expansion_ratio)
    expanded = 0
    try:
        magic = raw.read(2)
        raw.seek(0)
        if magic not in (b"\x1f\x8b", b"{\""):
            raise _invalid_archive()
        stream = gzip.GzipFile(fileobj=raw, mode="rb") if magic == b"\x1f\x8b" else raw
        for index in range(policy.records + 1):
            ceiling = policy.manifest_bytes if index == 0 else policy.record_bytes
            line = stream.readline(min(ceiling, budget - expanded) + 1)
            if not line:
                return
            expanded += len(line)
            if index == policy.records or len(line) > ceiling or expanded > budget:
                raise _invalid_archive()
            record = json.loads(line.decode("utf-8"), object_pairs_hook=_json_object,
                                parse_constant=lambda value: (_ for _ in ()).throw(_invalid_archive()))
            if not isinstance(record, dict):
                raise _invalid_archive()
            if index == 0 and record.get("type") == "manifest":
                declared = record.get("compression")
                # Older archives predate the compression field; their framing
                # is still self-describing, so only a stated value is enforced.
                if declared not in (None, "gzip", "none"):
                    raise _invalid_archive()
                if declared is not None and (declared == "gzip") != (magic == b"\x1f\x8b"):
                    raise _invalid_archive()
            yield record
    except (OSError, EOFError, UnicodeError, ValueError, RecursionError, zlib.error) as error:
        raise _invalid_archive() from error


def _validate_manifest(manifest: dict) -> dict:
    if (manifest.get("type") != "manifest" or manifest.get("kind") != ARCHIVE_KIND
            or type(manifest.get("format_version")) is not int
            or manifest["format_version"] != ARCHIVE_FORMAT_VERSION
            or manifest.get("scope") not in ("workspace", "full")
            or not isinstance(manifest.get("organization"), dict)
            or not isinstance(manifest["organization"].get("id"), str)
            or not manifest["organization"].get("id", "").strip()
            or not isinstance(manifest.get("schema_revision"), str)):
        raise _invalid_archive()
    tables = manifest.get("tables")
    if not isinstance(tables, list) or not tables or len(tables) > ARCHIVE_POLICY.tables:
        raise _invalid_archive()
    names = set()
    for entry in tables:
        if not isinstance(entry, dict):
            raise _invalid_archive()
        name = entry.get("name")
        columns = entry.get("columns")
        primary = entry.get("primary_key")
        if (not isinstance(name, str) or not _IDENTIFIER.fullmatch(name) or name in names
                or name in EXCLUDED_TABLES or name.startswith(EXCLUDED_PREFIXES)
                or not isinstance(columns, list) or not columns or len(columns) > ARCHIVE_POLICY.columns
                or any(not isinstance(c, str) or not _IDENTIFIER.fullmatch(c) for c in columns)
                or len(set(columns)) != len(columns)
                or not isinstance(primary, list) or any(not isinstance(c, str) or c not in columns for c in primary)
                or len(set(primary)) != len(primary)):
            raise _invalid_archive()
        names.add(name)
    return manifest


def read_manifest(path: Path | _Snapshot) -> dict:
    records = _archive_records(path)
    try:
        return _validate_manifest(next(records, {}))
    finally:
        records.close()


def archive_layout(path: Path, organization_id: str) -> str:
    """Classify a root-checked, resolved path. Old shared folders have no UUID."""
    parts = path.relative_to(backup_root()).parts
    if len(parts) < 3 or parts[0] != "workspaces":
        return "legacy"
    return "workspace" if parts[1] == organization_id else "foreign"


def archive_identity_check(handle, job: BackupJob, workspace_count: int, snapshot=None) -> str:
    """Verify a registered archive without exposing header fields or file paths."""
    info = os.fstat(handle.fileno())
    if info.st_nlink != 1:
        return "ambiguous_link"
    if job.scope == "full" and workspace_count != 1:
        return "full_scope_blocked"
    if not re.fullmatch(r"[0-9a-f]{64}", job.checksum_sha256 or ""):
        return "unverified"
    digest = hashlib.sha256()
    size = 0
    while block := handle.read(1024 * 1024):
        size += len(block)
        if size > ARCHIVE_POLICY.compressed_bytes:
            raise _invalid_archive()
        digest.update(block)
        if snapshot is not None:
            snapshot.write(block)
    if not hmac.compare_digest(digest.hexdigest(), job.checksum_sha256):
        return "checksum_mismatch"
    source = snapshot if snapshot is not None else handle
    source.seek(0)
    with contextlib.closing(_records_from_file(source)) as records:
        manifest = _validate_manifest(next(records, {}))
    if manifest["scope"] != job.scope:
        return "scope_mismatch"
    if manifest["organization"]["id"] != job.organization_id:
        return "owner_mismatch"
    source.seek(0)
    return "verified"


def open_verified_download(db: Session, job: BackupJob):
    """Release only the exact bytes whose checksum and manifest were checked."""
    blocked = BackupError(409, "Archive ownership or integrity could not be verified. Review the backup inventory.")
    if job.status != "completed" or not job.file_path:
        raise blocked
    path = ensure_within_root(Path(job.file_path))
    layout = archive_layout(path, job.organization_id)
    if layout == "foreign":
        raise blocked
    if layout == "legacy":
        # Shared folders predate job-specific names. Even the last writer of a
        # colliding path must wait for an operator to reconcile the records.
        others = select(BackupJob.file_path).where(BackupJob.id != job.id, BackupJob.file_path != "")
        for other in db.scalars(others):
            try:
                if path == Path(other).resolve():
                    raise blocked
            except (OSError, RuntimeError, ValueError):
                continue
    count = organization_count(db) if job.scope == "full" else 1
    with contextlib.ExitStack() as stack:
        snapshot = stack.enter_context(private_temp_file(_configured_root() / ".download-staging"))
        with open_archive_read(path) as handle:
            if archive_identity_check(handle, job, count, snapshot) != "verified":
                raise blocked
        stack.pop_all()
        return snapshot


def scan_archive(path: Path | _Snapshot, expected_counts: dict[str, int] | None = None) -> dict:
    """Validate the complete stream before any registration or restore writes."""
    # Every stream is opened through no-follow descriptors under the configured
    # root, so parsing can never follow a swapped link or read outside it.
    if not isinstance(path, _Snapshot):
        path = ensure_within_root(path)
    try:
        records = _archive_records(path)
    except OSError as error:
        raise _invalid_archive() from error
    try:
        manifest = _validate_manifest(next(records, {}))
        columns = {entry["name"]: entry["columns"] for entry in manifest["tables"]}
        counts = {name: 0 for name in columns}
        total = 0
        trailer = None
        for record in records:
            if trailer is not None:
                raise _invalid_archive()
            if record.get("type") == "table":
                name = record.get("table")
                rows = record.get("rows")
                if (not isinstance(name, str) or name not in columns or not isinstance(rows, list)
                        or len(rows) > CHUNK_ROWS):
                    raise _invalid_archive()
                allowed = set(columns[name])
                for row in rows:
                    if not isinstance(row, dict) or row.keys() != allowed:
                        raise _invalid_archive()
                    for value in row.values():
                        if isinstance(value, dict):
                            if set(value) != {"__bytes__"} or not isinstance(value["__bytes__"], str):
                                raise _invalid_archive()
                            try:
                                base64.b64decode(value["__bytes__"], validate=True)
                            except (ValueError, binascii.Error) as error:
                                raise _invalid_archive() from error
                        elif isinstance(value, list) or (isinstance(value, float) and not math.isfinite(value)):
                            raise _invalid_archive()
                counts[name] += len(rows)
                total += len(rows)
                if counts[name] > ARCHIVE_POLICY.rows_per_table or total > ARCHIVE_POLICY.total_rows:
                    raise _invalid_archive()
            elif record.get("type") == "trailer":
                trailer = record.get("tables")
                if (not isinstance(trailer, dict) or set(trailer) != set(counts)
                        or any(type(v) is not int or v < 0 for v in trailer.values())
                        or trailer != counts or type(record.get("rows")) is not int or record["rows"] != total):
                    raise _invalid_archive()
            else:
                raise _invalid_archive()
        if trailer is None or (expected_counts is not None and any(counts.get(k) != v for k, v in expected_counts.items())):
            raise _invalid_archive()
        return {"manifest": manifest, "counts": counts, "total_rows": total, "tables": columns}
    finally:
        records.close()


def _validate_archive_plan(scanned: dict, plan: dict[str, PlanTable]) -> None:
    differences = []
    for name, columns in scanned["tables"].items():
        if name not in plan:
            differences.append(f"unsupported table {name}")
            continue
        live = {c.name for c in plan[name].columns}
        archived = set(columns)
        if live - archived:
            differences.append(f"{name} missing from archive ({', '.join(sorted(live - archived))})")
        if archived - live:
            differences.append(f"{name} missing from database ({', '.join(sorted(archived - live))})")
    if differences:
        raise BackupError(422, "Incompatible archive schema. " + ". ".join(differences)[:1700])


# ---------------------------------------------------------------------------
# Applying an archive (shared by validation dry runs and real restores)
# ---------------------------------------------------------------------------


def _defer_foreign_keys(db: Session) -> None:
    """Best effort: let SQLite check foreign keys at commit rather than per statement."""
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("PRAGMA defer_foreign_keys = ON"))


def _row_counts(db: Session, plan: dict[str, PlanTable], organization_id: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name, plan_table in plan.items():
        statement = select(func.count()).select_from(plan_table.table)
        if plan_table.scope is not None:
            statement = statement.where(plan_table.scope(organization_id))
        counts[name] = int(db.scalar(statement) or 0)
    return counts


def _assert_archive_ownership(path: Path | _Snapshot, scanned: dict, plan: dict[str, PlanTable], organization_id: str, scope: str, db: Session) -> None:
    """Prove every archived row and FK belongs to the target workspace before writes."""
    if scope != "workspace":
        return
    if not organization_id or scanned["manifest"].get("organization", {}).get("id") != organization_id:
        raise BackupError(403, "This archive belongs to a different workspace.")
    order = table_order(plan)
    position = {name: index for index, name in enumerate(order)}
    metadata = reflect(db.get_bind())
    trusted: dict[str, set[object]] = {}
    # Existing parent records excluded from workspace archives (notably users and
    # organizations) are trusted only when their own FK scope resolves to this org.
    for name, table in metadata.tables.items():
        if name in plan:
            continue
        scoped = _scope_for(table)
        if scoped is None or not table.primary_key.columns:
            continue
        predicate, _label = scoped
        pk = list(table.primary_key.columns)[0]
        trusted[name] = set(db.scalars(select(pk).where(predicate(organization_id))).all())
    archived_keys: dict[str, set[object]] = {}
    for name in scanned["tables"]:
        plan_table = plan.get(name)
        if not plan_table or not plan_table.primary_key:
            continue
        pk_name = plan_table.primary_key[0]
        archived_keys[name] = set()
    # First pass establishes keys only for directly tenant-owned tables and validates
    # their organization_id values. This lets child references be checked without
    # retaining the full archive payload in memory.
    with contextlib.closing(_archive_records(path)) as stream:
        next(stream, None)
        for record in stream:
            if record.get("type") != "table":
                continue
            name = record["table"]
            table = plan[name].table
            pk_name = plan[name].primary_key[0] if plan[name].primary_key else None
            for row in record["rows"]:
                if "organization_id" in table.c and row.get("organization_id") != organization_id:
                    raise BackupError(422, f"Archive row in {name} is missing or belongs to another workspace.")
                if pk_name and row.get(pk_name) is not None:
                    archived_keys[name].add(row[pk_name])
    for name, keys in archived_keys.items():
        if name in plan and "organization_id" in plan[name].table.c:
            trusted[name] = keys
    # The second pass validates FK chains in parent-first order. Archives produced
    # by WellSenseIQ are already written in this deterministic order.
    seen_order = -1
    completed: set[str] = set()
    current_name: str | None = None
    with contextlib.closing(_archive_records(path)) as stream:
        next(stream, None)
        for record in stream:
            if record.get("type") != "table":
                continue
            name = record["table"]
            table = plan[name].table
            index = position.get(name, -1)
            if name != current_name:
                if name in completed or index < seen_order:
                    raise BackupError(422, "Archive table order is invalid for safe workspace restoration.")
                current_name = name
                seen_order = index
                completed.add(name)
            pk_name = plan[name].primary_key[0] if plan[name].primary_key else None
            directly_scoped = "organization_id" in table.c
            constraints = [constraint for constraint in table.foreign_key_constraints if len(constraint.columns) == 1]
            for row in record["rows"]:
                valid_ref = False
                for constraint in constraints:
                    local = list(constraint.columns)[0]
                    remote = list(constraint.elements)[0].column
                    parent_name = remote.table.name
                    if row.get(local.name) is None:
                        continue
                    allowed = trusted.get(parent_name, set())
                    if parent_name == name and pk_name:
                        allowed = archived_keys.get(name, set())
                    if parent_name in plan:
                        if row[local.name] not in allowed:
                            if parent_name not in completed:
                                raise BackupError(422, "Archive child rows appear before their workspace-scoped parent rows.")
                            raise BackupError(422, f"Archive row in {name} references data outside this workspace.")
                        valid_ref = True
                    elif allowed:
                        if row[local.name] not in allowed:
                            raise BackupError(422, f"Archive row in {name} references data outside this workspace.")
                        valid_ref = True
                if not directly_scoped and not valid_ref:
                    # Some line tables have multiple foreign keys; one tenant-scoped
                    # parent is sufficient to establish ownership, but every FK that
                    # points into a workspace table is checked above.
                    raise BackupError(422, f"Workspace ownership cannot be established for archive rows in {name}.")
                if pk_name and row.get(pk_name) is not None:
                    trusted.setdefault(name, set()).add(row[pk_name])


def _restore_tables(plan: dict[str, PlanTable], covered: set[str]):
    """Include every direct dependent, even tables excluded from backups."""
    if not covered:
        return {}
    metadata = next(iter(plan.values())).table.metadata
    return {name: table for name, table in metadata.tables.items()
            if name in covered or any(fk.column.table.name in covered for fk in table.foreign_keys)}


def _lock_replacement(db: Session, plan: dict[str, PlanTable], covered: set[str]) -> None:
    """Keep writes from changing the dependency check before the last delete."""
    if not covered:
        return
    dialect = db.get_bind().dialect
    if dialect.name == "postgresql":
        tables = _restore_tables(plan, covered)
        quoted = ", ".join(dialect.identifier_preparer.format_table(tables[name]) for name in sorted(tables))
        try:
            db.connection().exec_driver_sql(f"LOCK TABLE {quoted} IN SHARE ROW EXCLUSIVE MODE NOWAIT")
        except SQLAlchemyError as error:
            raise BackupError(409, "Could not lock restore tables. Retry during a quiet maintenance window.") from error
    elif dialect.name == "sqlite":
        # Acquire SQLite's writer reservation without modifying any rows.
        table = plan[min(covered)].table
        key = next(c for c in table.columns if c.computed is None)
        db.execute(table.update().where(False).values({key: key}))


def _assert_replacement_safe(db: Session, replaceable: dict[str, PlanTable], organization_id: str) -> None:
    """Refuse any FK edge from a surviving row to a row we will delete.

    Checking the first edge out of the replacement set also stops transitive
    cascades. Include composite keys and workspace rows outside the predicate.
    """
    from sqlalchemy import or_, tuple_

    affected = []
    for name, child in _restore_tables(replaceable, set(replaceable)).items():
        if name in replaceable and replaceable[name].scope is None:
            continue  # Full restore replaces the entire child table.
        references = []
        for fk in child.foreign_key_constraints:
            parent = replaceable.get(fk.referred_table.name)
            if parent is None:
                continue
            local = [element.parent for element in fk.elements]
            remote = [element.column for element in fk.elements]
            keys = select(*remote).correlate(None)
            if parent.scope is not None:
                keys = keys.where(parent.scope(organization_id))
            key = local[0] if len(local) == 1 else tuple_(*local)
            references.append(key.in_(keys))
        if not references:
            continue
        protected = select(1).select_from(child).where(or_(*references))
        if name in replaceable:
            protected = protected.where(replaceable[name].scope(organization_id).is_not(True))
        if db.scalar(select(protected.exists())):
            affected.append(name)
    if affected:
        raise BackupError(422, "Restore would affect protected records outside this workspace restore in "
                          + ", ".join(sorted(affected))[:1600] + ". Use a compatible archive.")


def _replace_workspace_rows(
    db: Session,
    path: Path | _Snapshot,
    plan: dict[str, PlanTable],
    organization_id: str,
    scope: str,
) -> dict:
    """Delete the covered rows and re-insert them from the archive, in one transaction."""
    scanned = scan_archive(path)
    _validate_archive_plan(scanned, plan)
    _assert_archive_ownership(path, scanned, plan, organization_id, scope, db)
    manifest_tables = {entry["name"]: entry for entry in scanned["manifest"]["tables"]}
    if (scope == "workspace" and not scanned["counts"].get(WORKFLOW_TASKS)
            and manifest_tables.get(WORKFLOW_TASKS, {}).get("scope") != WORKFLOW_TASK_SCOPE):
        # An old empty task section did not actually cover the task set. Leave
        # both tables alone; old archives with orphan events already fail above.
        manifest_tables.pop(WORKFLOW_TASKS, None)
        manifest_tables.pop(WORKFLOW_TASK_EVENTS, None)
    order = table_order(plan)
    replaceable = {name: plan[name] for name in order if name not in PRESERVED_TABLES
                   and name not in {"workspace_storage_usage", "export_events"} and name in manifest_tables}
    _assert_replacement_safe(db, replaceable, organization_id)
    _defer_foreign_keys(db)
    # Children first on the way out.
    for name in reversed(order):
        if name in PRESERVED_TABLES or name not in replaceable:
            continue
        plan_table = replaceable[name]
        statement = delete(plan_table.table)
        if plan_table.scope is not None:
            statement = statement.where(plan_table.scope(organization_id))
        db.execute(statement)

    # Parents first on the way in; validation completed before the first delete.
    inserted_rows = 0
    pending_self_references: list[tuple] = []
    try:
        with contextlib.closing(_archive_records(path)) as stream:
            next(stream)
            for record in stream:
                if record.get("type") != "table":
                    continue
                name = record.get("table")
                if name not in replaceable:
                    continue
                plan_table = replaceable[name]
                columns = {column.name: column for column in plan_table.columns}
                self_columns = {column.name for column in self_reference_columns(plan_table.table)}
                rows = []
                json_fields = {
                    key: col for key, col in columns.items()
                    if isinstance(col.type, JSON) and key in scanned["tables"][name]
                }
                for raw in record.get("rows") or []:
                    row = {}
                    if "organization_id" in columns and raw.get("organization_id") != organization_id:
                        raise BackupError(422, f"Archive row in {name} is missing or belongs to another workspace.")
                    for key, value in raw.items():
                        column = columns.get(key)
                        if column is None:
                            raise _invalid_archive()
                        if key in json_fields:
                            # Older archives may contain Python display strings.
                            # Refuse them rather than silently changing column types.
                            if value is not None:
                                try:
                                    parsed = json.loads(value, parse_float=Decimal, object_pairs_hook=_json_object,
                                                        parse_constant=lambda _: (_ for _ in ()).throw(_invalid_archive()))
                                except (ValueError, TypeError, RecursionError) as exc:
                                    raise BackupError(422, f"Invalid JSON in {name}.{key}. Use a verified backup.") from exc
                                if name == "custom_dataset_rows" and key == "data" and not isinstance(parsed, dict):
                                    raise _invalid_archive()
                            row[f"_archive_json_{key}"] = value
                        else:
                            row[key] = None if key in self_columns else to_column_value(value, column)
                    rows.append(row)
                    if self_columns:
                        deferred = {key: to_column_value(value, columns[key]) for key, value in raw.items() if key in self_columns and value is not None}
                        if deferred:
                            pending_self_references.append((plan_table, {key: row.get(key) for key in plan_table.primary_key}, deferred))
                if rows:
                    insert = plan_table.table.insert()
                    if json_fields:
                        # Bind raw JSON as text. PostgreSQL parses it as JSONB
                        # without a binary float round trip. SQLite stores text.
                        expressions = {}
                        for key, col in json_fields.items():
                            param = bindparam(f"_archive_json_{key}", type_=Text())
                            expressions[key] = (cast(param, col.type)
                                                if db.get_bind().dialect.name == "postgresql" else param)
                        insert = insert.values(expressions)
                    db.execute(insert, rows)
                    inserted_rows += len(rows)
        # Apply the self-referencing values now that every row of the table exists.
        for plan_table, key_values, deferred in pending_self_references:
            condition = [plan_table.table.c[key] == value for key, value in key_values.items()]
            if plan_table.scope is not None:
                condition.append(plan_table.scope(organization_id))
            if condition:
                db.execute(plan_table.table.update().where(*condition).values(**deferred))
    except BackupError:
        raise
    except SQLAlchemyError as error:
        log.exception("Archive apply failed")
        raise BackupError(
            422,
            "The archive could not be applied to this database. It may come from an incompatible "
            f"version of WellSenseIQ (database detail: {type(error).__name__}).",
        ) from error
    db.flush()
    # Keep current administrator caps. Recount restored and preserved attachments together.
    from app.services.storage_quota import reconcile
    reconcile(db, organization_id, apply=True)
    return {"tables": len(replaceable), "rows": inserted_rows}


def restore_archive(
    db: Session,
    job: BackupJob,
    organization_id: str,
    *,
    dry_run: bool,
    archive_path: Path | _Snapshot | None = None,
    expected_live_only: set[str] | None = None,
) -> dict:
    """Apply ``job``'s archive, or prove it applies and roll the attempt back."""
    path = archive_path if isinstance(archive_path, _Snapshot) else ensure_within_root(archive_path or Path(job.file_path))
    if not isinstance(path, _Snapshot) and not path.exists():
        raise BackupError(404, "The backup file is missing from the server, so it cannot be restored.")
    scope = job.scope
    if job.compression not in {"gzip", "none"}:
        raise BackupError(422, "The registered archive compression is unsupported.")
    with open_archive_read(path) as compression_probe:
        is_gzip = compression_probe.read(2) == b"\x1f\x8b"
    if (job.compression == "gzip") != is_gzip:
        raise BackupError(422, "The archive compression does not match its register.")
    if scope == "full" and organization_count(db) > 1:
        raise BackupError(409, "This deployment holds more than one workspace, so a full-database restore is refused here.")
    plan = backup_plan(db, scope, organization_id)
    manifest = read_manifest(path)
    archive_scope = manifest.get("scope")
    if archive_scope != scope:
        raise BackupError(422, f"This archive was taken with {archive_scope} scope, but the backup record says {scope}.")
    archive_org = (manifest.get("organization") or {}).get("id")
    if scope == "workspace" and archive_org != organization_id:
        raise BackupError(403, "This archive belongs to another workspace and cannot be restored here.")
    declared = {entry["name"]: entry["columns"] for entry in manifest["tables"]}
    _validate_archive_plan({"tables": declared}, plan)
    covered = set(declared) - {"workspace_storage_usage", "export_events"}
    _lock_replacement(db, plan, covered)
    # Refresh after locking in case a migration finished during preflight.
    locked_plan = backup_plan(db, scope, organization_id)
    _validate_archive_plan({"tables": declared}, locked_plan)
    if set(_restore_tables(locked_plan, covered)) != set(_restore_tables(plan, covered)):
        raise BackupError(409, "Restore dependencies changed. Validate the archive again.")
    plan = locked_plan
    if expected_live_only is not None and set(plan) - set(declared) != expected_live_only:
        raise BackupError(409, "The live-only table list changed. Validate the archive again.")
    before = _row_counts(db, plan, organization_id)
    if dry_run:
        savepoint = db.begin_nested()
        try:
            applied = _replace_workspace_rows(db, path, plan, organization_id, scope)
            db.flush()
            if db.get_bind().dialect.name == "sqlite":
                violations = db.execute(text("PRAGMA foreign_key_check")).all()
                if violations:
                    raise BackupError(422, "The dry-run restore produced foreign-key violations and was rolled back.")
        finally:
            savepoint.rollback()
            db.expire_all()
        return {"dry_run": True, "before": before, "applied": applied}

    applied = _replace_workspace_rows(db, path, plan, organization_id, scope)
    # The caller owns the transaction so restored rows, request state and audit
    # facts can commit atomically.
    return {"dry_run": False, "before": before, "applied": applied}


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------


def create_job(
    db: Session,
    *,
    organization_id: str,
    scope: str,
    trigger_source: str,
    description: str,
    user: User | None,
) -> BackupJob:
    if scope not in {"workspace", "full"}:
        raise BackupError(422, "Backup scope must be workspace or full")
    if scope == "full" and organization_count(db) > 1:
        raise BackupError(
            409,
            "This deployment holds more than one workspace. A full-database archive would contain other "
            "tenants' data, so only workspace backups can be taken here.",
        )
    ensure_no_job_running(db, organization_id)
    job = BackupJob(
        organization_id=organization_id,
        backup_number=next_number(db, BackupJob, BackupJob.backup_number, organization_id, "BKP"),
        scope=scope,
        trigger_source=trigger_source,
        status="pending",
        lease_expires_at=datetime.now(timezone.utc) + lease_duration(),
        heartbeat_at=datetime.now(timezone.utc),
        description=description.strip()[:500],
        requested_by_user_id=user.id if user else None,
        requested_by_display=display_name(user),
        organization_slug=workspace_slug(db, organization_id),
        app_version=API_VERSION,
        schema_revision=current_revision(db.get_bind()) or "",
    )
    db.add(job)
    db.flush()
    return job


def execute_job(db: Session, job: BackupJob, *, user: User | None = None, settings: BackupSettings | None = None) -> BackupJob:
    """Produce the archive for ``job``. A failure is recorded, never raised at the caller."""
    organization_id = job.organization_id
    settings = settings or db.scalar(select(BackupSettings).where(BackupSettings.organization_id == organization_id))
    slug = workspace_slug(db, organization_id)
    lease = None
    result = None
    claimed = db.execute(update(BackupJob).where(
        BackupJob.id == job.id, BackupJob.organization_id == organization_id, BackupJob.status == "pending"
    ).values(status="running").execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        raise BackupError(409, "This backup has already been claimed.")
    try:
        directory = archive_directory(settings, slug, organization_id)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        compress = bool(settings.compression_enabled if settings else True)
        suffix = ".jsonl.gz" if compress else ".jsonl"
        file_name = f"{job.backup_number}_{timestamp}_{job.id[:8]}{suffix}"
        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        job.heartbeat_at = job.started_at
        job.updated_at = job.started_at
        job.lease_expires_at = job.started_at + lease_duration()
        job.file_name = file_name
        job.file_path = str(directory / file_name)
        job.file_size_bytes = 0
        job.error_message = ""
        db.commit()
        audit.record(
            db, organization_id=organization_id, actor=user, action="backup_start",
            entity_type="backup", entity_id=job.id, entity_label=job.backup_number,
            summary=f"Started {job.scope} backup {job.backup_number} ({job.trigger_source})",
        )
        db.commit()

        lease = WorkerLease(db, job)
        with lease.pumping():
            plan = backup_plan(db, job.scope, organization_id)
            result = write_archive(db, job, plan, organization_id, compress=compress)
        lease.renew(db)
        job.compression = "gzip" if compress else "none"
        job.status = "completed"
        job.completed_at = datetime.now(timezone.utc)
        job.lease_expires_at = None
        job.heartbeat_at = job.completed_at
        job.file_size_bytes = result["file_size"]
        job.checksum_sha256 = result["checksum"]
        job.table_count = result["tables"]
        job.row_count = result["total_rows"]
        job.audit_row_count = result["audit_rows"]
        job.schema_revision = result["metadata"].get("schema_revision", job.schema_revision)
        for name, count in result["counts"].items():
            db.add(BackupJobTable(
                organization_id=organization_id,
                job_id=job.id,
                table_name=name,
                module_group=plan[name].group if name in plan else module_group(name),
                row_count=count,
                column_count=len(plan[name].columns) if name in plan else 0,
            ))
        if settings:
            settings.last_run_at = job.completed_at
            settings.next_run_at = calculate_next_run(settings, job.completed_at)
            settings.updated_at = datetime.now(timezone.utc)
        audit.record(
            db, organization_id=organization_id, actor=user, action="backup_complete",
            entity_type="backup", entity_id=job.id, entity_label=job.backup_number,
            summary=(
                f"Completed backup {job.backup_number}: {result['tables']} tables, "
                f"{result['total_rows']:,} rows, {result['file_size']:,} bytes, SHA-256 {result['checksum'][:12]}…"
            ),
        )
        db.commit()
        return job
    except Exception as error:  # a failed archive must leave an inspectable record
        log.exception("Backup %s failed", job.backup_number)
        if result is not None:
            _discard_created(Path(job.file_path), result["identity"])
        db.rollback()
        if lease:
            lease.renew(db)
        job = db.get(BackupJob, job.id)
        if job is None:
            raise
        job.status = "failed"
        # Never register an unowned collision for later retention cleanup.
        if result is None:
            job.file_path = ""
        job.completed_at = datetime.now(timezone.utc)
        job.lease_expires_at = None
        job.heartbeat_at = job.completed_at
        job.error_message = str(getattr(error, "detail", error))[:2000]
        if settings:
            settings.next_run_at = calculate_next_run(settings, datetime.now(timezone.utc))
        audit.record(
            db, organization_id=organization_id, actor=user, action="backup_failed",
            entity_type="backup", entity_id=job.id, entity_label=job.backup_number,
            summary=f"Backup {job.backup_number} failed: {job.error_message[:300]}",
        )
        db.commit()
        return job


def verify_job(db: Session, job: BackupJob, user: User) -> dict:
    if job.status not in {"completed", "checksum_mismatch"}:
        raise BackupError(409, "Only a completed backup can be verified.")
    path = ensure_within_root(Path(job.file_path))
    if not path.exists():
        raise BackupError(404, "The backup file is missing from the server.")
    actual = sha256_file(path)
    matched = actual == job.checksum_sha256
    if not matched:
        job.status = "checksum_mismatch"
        job.error_message = "The file no longer matches the checksum recorded when it was produced."
    else:
        job.error_message = ""
        if job.status == "checksum_mismatch":
            job.status = "completed"
    job.checksum_verified_at = datetime.now(timezone.utc)
    job.checksum_verified_by_user_id = user.id
    job.updated_at = datetime.now(timezone.utc)
    audit.record(
        db, organization_id=job.organization_id, actor=user, action="backup_verify",
        entity_type="backup", entity_id=job.id, entity_label=job.backup_number,
        summary=("Verified backup " if matched else "Checksum mismatch on backup ") + job.backup_number,
    )
    db.commit()
    return {
        "matched": matched,
        "expected_checksum": job.checksum_sha256,
        "actual_checksum": actual,
        "verified_at": job.checksum_verified_at,
        "status": job.status,
    }


def archive_tables(db: Session, job: BackupJob) -> list[BackupJobTable]:
    return list(db.scalars(
        select(BackupJobTable).where(BackupJobTable.job_id == job.id).order_by(BackupJobTable.table_name)
    ).all())


# ---------------------------------------------------------------------------
# Retention
# ---------------------------------------------------------------------------


def _protected_job_ids(db: Session, organization_id: str) -> set[str]:
    rows = db.scalars(
        select(BackupRestoreRequest.backup_job_id).where(
            BackupRestoreRequest.organization_id == organization_id,
            BackupRestoreRequest.status.in_(PROTECTED_REQUEST_STATUSES),
        )
    ).all()
    return {row for row in rows if row}


def cleanup(
    db: Session, organization_id: str, user: User | None, *,
    dry_run: bool = False, expected_jobs: list[str] | None = None,
) -> dict:
    """Apply the workspace retention policy: age window, minimum keep, holds, live requests."""
    settings = get_or_create_settings(db, organization_id)
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, int(settings.retention_days)))
    completed = list(db.scalars(
        select(BackupJob).where(BackupJob.organization_id == organization_id,
                                BackupJob.status.in_(["completed", "failed", "checksum_mismatch"]))
        .order_by(BackupJob.created_at.desc(), BackupJob.backup_number.desc())
    ).all())
    protected = _protected_job_ids(db, organization_id)
    minimum = max(1, int(settings.keep_minimum))
    floor_jobs: list[str] = []
    workspace_count = organization_count(db)
    # Manual verification dates are informational. Use the current file identity
    # in newest-first order. A shared legacy file never displaces a usable copy.
    for job in completed:
        if job.retention_hold:
            protected.add(job.id)
        if not job.file_path:
            continue
        try:
            path = ensure_within_root(Path(job.file_path))
            if archive_layout(path, organization_id) != "workspace":
                protected.add(job.id)
                continue
            if job.status == "completed":
                with open_archive_read(path) as handle:
                    verified = archive_identity_check(handle, job, workspace_count) == "verified"
                if not verified:
                    protected.add(job.id)
                elif len(floor_jobs) < minimum:
                    floor_jobs.append(job.backup_number)
                    protected.add(job.id)
        except (BackupError, OSError, ValueError, RuntimeError):
            # Unreadable and ambiguous files require operator review.
            protected.add(job.id)
    protected_jobs = [job.backup_number for job in completed if job.id in protected]
    candidates = [
        job for job in completed if job.id not in protected
        and job.created_at is not None and as_utc(job.created_at) < cutoff
    ]
    if not dry_run and expected_jobs is not None and expected_jobs != [j.backup_number for j in candidates]:
        raise BackupError(409, "The cleanup selection changed. Preview retention again before removing archives.")
    deleted: list[str] = []
    failed_deletions: list[str] = []
    freed = 0
    for job in candidates:
        path = Path(job.file_path) if job.file_path else None
        if path is not None:
            try:
                safe = ensure_within_root(path)
                if archive_layout(safe, organization_id) != "workspace":
                    raise BackupError(409, "Shared and foreign archive paths require operator review.")
                if safe.exists():
                    size = safe.stat().st_size
                    if not dry_run:
                        unlink_archive(safe)
                    freed += size
            except (BackupError, OSError, ValueError, RuntimeError):
                log.warning("Could not remove archive %s", job.backup_number)
                failed_deletions.append(job.backup_number)
                continue
        deleted.append(job.backup_number)
        if not dry_run:
            db.delete(job)
    if not dry_run:
        # Audit summaries allow 500 characters. Batch the exact protected set
        # so no job number is silently truncated, even at the largest minimum.
        for offset in range(0, len(protected_jobs), 10):
            audit.record(
                db, organization_id=organization_id, actor=user, action="backup_retention",
                entity_type="backup", entity_label="Retention",
                summary="Protected by retention: " + ", ".join(protected_jobs[offset:offset + 10]),
            )
        audit.record(
            db, organization_id=organization_id, actor=user, action="backup_cleanup",
            entity_type="backup", entity_label="Retention",
            summary=(
                f"Retention removed {len(deleted)} archive(s), freeing {freed:,} bytes "
                f"({settings.retention_days} days, newest usable minimum {minimum}, {len(protected_jobs)} protected); "
                f"{len(failed_deletions)} file deletion(s) failed and remain registered"
            ),
        )
        db.commit()
    return {
        "protected_jobs": protected_jobs,
        "floor_jobs": floor_jobs,
        "deleted_jobs": deleted,
        "deleted_count": len(deleted),
        "freed_bytes": freed,
        "failed_deletions": failed_deletions,
        "failed_deletion_count": len(failed_deletions),
        "kept_count": len(completed) - len(deleted),
        "retention_days": settings.retention_days,
        "keep_minimum": settings.keep_minimum,
        "dry_run": dry_run,
    }


# ---------------------------------------------------------------------------
# Restore requests and validation
# ---------------------------------------------------------------------------


def create_restore_request(
    db: Session, *, organization_id: str, job: BackupJob, reason: str, business_impact: str, user: User
) -> BackupRestoreRequest:
    if job.organization_id != organization_id:
        raise BackupError(404, "That backup does not belong to this workspace.")
    if job.status != "completed":
        raise BackupError(409, "Only a completed, verified backup can be restored.")
    if not job.checksum_sha256 or not job.file_path:
        raise BackupError(409, "This backup has no recorded checksum or file path and cannot be restored.")
    current_sha256 = sha256_file(ensure_within_root(Path(job.file_path)))
    if not hmac.compare_digest(current_sha256, job.checksum_sha256):
        raise BackupError(409, "This backup no longer matches its recorded checksum; verify it before requesting a restore.")
    existing = db.scalar(
        select(BackupRestoreRequest).where(
            BackupRestoreRequest.organization_id == organization_id,
            BackupRestoreRequest.backup_job_id == job.id,
            BackupRestoreRequest.status.in_(PENDING_REQUEST_STATUSES),
        )
    )
    if existing:
        raise BackupError(409, f"Restore request {existing.request_number} is already open for this backup.")
    request = BackupRestoreRequest(
        organization_id=organization_id,
        request_number=next_number(db, BackupRestoreRequest, BackupRestoreRequest.request_number, organization_id, "BRR"),
        backup_job_id=job.id,
        backup_number=job.backup_number,
        archive_sha256=job.checksum_sha256,
        scope=job.scope,
        status="pending_approval",
        reason=reason.strip()[:1000],
        business_impact=business_impact.strip()[:1000],
        requested_by_user_id=user.id,
        requested_by_display=display_name(user),
        requested_at=datetime.now(timezone.utc),
    )
    db.add(request)
    db.flush()
    audit.record(
        db, organization_id=organization_id, actor=user, action="restore_request",
        entity_type="backup", entity_id=request.id, entity_label=request.request_number,
        summary=f"Requested restore of {job.backup_number}: {request.reason[:200]}",
    )
    db.commit()
    return request


def review_restore_request(
    db: Session, request: BackupRestoreRequest, user: User, *, approve: bool, remarks: str
) -> BackupRestoreRequest:
    if request.status != "pending_approval":
        raise BackupError(409, f"Request {request.request_number} is {request.status.replace('_', ' ')} and cannot be reviewed again.")
    if request.requested_by_user_id == user.id:
        raise BackupError(403, "A restore request must be approved by someone other than the person who raised it.")
    if approve:
        job = db.get(BackupJob, request.backup_job_id)
        if job is None or job.organization_id != request.organization_id or not job.file_path or not job.checksum_sha256:
            raise BackupError(409, "The backup register is unavailable or incomplete; this restore cannot be approved.")
        actual = sha256_file(ensure_within_root(Path(job.file_path)))
        if not hmac.compare_digest(actual, job.checksum_sha256) or (
            request.archive_sha256 and not hmac.compare_digest(actual, request.archive_sha256)
        ):
            raise BackupError(409, "This archive changed after the request was raised; reject it and create a new restore request.")
        request.archive_sha256 = actual
    request.status = "approved" if approve else "rejected"
    request.reviewed_by_user_id = user.id
    request.reviewed_by_display = display_name(user)
    request.reviewed_at = datetime.now(timezone.utc)
    request.review_remarks = remarks.strip()[:1000]
    request.updated_at = datetime.now(timezone.utc)
    audit.record(
        db, organization_id=request.organization_id, actor=user,
        action="restore_approve" if approve else "restore_reject",
        entity_type="backup", entity_id=request.id, entity_label=request.request_number,
        summary=f"{'Approved' if approve else 'Rejected'} restore {request.request_number} of {request.backup_number}"
                + (f": {request.review_remarks[:200]}" if request.review_remarks else ""),
    )
    db.commit()
    return request


def cancel_restore_request(db: Session, request: BackupRestoreRequest, user: User, remarks: str) -> BackupRestoreRequest:
    db.refresh(request, with_for_update=True)
    if request.status in {"restored", "restore_running", "cancelled", "rejected"}:
        raise BackupError(409, f"Request {request.request_number} is {request.status.replace('_', ' ')} and cannot be cancelled.")
    claimed = db.execute(update(BackupRestoreRequest).where(
        BackupRestoreRequest.id == request.id, BackupRestoreRequest.status == request.status,
        BackupRestoreRequest.updated_at == request.updated_at,
    ).values(status="cancelled").execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        raise BackupError(409, "The restore request changed before cancellation.")
    request.status = "cancelled"
    request.lease_expires_at = None
    request.execution_remarks = remarks.strip()[:1000]
    request.updated_at = datetime.now(timezone.utc)
    audit.record(
        db, organization_id=request.organization_id, actor=user, action="restore_cancel",
        entity_type="backup", entity_id=request.id, entity_label=request.request_number,
        summary=f"Cancelled restore {request.request_number}" + (f": {remarks[:200]}" if remarks else ""),
    )
    db.commit()
    return request


def _recover_expired_restore_request(db: Session, request: BackupRestoreRequest) -> None:
    db.refresh(request, with_for_update=True)
    if request.status not in {"validation_running", "restore_running"}:
        return
    now = datetime.now(timezone.utc)
    deadline = as_utc(request.lease_expires_at)
    if deadline is None:
        deadline = (as_utc(request.updated_at) or now) + timedelta(hours=24)
    if deadline > now:
        return
    _claim_expiry(db, request)
    was_restore = request.status == "restore_running"
    if not was_restore:
        db.execute(update(BackupValidation).where(
            BackupValidation.restore_request_id == request.id, BackupValidation.status == "running",
        ).values(status="failed", completed_at=now, error_message="Validation worker lease expired."))
    request.status = "restore_failed" if was_restore else "validation_failed"
    request.lease_expires_at = None
    request.heartbeat_at = now
    request.updated_at = now
    request.error_message = "The worker lease expired. Review the operation and safety backup before retrying."
    audit.record(db, organization_id=request.organization_id, actor=None, action="backup_worker_expired",
                 entity_type="backup", entity_id=request.id, entity_label=request.request_number,
                 summary=request.error_message)
    db.commit()
    raise BackupError(409, request.error_message)


def validate_restore_request(db: Session, request: BackupRestoreRequest, user: User) -> BackupValidation:
    _recover_expired_restore_request(db, request)
    if request.status not in {"approved", "validated", "validation_failed"}:
        raise BackupError(409, "Approve the request before validating it.")
    job = db.get(BackupJob, request.backup_job_id)
    if job is None or job.organization_id != request.organization_id:
        raise BackupError(404, "The backup for this request no longer exists in this workspace.")
    if not job.file_path or not job.checksum_sha256:
        raise BackupError(409, "The backup register is incomplete and cannot be validated for restore.")
    validation = BackupValidation(
        organization_id=request.organization_id,
        validation_number=next_number(db, BackupValidation, BackupValidation.validation_number, request.organization_id, "BRV"),
        restore_request_id=request.id,
        backup_job_id=job.id,
        backup_number=job.backup_number,
        status="running",
        started_by_user_id=user.id,
        started_by_display=display_name(user),
        started_at=datetime.now(timezone.utc),
    )
    claimed = db.execute(update(BackupRestoreRequest).where(
        BackupRestoreRequest.id == request.id, BackupRestoreRequest.status == request.status,
        BackupRestoreRequest.updated_at == request.updated_at,
    ).values(status="validation_running").execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        raise BackupError(409, "The restore request changed before validation.")
    request.status = "validation_running"
    request.lease_expires_at = datetime.now(timezone.utc) + lease_duration()
    request.heartbeat_at = datetime.now(timezone.utc)
    request.updated_at = datetime.now(timezone.utc)
    db.add(validation)
    db.commit()
    lease = WorkerLease(db, request)

    try:
        with lease.pumping(), verified_archive_snapshot(
            Path(job.file_path), (request.archive_sha256 or "", job.checksum_sha256),
        ) as path:
            # Validate every pass against the same bytes, including the dry-run
            # replacement. Execution independently snapshots and checks again.
            validation.verified_sha256 = job.checksum_sha256
            validation.checksum_matched = True
            scanned = scan_archive(path, expected_counts=None)
            with open_archive_read(path) as compression_probe:
                is_gzip = compression_probe.read(2) == b"\x1f\x8b"
            if job.compression in {"gzip", "none"} and (job.compression == "gzip") != is_gzip:
                raise BackupError(422, "The archive compression does not match its registered format.")
            manifest = scanned["manifest"]
            if manifest.get("scope") != job.scope:
                raise BackupError(422, "The archive's scope does not match the backup register.")
            if job.scope == "workspace" and (manifest.get("organization") or {}).get("id") != request.organization_id:
                raise BackupError(403, "The archive belongs to a different workspace.")
            plan = backup_plan(db, job.scope, request.organization_id)
            _validate_archive_plan(scanned, plan)
            missing_tables = [name for name in scanned["counts"] if name not in plan]
            live_counts = _row_counts(db, plan, request.organization_id)
            live_only_tables = sorted(set(plan) - set(scanned["counts"]))
            changed: list[str] = []
            for name, archive_rows in sorted(scanned["counts"].items()):
                if name in missing_tables:
                    continue
                database_rows = live_counts.get(name, 0)
                status = "match" if archive_rows == database_rows else "differs"
                if status == "differs":
                    changed.append(name)
                db.add(BackupValidationTable(
                    organization_id=request.organization_id,
                    validation_id=validation.id,
                    table_name=name,
                    archive_rows=archive_rows,
                    database_rows=database_rows,
                    status=status,
                ))
            for name in live_only_tables:
                db.add(BackupValidationTable(
                    organization_id=request.organization_id,
                    validation_id=validation.id,
                    table_name=name,
                    archive_rows=0,
                    database_rows=live_counts.get(name, 0),
                    status="live_only",
                ))
            # A dry run deletes and re-inserts inside a savepoint, then rolls it back:
            # the strongest proof we can give without touching a single stored row.
            restore_archive(
                db, job, request.organization_id, dry_run=True, archive_path=path,
                expected_live_only=set(live_only_tables),
            )
        lease.renew(db)
        locked_request = db.scalar(
            select(BackupRestoreRequest)
            .where(BackupRestoreRequest.id == request.id, BackupRestoreRequest.updated_at == lease.version)
            .with_for_update().execution_options(populate_existing=True)
        )
        if locked_request is None or locked_request.status != "validation_running":
            raise BackupError(409, "The restore request was cancelled or changed while validation was running.")
        request = locked_request
        validation.dry_run_performed = True
        validation.table_count = len(scanned["counts"])
        validation.row_count = scanned["total_rows"]
        validation.missing_tables = ", ".join(missing_tables)[:2000]
        validation.live_only_tables = ", ".join(live_only_tables)[:2000]
        validation.changed_tables = ", ".join(changed)[:2000]
        validation.status = "passed_with_warnings" if (missing_tables or changed or live_only_tables) else "passed"
        validation.completed_at = datetime.now(timezone.utc)
        request.status = "validated"
        request.validated_at = validation.completed_at
        request.lease_expires_at = None
        request.heartbeat_at = datetime.now(timezone.utc)
        request.updated_at = datetime.now(timezone.utc)
        audit.record(
            db, organization_id=request.organization_id, actor=user, action="restore_validate",
            entity_type="backup", entity_id=validation.id, entity_label=validation.validation_number,
            summary=(
                f"Validated {job.backup_number} for {request.request_number}: {scanned['total_rows']:,} rows, "
                "dry run passed"
                + (f", {len(changed)} table(s) differ from live data" if changed else "")
            ),
        )
        db.commit()
        return validation
    except Exception as error:
        db.rollback()
        validation = db.get(BackupValidation, validation.id) or validation
        validation.status = "failed"
        validation.completed_at = datetime.now(timezone.utc)
        validation.error_message = str(getattr(error, "detail", error))[:2000]
        request = db.scalar(
            select(BackupRestoreRequest)
            .where(BackupRestoreRequest.id == request.id, BackupRestoreRequest.updated_at == lease.version)
            .with_for_update().execution_options(populate_existing=True)
        )
        if request is None or request.status != "validation_running":
            db.commit()
            raise BackupError(409, "The restore request was cancelled or changed while validation was running.") from error
        request.status = "validation_failed"
        request.lease_expires_at = None
        request.heartbeat_at = datetime.now(timezone.utc)
        request.updated_at = datetime.now(timezone.utc)
        audit.record(
            db, organization_id=request.organization_id, actor=user, action="restore_validate_failed",
            entity_type="backup", entity_id=validation.id, entity_label=validation.validation_number,
            summary=f"Validation of {request.backup_number} failed: {validation.error_message[:300]}",
        )
        db.commit()
        return validation


def execute_restore_request(
    db: Session, request: BackupRestoreRequest, user: User, *, confirmation_text: str,
    preserve_live_only_tables: bool = False, remarks: str,
) -> BackupRestoreRequest:
    _recover_expired_restore_request(db, request)
    job = db.get(BackupJob, request.backup_job_id)
    if job is None or job.organization_id != request.organization_id:
        raise BackupError(404, "The backup for this request no longer exists in this workspace.")
    if request.status not in {"validated", "restore_failed"}:
        raise BackupError(409, "The request must be approved and validated before a restore can run.")
    latest = db.scalar(
        select(BackupValidation)
        .where(BackupValidation.restore_request_id == request.id)
        .order_by(BackupValidation.started_at.desc())
    )
    if latest is None or latest.status not in {"passed", "passed_with_warnings"}:
        raise BackupError(409, "There is no passing validation for this request. Validate it again first.")
    expected_live_only = set(db.scalars(select(BackupValidationTable.table_name).where(
        BackupValidationTable.validation_id == latest.id, BackupValidationTable.status == "live_only",
    )))
    if latest.live_only_tables and not preserve_live_only_tables:
        raise BackupError(
            409,
            "This archive omits live tables whose dependencies will be checked again: "
            f"{latest.live_only_tables}. Review the validation and explicitly confirm preservation before running.",
        )
    if not request.archive_sha256 or not latest.verified_sha256 or not job.checksum_sha256:
        raise BackupError(409, "This restore request has no checksum snapshot. Create a new request and validate it again.")
    current_sha256 = sha256_file(ensure_within_root(Path(job.file_path)))
    if (
        not hmac.compare_digest(current_sha256, request.archive_sha256)
        or not hmac.compare_digest(current_sha256, latest.verified_sha256)
        or not hmac.compare_digest(current_sha256, job.checksum_sha256)
    ):
        raise BackupError(409, "The archive changed after approval or validation. Validate a new restore request before continuing.")
    expected = f"{RESTORE_CONFIRM_PREFIX} {job.backup_number}"
    if (confirmation_text or "").strip() != expected:
        raise BackupError(422, f"Type exactly “{expected}” to confirm this restore.")

    # Claim the request before doing slow work. The conditional update is
    # atomic on SQLite and PostgreSQL, and blocks duplicate executors/cancel.
    now = datetime.now(timezone.utc)
    claimed = db.execute(
        update(BackupRestoreRequest)
        .where(
            BackupRestoreRequest.id == request.id,
            BackupRestoreRequest.organization_id == request.organization_id,
            BackupRestoreRequest.status.in_(["validated", "restore_failed"]),
        )
        .values(
            status="restore_running",
            lease_expires_at=now + lease_duration(),
            heartbeat_at=now,
            execution_remarks=remarks.strip()[:1000],
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise BackupError(409, "Another restore operation is already running or the request changed.")
    db.commit()
    db.refresh(request)
    if request.status != "restore_running" or as_utc(request.updated_at) != now:
        raise BackupError(404, "The restore request no longer exists.")

    # A safety archive of the current state is produced (and committed) before
    # anything is replaced, so the restore itself can be undone.
    settings = db.scalar(select(BackupSettings).where(BackupSettings.organization_id == request.organization_id))
    safety = create_job(
        db,
        organization_id=request.organization_id,
        scope=job.scope,
        trigger_source="pre-restore",
        description=f"Automatic safety backup before restoring {job.backup_number}",
        user=user,
    )
    db.commit()
    lease = WorkerLease(db, request)
    with lease.pumping():
        safety = execute_job(db, safety, user=user, settings=settings)
    lease.renew(db)
    # Re-read through a locking query (not the identity map) so a concurrent
    # status change is always observed; expire the cached instance first.
    db.expire_all()
    request = db.scalar(
        select(BackupRestoreRequest)
        .where(BackupRestoreRequest.id == request.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if request is None or request.status != "restore_running":
        raise BackupError(409, "The restore request changed while the safety backup was running.")
    request.pre_restore_backup_number = safety.backup_number if safety.status == "completed" else ""
    if safety.status != "completed":
        request.status = "restore_failed"
        request.lease_expires_at = None
        request.heartbeat_at = datetime.now(timezone.utc)
        request.error_message = "The automatic pre-restore safety backup failed, so the restore was not started."
        request.updated_at = datetime.now(timezone.utc)
        db.commit()
        raise BackupError(409, request.error_message)
    request.status = "restore_running"
    request.lease_expires_at = datetime.now(timezone.utc) + lease_duration()
    request.heartbeat_at = datetime.now(timezone.utc)
    request.execution_remarks = remarks.strip()[:1000]
    request.updated_at = datetime.now(timezone.utc)
    db.commit()
    # The restore may replace (or remove) the acting account itself, so the audit
    # facts are captured now rather than read from an ORM object that may vanish.
    actor_id, actor_email, actor_name = user.id, user.email, user.full_name
    lease = WorkerLease(db, request)
    try:
        with lease.pumping(), verified_archive_snapshot(
            Path(job.file_path),
            (request.archive_sha256, latest.verified_sha256, job.checksum_sha256),
        ) as snapshot_path:
            result = restore_archive(
                db, job, request.organization_id, dry_run=False, archive_path=snapshot_path,
                expected_live_only=expected_live_only,
            )
        lease.renew(db)
        request.status = "restored"
        request.lease_expires_at = None
        request.heartbeat_at = datetime.now(timezone.utc)
        # The archive may predate the acting account, so the FK is only kept when
        # that account still exists; the readable name is always preserved.
        request.executed_by_user_id = actor_id if db.get(User, actor_id) else None
        request.executed_by_display = actor_name or actor_email
        request.executed_at = datetime.now(timezone.utc)
        request.tables_restored = int(result["applied"]["tables"])
        request.rows_restored = int(result["applied"]["rows"])
        request.error_message = ""
        request.updated_at = datetime.now(timezone.utc)
        audit.record(
            db, organization_id=request.organization_id, actor_email=actor_email, actor_name=actor_name,
            action="restore_complete",
            entity_type="backup", entity_id=request.id, entity_label=request.request_number,
            summary=(
                f"Restored {job.backup_number} into the workspace ({request.rows_restored:,} rows across "
                f"{request.tables_restored} tables). Safety backup: {request.pre_restore_backup_number}."
            ),
        )
        db.commit()
        return request
    except Exception as error:
        db.rollback()
        lease.renew(db)
        request = db.get(BackupRestoreRequest, request.id) or request
        request.status = "restore_failed"
        request.lease_expires_at = None
        request.heartbeat_at = datetime.now(timezone.utc)
        request.error_message = str(getattr(error, "detail", error))[:2000]
        request.executed_by_user_id = actor_id if db.get(User, actor_id) else None
        request.executed_by_display = actor_name or actor_email
        request.executed_at = datetime.now(timezone.utc)
        request.updated_at = datetime.now(timezone.utc)
        audit.record(
            db, organization_id=request.organization_id, actor_email=actor_email, actor_name=actor_name,
            action="restore_failed",
            entity_type="backup", entity_id=request.id, entity_label=request.request_number,
            summary=f"Restore of {job.backup_number} failed: {request.error_message[:300]}",
        )
        db.commit()
        return request


def request_validations(db: Session, request_id: str) -> list[BackupValidation]:
    return list(db.scalars(
        select(BackupValidation)
        .where(BackupValidation.restore_request_id == request_id)
        .order_by(BackupValidation.started_at.desc())
    ).all())


def validation_tables(db: Session, validation_id: str) -> list[BackupValidationTable]:
    return list(db.scalars(
        select(BackupValidationTable)
        .where(BackupValidationTable.validation_id == validation_id)
        .order_by(BackupValidationTable.table_name)
    ).all())


# ---------------------------------------------------------------------------
# Workspace readiness
# ---------------------------------------------------------------------------


def readiness(db: Session, organization_id: str) -> dict:
    settings = get_or_create_settings(db, organization_id)
    total_count = int(db.scalar(select(func.count(BackupJob.id)).where(BackupJob.organization_id == organization_id)) or 0)
    completed_filter = (BackupJob.organization_id == organization_id, BackupJob.status == "completed")
    completed_count = int(db.scalar(select(func.count(BackupJob.id)).where(*completed_filter)) or 0)
    total_size = int(db.scalar(select(func.coalesce(func.sum(BackupJob.file_size_bytes), 0)).where(*completed_filter)) or 0)
    latest = db.scalar(select(BackupJob).where(*completed_filter).order_by(BackupJob.created_at.desc()).limit(1))
    recent_failures = db.scalars(select(BackupJob.status).where(
        BackupJob.organization_id == organization_id, BackupJob.status.in_(["failed", "checksum_mismatch"])
    ).order_by(BackupJob.created_at.desc()).limit(10)).all()
    now = datetime.now(timezone.utc)
    warnings: list[str] = []
    directory_ok = True
    directory = ""
    try:
        directory = str(archive_directory(settings, workspace_slug(db, organization_id), organization_id))
        probe_directory(Path(directory))
    except Exception as error:
        directory_ok = False
        warnings.append(f"The backup folder is not writable ({error}).")
    if not settings.enabled:
        warnings.append("Scheduled backups are off. Turn them on so a recent archive always exists.")
    if latest is None:
        warnings.append("This workspace has no completed backup yet.")
    else:
        created = as_utc(latest.created_at) or now
        age_days = (now - created).total_seconds() / 86400
        if age_days > max(1, settings.retention_days):
            warnings.append(f"The newest backup is {age_days:.1f} days old, older than the {settings.retention_days}-day retention window.")
        if latest.status == "completed" and latest.checksum_verified_at is None:
            warnings.append("The newest backup has never been checksum-verified. Verify it to prove the file is intact.")
    open_requests = int(db.scalar(
        select(func.count()).select_from(BackupRestoreRequest).where(
            BackupRestoreRequest.organization_id == organization_id,
            BackupRestoreRequest.status.in_(PROTECTED_REQUEST_STATUSES),
        )
    ) or 0)
    failed_recently = list(recent_failures)
    return {
        "directory": directory,
        "directory_writable": directory_ok,
        "scheduled": settings.enabled,
        "next_run_at": as_utc(settings.next_run_at),
        "last_run_at": as_utc(settings.last_run_at),
        "retention_days": settings.retention_days,
        "keep_minimum": settings.keep_minimum,
        "scope": settings.scope,
        "backup_count": total_count,
        "completed_count": completed_count,
        "open_restore_requests": open_requests,
        "failed_recently": len(failed_recently),
        "total_size_bytes": total_size,
        "latest_backup": latest,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------

_scheduler_started = False
_scheduler_lock = threading.Lock()


def run_due_backups(now: datetime | None = None) -> int:
    """Start every due scheduled backup once. Returns how many were started."""
    moment = as_utc(now) or datetime.now(timezone.utc)
    started = 0
    with SessionLocal() as db:
        dialect = db.get_bind().dialect.name
        if dialect == "postgresql":
            # Cross-process singleton lock: only one worker sweeps due schedules at a time.
            acquired = db.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext('wellcostiq:backup_scheduler'))"))
            if not acquired:
                return 0
        elif dialect == "sqlite":
            db.execute(text("BEGIN IMMEDIATE"))

        due = list(db.scalars(
            select(BackupSettings).where(
                BackupSettings.enabled.is_(True),
                BackupSettings.next_run_at.is_not(None),
            )
        ).all())
        for settings in due:
            next_run = as_utc(settings.next_run_at)
            if next_run is None or next_run > moment:
                continue
            organization_id = settings.organization_id
            try:
                ensure_no_job_running(db, organization_id)
            except BackupError:
                settings.next_run_at = calculate_next_run(settings, moment + timedelta(minutes=5))
                db.commit()
                continue
            # Claim this scheduled slot atomically before releasing the transaction.
            settings.next_run_at = calculate_next_run(settings, moment + timedelta(minutes=1))
            job = create_job(
                db, organization_id=organization_id, scope=settings.scope, trigger_source="scheduled",
                description="Scheduled backup", user=None,
            )
            db.commit()
            execute_job(db, job, settings=settings)
            started += 1
    return started


def recover_stalled_workers() -> None:
    """Recover without replaying work, even for tenants without an enabled schedule."""
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        for model, states in ((BackupJob, RUNNING_JOB_STATUSES),
                              (BackupRestoreRequest, ("validation_running", "restore_running"))):
            candidates = db.execute(select(model.id, model.organization_id).where(
                model.status.in_(states),
                (model.lease_expires_at <= now) | (
                    model.lease_expires_at.is_(None) & (model.updated_at <= now - timedelta(hours=24))
                ),
            )).all()
            for key, organization_id in candidates:
                try:
                    if model is BackupJob:
                        ensure_no_job_running(db, organization_id)
                    else:
                        request = db.get(BackupRestoreRequest, key)
                        if request:
                            _recover_expired_restore_request(db, request)
                except BackupError:
                    # Recovery commits its audit before signalling the operator.
                    pass
                finally:
                    db.rollback()


def _scheduler_loop() -> None:
    while True:
        try:
            recover_stalled_workers()
            run_due_backups()
        except Exception:  # the scheduler must never kill the API process
            log.exception("Scheduled backup check failed")
        time.sleep(30)


def start_scheduler() -> bool:
    global _scheduler_started
    if not get_settings().backup_scheduler_enabled:
        return False
    with _scheduler_lock:
        if _scheduler_started:
            return False
        _scheduler_started = True
        threading.Thread(target=_scheduler_loop, name="backup-scheduler", daemon=True).start()
        return True


# ---------------------------------------------------------------------------
# Uploading an existing archive (disaster recovery from another server)
# ---------------------------------------------------------------------------


def import_archive(db: Session, *, organization_id: str, source: _Snapshot, file_name: str, user: User, description: str) -> BackupJob:
    """Register a previously downloaded archive so it can be validated and restored."""
    manifest = read_manifest(source)
    if manifest.get("scope") == "workspace" and (manifest.get("organization") or {}).get("id") != organization_id:
        raise BackupError(403, "This archive belongs to a different workspace.")
    if manifest.get("scope") == "full" and organization_count(db) > 1:
        raise BackupError(409, "Full-database archives can only be imported into a single-workspace deployment.")
    scanned = scan_archive(source)
    plan = backup_plan(db, manifest["scope"], organization_id)
    _validate_archive_plan(scanned, plan)
    _assert_archive_ownership(source, scanned, plan, organization_id, manifest["scope"], db)
    settings = db.scalar(select(BackupSettings).where(BackupSettings.organization_id == organization_id))
    directory = archive_directory(settings, workspace_slug(db, organization_id), organization_id)
    # The header describes every table in the archive, including the empty ones,
    # so the imported job reports the same shape as the backup it came from.
    described: list[tuple[str, int]] = [
        (str(entry.get("name")), len(entry.get("columns") or []))
        for entry in (manifest.get("tables") or [])
        if isinstance(entry, dict) and entry.get("name")
    ]
    if not described:
        described = [(name, len(scanned["tables"].get(name) or [])) for name in scanned["counts"]]
    job = create_job(
        db, organization_id=organization_id, scope=str(manifest.get("scope") or "workspace"),
        trigger_source="import", description=description or f"Imported archive {file_name}", user=user,
    )
    job.status = "running"
    job.started_at = datetime.now(timezone.utc)
    suffix = ".jsonl.gz" if manifest.get("compression", "gzip") == "gzip" else ".jsonl"
    job.compression = manifest.get("compression", "gzip")
    job.file_name = f"{job.backup_number}_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}_{job.id[:8]}{suffix}"[:255]
    job.file_path = str(directory / job.file_name)
    db.commit()
    created_destination = None
    try:
        destination = ensure_within_root(Path(job.file_path))
        with open_archive_read(source) as incoming, _publish_archive(destination) as artifact:
            shutil.copyfileobj(incoming, artifact.handle)
        created_destination = artifact.identity
        job.status = "completed"
        job.completed_at = datetime.now(timezone.utc)
        job.file_size_bytes = artifact.identity.st_size
        job.checksum_sha256 = artifact.checksum
        job.table_count = len(described)
        job.row_count = scanned["total_rows"]
        job.audit_row_count = scanned["counts"].get("audit_logs", 0)
        job.schema_revision = str(manifest.get("schema_revision") or "")[:40]
        for name, column_count in described:
            db.add(BackupJobTable(
                organization_id=organization_id, job_id=job.id, table_name=name,
                module_group=module_group(name), row_count=scanned["counts"].get(name, 0),
                column_count=column_count,
            ))
        audit.record(
            db, organization_id=organization_id, actor=user, action="backup_import",
            entity_type="backup", entity_id=job.id, entity_label=job.backup_number,
            summary=f"Imported archive {file_name} ({scanned['total_rows']:,} rows) as {job.backup_number}",
        )
        db.commit()
        return job
    except Exception:
        db.rollback()
        if created_destination is not None:
            _discard_created(destination, created_destination)
        job = db.get(BackupJob, job.id)
        if job is not None:
            job.status = "failed"
            if created_destination is None:
                job.file_path = ""
            job.error_message = "The uploaded archive could not be stored."
            db.commit()
        raise


def audit_export(db: Session, job: BackupJob, user: User) -> None:
    audit.record(
        db, organization_id=job.organization_id, actor=user, action="backup_download",
        entity_type="backup", entity_id=job.id, entity_label=job.backup_number,
        summary=f"Downloaded archive {job.backup_number} ({job.file_size_bytes:,} bytes)",
    )
    db.commit()


def delete_job(db: Session, job: BackupJob, user: User) -> BackupJob:
    if job.status in RUNNING_JOB_STATUSES:
        raise BackupError(409, "A running backup cannot be deleted.")
    if job.retention_hold:
        raise BackupError(409, "Remove the retention hold before deleting this archive.")
    if job.id in _protected_job_ids(db, job.organization_id):
        raise BackupError(409, "This archive is referenced by an open restore request. Cancel the request first.")
    path = Path(job.file_path) if job.file_path else None
    if path is not None:
        try:
            safe = ensure_within_root(path)
            unlink_archive(safe, missing_ok=True)
        except (BackupError, OSError) as error:
            log.warning("Archive file %s could not be removed", job.file_path)
            raise BackupError(409, "The archive file could not be safely deleted; its register entry was kept.") from error
    audit.record(
        db, organization_id=job.organization_id, actor=user, action="backup_delete",
        entity_type="backup", entity_id=job.id, entity_label=job.backup_number,
        summary=f"Deleted archive {job.backup_number}",
    )
    db.delete(job)
    db.commit()
    return job


