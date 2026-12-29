"""Exercise the Stage 1 data correction without external services."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from runpy import run_path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_security_history_is_repeatable():
    from app.models import AuditLog, PasswordResetRequest, User, UserNotification

    revision = Path(__file__).parents[1] / "alembic/versions/a0e9d447fa21_security_history.py"
    upgrade = run_path(str(revision))["upgrade"]
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    before = now - timedelta(days=10)
    started = now - timedelta(days=2)
    tables = [model.__table__ for model in (User, UserNotification, PasswordResetRequest, AuditLog)]
    users, notices, resets, audit = tables
    with sa.create_engine("sqlite://").begin() as db:
        for table in tables:
            table.create(db)
        for key, deadline, failures in (
            ("legacy", started + timedelta(days=36500), 0),
            ("automatic", now + timedelta(minutes=10), 5),
            ("ambiguous", now + timedelta(days=30), 0),
        ):
            db.execute(users.insert().values(
                id=key, organization_id="org", email=key, full_name=key, password_hash="unused",
                created_at=before, failed_logins=failures, locked_until=deadline,
            ))
            db.execute(resets.insert().values(
                id=key, organization_id="org", user_id=key, request_number=key,
                status="approved", reset_token_hash=key, reset_token_expires_at=deadline,
            ))
        for key, read, first, dismissed in (
            ("known", started, None, None), ("unknown", None, None, None),
            ("retained", started, before, None), ("late", started, None, before),
        ):
            db.execute(notices.insert().values(
                id=key, organization_id="org", recipient_user_id="legacy", title=key,
                message=key, created_at=before, read_at=read, first_read_at=first, dismissed_at=dismissed,
            ))
        with Operations.context(MigrationContext.configure(db)):
            upgrade()
            upgrade()
        assert dict(db.execute(sa.select(users.c.id, users.c.admin_locked_at)).all()) == {
            "legacy": started, "automatic": None, "ambiguous": None,
        }
        assert db.scalar(sa.select(sa.func.count()).select_from(audit)) == 1
        assert dict(db.execute(sa.select(resets.c.id, resets.c.reset_token_hash)).all()) == {
            "legacy": None, "automatic": "automatic", "ambiguous": None,
        }
        assert dict(db.execute(sa.select(notices.c.id, notices.c.first_read_at)).all()) == {
            "known": started, "unknown": None, "retained": before, "late": None,
        }
