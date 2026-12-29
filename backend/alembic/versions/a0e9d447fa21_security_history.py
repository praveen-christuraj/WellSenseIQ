"""Preserve legacy administrator holds and recover known notification reads."""
import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "a0e9d447fa21"
down_revision = "f8c31b6a029e"
branch_labels = depends_on = None

log = logging.getLogger("alembic.runtime.migration")


def _utc(value):
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def upgrade():
    db = op.get_bind()
    now = datetime.now(timezone.utc)
    metadata = sa.MetaData()
    users = sa.Table("users", metadata, autoload_with=db, resolve_fks=False)
    resets = sa.Table("password_reset_requests", metadata, autoload_with=db, resolve_fks=False)
    audit = sa.Table("audit_logs", metadata, autoload_with=db, resolve_fks=False)
    notices = sa.Table("user_notifications", metadata, autoload_with=db, resolve_fks=False)

    # Automatic locks are at most one day. Before bb8d2a741f06 both
    # administrator lock routes stored the exact lock instant plus 36500 days.
    long_hold = users.c.locked_until > now + timedelta(days=1)
    candidates = db.execute(sa.select(
        users.c.id, users.c.organization_id, users.c.created_at, users.c.locked_until,
    ).where(users.c.admin_locked_at.is_(None), long_hold).with_for_update()).all()
    converted = 0
    for row in candidates:
        started = _utc(row.locked_until) - timedelta(days=36500)
        if not row.created_at or not _utc(row.created_at) <= started <= now:
            continue
        # Retain the original deadline as historical evidence until explicit unlock.
        db.execute(users.update().where(users.c.id == row.id).values(admin_locked_at=started))
        db.execute(audit.insert().values(
            id=str(uuid4()), organization_id=row.organization_id, created_at=now,
            actor_name="Migration a0e9d447fa21", actor_email="", action="migrate",
            entity_type="user", entity_id=row.id, entity_label="Administrative hold",
            summary="Recovered administrative lock time from the legacy 36500-day deadline.",
            ip_address="", user_agent="",
        ))
        converted += 1

    held = sa.exists(sa.select(1).select_from(users).where(
        users.c.id == resets.c.user_id, users.c.organization_id == resets.c.organization_id,
        sa.or_(users.c.admin_locked_at.is_not(None), long_hold,
               sa.and_(users.c.locked_until > now, users.c.failed_logins == 0)),
    ))
    expired = db.execute(resets.update().where(
        resets.c.status == "approved", held,
    ).values(status="expired", reset_token_hash=None, reset_token_expires_at=None))

    # A surviving read timestamp is the earliest evidence available. Do not
    # infer a read after dismissal, before delivery, or from an unread row.
    reads = db.execute(notices.update().where(
        notices.c.first_read_at.is_(None), notices.c.read_at.is_not(None),
        notices.c.read_at >= notices.c.created_at, notices.c.read_at <= now,
        sa.or_(notices.c.dismissed_at.is_(None), notices.c.read_at <= notices.c.dismissed_at),
    ).values(first_read_at=notices.c.read_at))
    log.info("Recovered %d holds, %d long holds require review, expired %d approvals, "
             "recovered %d read receipts", converted, len(candidates) - converted,
             expired.rowcount, reads.rowcount)


def downgrade():
    # Both fields already existed. Never reopen a reset code, unlock an
    # account or erase a read receipt when reverting the application.
    pass
