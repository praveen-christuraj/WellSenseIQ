"""Add user-based digital IDVS verification and approval.

Revision ID: f8a1c6d2e940
Revises: e5f2a9c3d814

The manual sign-off names are replaced for new IDVS records by workspace users
assigned to Prepared By, Checked By, Verified By and Approved By. Each stage is
signed sequentially and independently; the same user may hold more than one
stage. The dated milestone workflow is unchanged, but new IDVS records must
complete digital approval before the first milestone submit.

Existing invoices are marked ``not_required`` so they continue through their
current milestone workflow without being forced through the new chain. Legacy
signatory tables and their snapshots are intentionally retained for history.
"""
from datetime import datetime, timezone
from typing import Sequence, Union
from uuid import uuid4

from alembic import op
import sqlalchemy as sa


revision: str = "f8a1c6d2e940"
down_revision: Union[str, None] = "e5f2a9c3d814"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ROLE_SQL = "'prepared', 'checked', 'verified', 'approved'"
APPROVAL_STATUS_SQL = (
    "'draft', 'pending_check', 'pending_verification', 'pending_approval', "
    "'approved', 'returned', 'not_required'"
)
CAPABILITIES = {
    "invoice-processing:prepare": (
        "Submit an assigned IDVS for digital approval",
        ("invoice-processing:create", "invoice-processing:update"),
    ),
    "invoice-processing:check": (
        "Perform the Checked By stage of digital IDVS approval",
        ("invoice-processing:verify",),
    ),
    "invoice-processing:verify-approval": (
        "Perform the Verified By stage of digital IDVS approval",
        ("invoice-processing:verify",),
    ),
    "invoice-processing:approve-approval": (
        "Perform the Approved By stage of digital IDVS approval",
        ("invoice-processing:approve",),
    ),
}


def _seed_capabilities(bind) -> None:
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
        existing = {
            row.key: row.id for row in bind.execute(
                sa.select(permissions.c.key, permissions.c.id).where(
                    permissions.c.organization_id == organization_id
                )
            )
        }
        role_rows = list(bind.execute(
            sa.select(roles.c.id, roles.c.is_owner).where(roles.c.organization_id == organization_id)
        ))
        role_grants: dict[str, set[str]] = {role_id: set() for role_id, _ in role_rows}
        for role_id, permission_id in bind.execute(
            sa.select(role_permissions.c.role_id, role_permissions.c.permission_id)
            .select_from(role_permissions.join(
                roles, roles.c.id == role_permissions.c.role_id
            ))
            .where(roles.c.organization_id == organization_id)
        ):
            role_grants.setdefault(role_id, set()).add(permission_id)
        owner_role_ids = {role_id for role_id, is_owner in role_rows if is_owner}
        for key, (description, source_keys) in CAPABILITIES.items():
            permission_id = existing.get(key)
            if permission_id is None:
                permission_id = str(uuid4())
                bind.execute(permissions.insert().values(
                    id=permission_id, organization_id=organization_id, key=key,
                    description=description, created_at=datetime.now(timezone.utc),
                ))
                existing[key] = permission_id
            source_ids = [existing[source] for source in source_keys if source in existing]
            for role_id, _ in role_rows:
                should_grant = role_id in owner_role_ids or any(
                    source_id in role_grants.get(role_id, set()) for source_id in source_ids
                )
                if should_grant and permission_id not in role_grants.get(role_id, set()):
                    bind.execute(role_permissions.insert().values(
                        role_id=role_id, permission_id=permission_id,
                    ))
                    role_grants.setdefault(role_id, set()).add(permission_id)


