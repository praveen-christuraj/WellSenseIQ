"""Casing & completion policies: Master Data, and one policy per well scope.

Revision ID: e5f2a9c3d814
Revises: d3e8f1a6b572
"""

from alembic import op
import sqlalchemy as sa

revision = "e5f2a9c3d814"
down_revision = "d3e8f1a6b572"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "casing_completion_policies",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("description", sa.String(500), server_default="", nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("policy_code", sa.String(50), nullable=False),
        sa.Column("policy_name", sa.String(150), nullable=False),
        sa.Column("policy_scope", sa.String(20), server_default="Drilling", nullable=False),
        sa.UniqueConstraint("organization_id", "policy_scope", "policy_code", name="uq_casing_policies_org_scope_code"),
        sa.CheckConstraint("policy_scope IN ('Drilling', 'Completion')", name="ck_casing_policies_scope"),
    )
    op.create_index("ix_casing_completion_policies_organization_id", "casing_completion_policies", ["organization_id"])

    # SQLite cannot add a constraint in place; batch mode rebuilds the table, as earlier revisions do.
    with op.batch_alter_table("wells") as batch:
        batch.add_column(sa.Column("drilling_casing_policy_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("completion_casing_policy_id", sa.String(36), nullable=True))
        batch.create_foreign_key(
            "fk_wells_drilling_casing_policy", "casing_completion_policies",
            ["drilling_casing_policy_id"], ["id"], ondelete="RESTRICT",
        )
        batch.create_foreign_key(
            "fk_wells_completion_casing_policy", "casing_completion_policies",
            ["completion_casing_policy_id"], ["id"], ondelete="RESTRICT",
        )
    op.create_index("ix_wells_drilling_casing_policy_id", "wells", ["drilling_casing_policy_id"])
    op.create_index("ix_wells_completion_casing_policy_id", "wells", ["completion_casing_policy_id"])


def downgrade():
    op.drop_index("ix_wells_completion_casing_policy_id", table_name="wells")
    op.drop_index("ix_wells_drilling_casing_policy_id", table_name="wells")
    with op.batch_alter_table("wells") as batch:
        batch.drop_constraint("fk_wells_completion_casing_policy", type_="foreignkey")
        batch.drop_constraint("fk_wells_drilling_casing_policy", type_="foreignkey")
        batch.drop_column("completion_casing_policy_id")
        batch.drop_column("drilling_casing_policy_id")
    op.drop_index("ix_casing_completion_policies_organization_id", table_name="casing_completion_policies")
    op.drop_table("casing_completion_policies")
