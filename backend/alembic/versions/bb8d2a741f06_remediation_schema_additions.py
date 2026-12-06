"""Additive schema for the security remediation follow-ups.

This revision only adds nullable/defaulted fields and new tables; existing UAT
rows and archive data are preserved. It extends the established migration head.
"""
from datetime import datetime, timezone
from typing import Sequence, Union
from uuid import uuid4

from alembic import op
import sqlalchemy as sa

revision: str = "bb8d2a741f06"
down_revision: Union[str, Sequence[str], None] = "a3b7d9e1f402"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _set_audit_organization_fk(ondelete: str) -> None:
    """Change audit retention semantics without dropping any audit rows."""
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table(
            "audit_logs",
            recreate="always",
            naming_convention={"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"},
        ) as batch:
            batch.drop_constraint("fk_audit_logs_organization_id_organizations", type_="foreignkey")
            batch.create_foreign_key(
                "fk_audit_logs_organization_id_organizations", "organizations",
                ["organization_id"], ["id"], ondelete=ondelete,
            )
    elif bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE audit_logs DROP CONSTRAINT audit_logs_organization_id_fkey")
        op.execute(
            "ALTER TABLE audit_logs ADD CONSTRAINT audit_logs_organization_id_fkey "
            f"FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE {ondelete}"
        )