def upgrade() -> None:
    with op.batch_alter_table("invoice_idvs") as batch:
        batch.add_column(sa.Column(
            "approval_status", sa.String(length=30), server_default="draft", nullable=False,
        ))
        batch.add_column(sa.Column(
            "approval_cycle", sa.Integer(), server_default="0", nullable=False,
        ))
        batch.add_column(sa.Column("approval_submitted_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("approval_completed_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_check_constraint(
            "ck_invoice_idvs_approval_status", f"approval_status IN ({APPROVAL_STATUS_SQL})"
        )
    op.create_index(
        "ix_invoice_idvs_org_approval", "invoice_idvs",
        ["organization_id", "is_deleted", "approval_status"], unique=False,
    )
    op.create_index(
        op.f("ix_invoice_idvs_approval_status"), "invoice_idvs", ["approval_status"], unique=False,
    )
    # Historical invoices are exempt from the new approval chain.
    op.execute("UPDATE invoice_idvs SET approval_status = 'not_required'")

    op.create_table(
        "invoice_signoff_members",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("signoff_role", sa.String(length=20), nullable=False),
        sa.Column("designation", sa.String(length=150), server_default="", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=255), server_default="", nullable=False),
        sa.Column("updated_by", sa.String(length=255), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"signoff_role IN ({ROLE_SQL})", name="ck_invoice_signoff_members_role"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id", "user_id", "signoff_role",
            name="uq_invoice_signoff_members_org_user_role",
        ),
    )
    op.create_index(
        "ix_invoice_signoff_members_org_role", "invoice_signoff_members",
        ["organization_id", "signoff_role", "is_active"], unique=False,
    )
    op.create_index(
        op.f("ix_invoice_signoff_members_organization_id"), "invoice_signoff_members",
        ["organization_id"], unique=False,
    )
    op.create_index(
        op.f("ix_invoice_signoff_members_user_id"), "invoice_signoff_members",
        ["user_id"], unique=False,
    )

    op.create_table(
        "invoice_idvs_approvals",
        sa.Column("signoff_role", sa.String(length=20), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=True),
        sa.Column("user_name", sa.String(length=160), server_default="", nullable=False),
        sa.Column("user_email", sa.String(length=255), server_default="", nullable=False),
        sa.Column("designation", sa.String(length=150), server_default="", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("remarks", sa.String(length=1000), server_default="", nullable=False),
        sa.Column("acted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("invoice_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"signoff_role IN ({ROLE_SQL})", name="ck_invoice_idvs_approvals_role"),
        sa.CheckConstraint("status IN ('pending', 'signed')", name="ck_invoice_idvs_approvals_status"),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoice_idvs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("invoice_id", "signoff_role", name="uq_invoice_idvs_approvals_role"),
    )
    op.create_index(
        "ix_invoice_idvs_approvals_org_user_status", "invoice_idvs_approvals",
        ["organization_id", "user_id", "status"], unique=False,
    )
    op.create_index(
        "ix_invoice_idvs_approvals_invoice_order", "invoice_idvs_approvals",
        ["invoice_id", "sort_order"], unique=False,
    )
    op.create_index(
        op.f("ix_invoice_idvs_approvals_organization_id"), "invoice_idvs_approvals",
        ["organization_id"], unique=False,
    )
    op.create_index(
        op.f("ix_invoice_idvs_approvals_user_id"), "invoice_idvs_approvals",
        ["user_id"], unique=False,
    )

    op.create_table(
        "invoice_approval_events",
        sa.Column("cycle", sa.Integer(), server_default="0", nullable=False),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("signoff_role", sa.String(length=20), nullable=True),
        sa.Column("from_status", sa.String(length=30), server_default="", nullable=False),
        sa.Column("to_status", sa.String(length=30), server_default="", nullable=False),
        sa.Column("actor_user_id", sa.String(length=36), nullable=True),
        sa.Column("actor_name", sa.String(length=160), server_default="", nullable=False),
        sa.Column("remarks", sa.String(length=1000), server_default="", nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("invoice_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "action IN ('submitted', 'checked', 'verified', 'approved', 'returned', "
            "'reassigned', 'reopened')",
            name="ck_invoice_approval_events_action",
        ),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoice_idvs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_invoice_approval_events_invoice_created", "invoice_approval_events",
        ["invoice_id", "created_at"], unique=False,
    )
    op.create_index(
        "ix_invoice_approval_events_org_created", "invoice_approval_events",
        ["organization_id", "created_at"], unique=False,
    )
    op.create_index(
        op.f("ix_invoice_approval_events_organization_id"), "invoice_approval_events",
        ["organization_id"], unique=False,
    )

    _seed_capabilities(op.get_bind())


def downgrade() -> None:
    keys = ", ".join(f"'{key}'" for key in CAPABILITIES)
    op.execute(
        "DELETE FROM role_permissions WHERE permission_id IN "
        f"(SELECT id FROM permissions WHERE key IN ({keys}))"
    )
    op.execute(f"DELETE FROM permissions WHERE key IN ({keys})")
    op.drop_index(op.f("ix_invoice_approval_events_organization_id"), table_name="invoice_approval_events")
    op.drop_index("ix_invoice_approval_events_org_created", table_name="invoice_approval_events")
    op.drop_index("ix_invoice_approval_events_invoice_created", table_name="invoice_approval_events")
    op.drop_table("invoice_approval_events")
    op.drop_index(op.f("ix_invoice_idvs_approvals_user_id"), table_name="invoice_idvs_approvals")
    op.drop_index(op.f("ix_invoice_idvs_approvals_organization_id"), table_name="invoice_idvs_approvals")
    op.drop_index("ix_invoice_idvs_approvals_invoice_order", table_name="invoice_idvs_approvals")
    op.drop_index("ix_invoice_idvs_approvals_org_user_status", table_name="invoice_idvs_approvals")
    op.drop_table("invoice_idvs_approvals")
    op.drop_index(op.f("ix_invoice_signoff_members_user_id"), table_name="invoice_signoff_members")
    op.drop_index(op.f("ix_invoice_signoff_members_organization_id"), table_name="invoice_signoff_members")
    op.drop_index("ix_invoice_signoff_members_org_role", table_name="invoice_signoff_members")
    op.drop_table("invoice_signoff_members")
    op.drop_index(op.f("ix_invoice_idvs_approval_status"), table_name="invoice_idvs")
    op.drop_index("ix_invoice_idvs_org_approval", table_name="invoice_idvs")
    with op.batch_alter_table("invoice_idvs") as batch:
        batch.drop_constraint("ck_invoice_idvs_approval_status", type_="check")
        batch.drop_column("approval_completed_at")
        batch.drop_column("approval_submitted_at")
        batch.drop_column("approval_cycle")
        batch.drop_column("approval_status")
