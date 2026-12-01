"""Unplanned sections: cost-only hole sections drilled outside the AFE plan.

Revision ID: d3e8f1a6b572
Revises: c7d8e9f0a1b2
"""

from alembic import op
import sqlalchemy as sa

revision = "d3e8f1a6b572"
down_revision = "c7d8e9f0a1b2"
branch_labels = None
depends_on = None

NUMERIC = sa.Numeric(28, 10)


def upgrade():
    op.create_table(
        "daily_cost_unplanned_sections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("well_id", sa.String(36), sa.ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("hole_section_id", sa.String(36), sa.ForeignKey("hole_sections.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("section_code_snapshot", sa.String(50), nullable=False),
        sa.Column("section_name_snapshot", sa.String(150), nullable=False),
        sa.Column("from_depth", NUMERIC, nullable=True),
        sa.Column("to_depth", NUMERIC, nullable=True),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(255), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("scope IN ('drilling', 'completion')", name="ck_daily_cost_unplanned_scope"),
        sa.CheckConstraint("from_depth IS NULL OR from_depth >= 0", name="ck_daily_cost_unplanned_from"),
        sa.CheckConstraint(
            "from_depth IS NULL OR to_depth IS NULL OR to_depth >= from_depth",
            name="ck_daily_cost_unplanned_depths",
        ),
    )
    op.create_index(
        "ix_daily_cost_unplanned_well_scope", "daily_cost_unplanned_sections", ["organization_id", "well_id", "scope"]
    )
    op.create_index("ix_daily_cost_unplanned_sections_organization_id", "daily_cost_unplanned_sections", ["organization_id"])
    op.create_index("ix_daily_cost_unplanned_sections_well_id", "daily_cost_unplanned_sections", ["well_id"])
    op.create_index("ix_daily_cost_unplanned_sections_hole_section_id", "daily_cost_unplanned_sections", ["hole_section_id"])

    op.create_table(
        "daily_cost_unplanned_section_phases",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "unplanned_section_id", sa.String(36),
            sa.ForeignKey("daily_cost_unplanned_sections.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("phase_id", sa.String(36), sa.ForeignKey("phases.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("phase_code_snapshot", sa.String(50), nullable=False),
        sa.Column("phase_name_snapshot", sa.String(150), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.UniqueConstraint("unplanned_section_id", "phase_id", name="uq_daily_cost_unplanned_phase"),
    )
    op.create_index("ix_daily_cost_unplanned_section_phases_organization_id", "daily_cost_unplanned_section_phases", ["organization_id"])
    op.create_index("ix_daily_cost_unplanned_section_phases_unplanned_section_id", "daily_cost_unplanned_section_phases", ["unplanned_section_id"])
    op.create_index("ix_daily_cost_unplanned_section_phases_phase_id", "daily_cost_unplanned_section_phases", ["phase_id"])

    for table in ("daily_cost_service_lines", "daily_cost_consumable_lines"):
        # SQLite cannot add a constraint in place, so the column and its foreign
        # key are created through batch mode (the same pattern as earlier revisions).
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("unplanned_section_id", sa.String(36), nullable=True))
            batch.create_foreign_key(
                f"fk_{table}_unplanned_section", "daily_cost_unplanned_sections",
                ["unplanned_section_id"], ["id"], ondelete="RESTRICT",
            )
        op.create_index(f"ix_{table}_unplanned_section_id", table, ["unplanned_section_id"])

    op.add_column(
        "daily_cost_entries",
        sa.Column("unplanned_services_total", NUMERIC, server_default="0", nullable=False),
    )
    op.add_column(
        "daily_cost_entries",
        sa.Column("unplanned_consumables_total", NUMERIC, server_default="0", nullable=False),
    )


def downgrade():
    # Refuse rather than silently re-price history: an unplanned line has no AFE
    # allowance, so removing the link would move its cost into the wrong budget.
    bind = op.get_bind()
    linked = bind.execute(
        sa.text(
            "SELECT (SELECT COUNT(*) FROM daily_cost_service_lines WHERE unplanned_section_id IS NOT NULL) + "
            "(SELECT COUNT(*) FROM daily_cost_consumable_lines WHERE unplanned_section_id IS NOT NULL)"
        )
    ).scalar()
    if linked:
        raise RuntimeError(
            "Cannot downgrade: daily cost lines use unplanned sections. Remove or re-enter those lines first."
        )
    op.drop_column("daily_cost_entries", "unplanned_consumables_total")
    op.drop_column("daily_cost_entries", "unplanned_services_total")
    for table in ("daily_cost_consumable_lines", "daily_cost_service_lines"):
        op.drop_index(f"ix_{table}_unplanned_section_id", table_name=table)
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"fk_{table}_unplanned_section", type_="foreignkey")
            batch.drop_column("unplanned_section_id")
    op.drop_table("daily_cost_unplanned_section_phases")
    op.drop_table("daily_cost_unplanned_sections")
