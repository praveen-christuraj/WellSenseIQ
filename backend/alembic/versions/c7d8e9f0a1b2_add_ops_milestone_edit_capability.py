"""Add milestone edit permission and backfill legacy report origins.

The milestone origin (spud / side-track / completion start date & time) is
entered once per well and scope on the first daily report. Editing the instant
after it is set requires this capability; first entry uses ops-report:update.
Existing workspaces receive the permission record and their owner role is
granted it. Other roles stay unchanged until an administrator assigns it.

Legacy report ``spud_date`` values are migrated to midnight WAT only when the
Well scope has no precise origin. The label retains a date-only flag because
the old report field did not carry a time. Printed DFS remains validation-only.

Revision ID: c7d8e9f0a1b2
Revises: a19f4c8e7b12
"""
from datetime import date, datetime, time, timezone
from typing import Sequence, Union
from uuid import uuid4
from zoneinfo import ZoneInfo

from alembic import op
import sqlalchemy as sa

revision: str = "c7d8e9f0a1b2"
down_revision: Union[str, None] = "a19f4c8e7b12"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

KEY = "ops-report:milestone-edit"
DESCRIPTION = "Edit the milestone origin date & time after it is first set"
WAT = ZoneInfo("Africa/Lagos")
UTC = timezone.utc


def _rank_instant(period_start: datetime | None, report_date: date, created_at: datetime | None) -> datetime:
    """Sortable UTC instant; a missing period uses report_date 00:00 WAT."""
    if period_start is None:
        return datetime.combine(report_date, time.min, tzinfo=WAT).astimezone(UTC)
    if period_start.tzinfo is None or period_start.utcoffset() is None:
        return period_start.replace(tzinfo=UTC)
    return period_start.astimezone(UTC)


def _backfill_legacy_origins(bind) -> None:
    wells = sa.table(
        "wells",
        sa.column("id", sa.String(36)),
        sa.column("drilling_spud_at", sa.DateTime()),
        sa.column("completion_spud_at", sa.DateTime()),
        sa.column("drilling_milestone_label", sa.String(80)),
        sa.column("completion_milestone_label", sa.String(80)),
    )
    reports = sa.table(
        "ops_daily_reports",
        sa.column("id", sa.String(36)),
        sa.column("well_id", sa.String(36)),
        sa.column("scope", sa.String(20)),
        sa.column("report_date", sa.Date()),
        sa.column("period_start_at", sa.DateTime(timezone=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("spud_date", sa.Date()),
        sa.column("is_deleted", sa.Boolean()),
    )
    well_rows = list(bind.execute(sa.select(wells)).mappings())
    legacy_rows = list(
        bind.execute(
            sa.select(
                reports.c.well_id,
                reports.c.scope,
                reports.c.report_date,
                reports.c.period_start_at,
                reports.c.created_at,
                reports.c.spud_date,
            ).where(reports.c.is_deleted.is_(False), reports.c.spud_date.is_not(None))
        ).mappings()
    )
    by_scope: dict[tuple[str, str], list] = {}
    for row in legacy_rows:
        if row["scope"] in ("drilling", "completion"):
            by_scope.setdefault((row["well_id"], row["scope"]), []).append(row)

    for well in well_rows:
        well_id = well["id"]
        values = {}
        for scope in ("drilling", "completion"):
            spud_column = f"{scope}_spud_at"
            label_column = f"{scope}_milestone_label"
            current_spud = well[spud_column]
            current_label = (well[label_column] or "").strip()
            default_label = "Completion start date & time" if scope == "completion" else "Spud date & time"
            if current_spud is not None:
                if not current_label:
                    values[label_column] = default_label
                continue
            candidates = by_scope.get((well_id, scope), [])
            if not candidates:
                continue
            source = min(
                candidates,
                key=lambda row: (
                    _rank_instant(row["period_start_at"], row["report_date"], row["created_at"]),
                    row["report_date"],
                    str(row["id"]),
                ),
            )
            # The legacy date column is date-only; midnight is an explicit WAT
            # placeholder, not a claim that the operation began at that time.
            values[spud_column] = datetime.combine(source["spud_date"], time.min)
            values[label_column] = f"{default_label} (date-only legacy)"[:80]
        if values:
            bind.execute(wells.update().where(wells.c.id == well_id).values(**values))


def upgrade() -> None:
    bind = op.get_bind()
    organizations = sa.table("organizations", sa.column("id", sa.String(36)))
    permissions = sa.table(
        "permissions",
        sa.column("id", sa.String(36)),
        sa.column("organization_id", sa.String(36)),
        sa.column("key", sa.String(100)),
        sa.column("description", sa.String(500)),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    roles = sa.table(
        "roles",
        sa.column("id", sa.String(36)),
        sa.column("organization_id", sa.String(36)),
        sa.column("is_owner", sa.Boolean()),
    )
    role_permissions = sa.table(
        "role_permissions",
        sa.column("role_id", sa.String(36)),
        sa.column("permission_id", sa.String(36)),
    )
    for (organization_id,) in bind.execute(sa.select(organizations.c.id)):
        permission_id = bind.execute(
            sa.select(permissions.c.id).where(
                permissions.c.organization_id == organization_id, permissions.c.key == KEY
            )
        ).scalar_one_or_none()
        if permission_id is None:
            permission_id = str(uuid4())
            bind.execute(
                permissions.insert().values(
                    id=permission_id,
                    organization_id=organization_id,
                    key=KEY,
                    description=DESCRIPTION,
                    created_at=datetime.now(UTC),
                )
            )
        owner_role_id = bind.execute(
            sa.select(roles.c.id).where(
                roles.c.organization_id == organization_id, roles.c.is_owner.is_(True)
            )
        ).scalar_one_or_none()
        if owner_role_id:
            assigned = bind.execute(
                sa.select(role_permissions.c.role_id).where(
                    role_permissions.c.role_id == owner_role_id,
                    role_permissions.c.permission_id == permission_id,
                )
            ).first()
            if assigned is None:
                bind.execute(
                    role_permissions.insert().values(role_id=owner_role_id, permission_id=permission_id)
                )
    _backfill_legacy_origins(bind)


def downgrade() -> None:
    # The date-only origin backfill is deliberately not reversed: it is useful
    # persisted history, while dropping it would silently remove the well clock.
    op.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE key = 'ops-report:milestone-edit')"
        )
    )
    op.execute(sa.text("DELETE FROM permissions WHERE key = 'ops-report:milestone-edit'"))