def upgrade() -> None:
    _set_audit_organization_fk("RESTRICT")
    op.add_column("users", sa.Column("admin_locked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("user_notifications", sa.Column("first_read_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("user_notifications", sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True))

    # SQLite cannot ALTER a table to add a foreign key in place; batch mode
    # copies the table atomically there and issues plain ALTERs elsewhere.
    for table in ("well_plan_adjustments", "afe_sow_adjustments"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("created_by_user_id", sa.String(36), nullable=True))
            batch.create_foreign_key(
                f"fk_{table}_created_by_user_id_users", "users",
                ["created_by_user_id"], ["id"], ondelete="SET NULL",
            )
        op.create_index(f"ix_{table}_created_by_user_id", table, ["created_by_user_id"])

    op.add_column("backup_jobs", sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("backup_jobs", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("backup_restore_requests", sa.Column("archive_sha256", sa.String(64), nullable=False, server_default=""))
    op.add_column("backup_restore_requests", sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("backup_restore_requests", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("backup_validations", sa.Column("verified_sha256", sa.String(64), nullable=False, server_default=""))
    op.add_column("backup_validations", sa.Column("live_only_tables", sa.String(2000), nullable=False, server_default=""))

    op.create_table(
        "workspace_storage_usage",
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("used_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("limit_bytes", sa.BigInteger(), nullable=False, server_default="5368709120"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "export_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_id", sa.String(36), nullable=False),
        sa.Column("entity_label", sa.String(255), nullable=False, server_default=""),
        sa.Column("format", sa.String(10), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("stage", sa.String(30), nullable=False, server_default="requested"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("stage IN ('requested','server_generated','client_generated','client_failed')", name="ck_export_events_stage"),
    )
    op.create_index("ix_export_events_organization_id", "export_events", ["organization_id"])
    op.create_index("ix_export_events_actor_user_id", "export_events", ["actor_user_id"])

    # Backfill the distinct approval capability to Owner roles only. Other roles
    # retain their exact grants; administrators can explicitly delegate later.
    connection = op.get_bind()
    owners = connection.execute(sa.text("SELECT id, organization_id FROM roles WHERE is_owner = :owner"), {"owner": True}).all()
    for role_id, organization_id in owners:
        permission_id = connection.execute(
            sa.text("SELECT id FROM permissions WHERE organization_id = :org AND key = :key"),
            {"org": organization_id, "key": "rig-well:plan-approve"},
        ).scalar_one_or_none()
        if permission_id is None:
            permission_id = str(uuid4())
            connection.execute(
                sa.text("INSERT INTO permissions (id, organization_id, key, description, created_at) "
                        "VALUES (:id, :org, :key, :description, :created_at)"),
                {
                    "id": permission_id, "org": organization_id, "key": "rig-well:plan-approve",
                    "description": "Approve rig-well plan adjustments", "created_at": datetime.now(timezone.utc),
                },
            )
        assigned = connection.execute(
            sa.text("SELECT 1 FROM role_permissions WHERE role_id = :role AND permission_id = :permission"),
            {"role": role_id, "permission": permission_id},
        ).first()
        if assigned is None:
            connection.execute(
                sa.text("INSERT INTO role_permissions (role_id, permission_id) VALUES (:role, :permission)"),
                {"role": role_id, "permission": permission_id},
            )


def downgrade() -> None:
    # A rollback must never silently discard audit receipts, quota balances,
    # recovery state, or notification/approval history created after upgrade.
    bind = op.get_bind()
    guards = {
        "export_events": "SELECT COUNT(*) FROM export_events",
        "workspace_storage_usage": "SELECT COUNT(*) FROM workspace_storage_usage",
        "users.admin_locked_at": "SELECT COUNT(*) FROM users WHERE admin_locked_at IS NOT NULL",
        "user_notifications.read/dismiss receipts": (
            "SELECT COUNT(*) FROM user_notifications "
            "WHERE first_read_at IS NOT NULL OR dismissed_at IS NOT NULL"
        ),
        "well_plan_adjustments.created_by_user_id": (
            "SELECT COUNT(*) FROM well_plan_adjustments WHERE created_by_user_id IS NOT NULL"
        ),
        "afe_sow_adjustments.created_by_user_id": (
            "SELECT COUNT(*) FROM afe_sow_adjustments WHERE created_by_user_id IS NOT NULL"
        ),
        "backup_jobs lease history": (
            "SELECT COUNT(*) FROM backup_jobs WHERE lease_expires_at IS NOT NULL OR heartbeat_at IS NOT NULL"
        ),
        "backup_restore_requests recovery state": (
            "SELECT COUNT(*) FROM backup_restore_requests WHERE archive_sha256 <> '' "
            "OR lease_expires_at IS NOT NULL OR heartbeat_at IS NOT NULL"
        ),
        "backup_validations verification history": (
            "SELECT COUNT(*) FROM backup_validations WHERE verified_sha256 <> '' OR live_only_tables <> ''"
        ),
    }
    populated = [name for name, sql in guards.items() if bind.execute(sa.text(sql)).scalar_one()]
    if populated:
        raise RuntimeError(
            "Refusing to downgrade remediation schema because it would discard live data: "
            + ", ".join(populated)
        )

    op.drop_index("ix_export_events_actor_user_id", table_name="export_events")
    op.drop_index("ix_export_events_organization_id", table_name="export_events")
    op.drop_table("export_events")
    op.drop_table("workspace_storage_usage")
    op.drop_column("backup_validations", "live_only_tables")
    op.drop_column("backup_validations", "verified_sha256")
    op.drop_column("backup_restore_requests", "heartbeat_at")
    op.drop_column("backup_restore_requests", "lease_expires_at")
    op.drop_column("backup_restore_requests", "archive_sha256")
    op.drop_column("backup_jobs", "heartbeat_at")
    op.drop_column("backup_jobs", "lease_expires_at")
    for table in ("afe_sow_adjustments", "well_plan_adjustments"):
        op.drop_index(f"ix_{table}_created_by_user_id", table_name=table)
        # The column carries a foreign key, so SQLite needs the same batched
        # table rebuild used on upgrade to drop it and its constraint together.
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"fk_{table}_created_by_user_id_users", type_="foreignkey")
            batch.drop_column("created_by_user_id")
    op.drop_column("user_notifications", "dismissed_at")
    op.drop_column("user_notifications", "first_read_at")
    op.drop_column("users", "admin_locked_at")
    # Deliberately keep ON DELETE RESTRICT even on downgrade: restoring CASCADE
    # would make archived audit entries disappear when an organization is removed.
