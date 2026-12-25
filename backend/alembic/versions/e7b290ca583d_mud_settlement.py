"""Enable completion Brine and typed mud section settlements."""
from alembic import op
import sqlalchemy as sa

revision = "e7b290ca583d"
down_revision = "d91c6e3b104a"
branch_labels = None
depends_on = None


def _checks(enabled):
    types = "'WBM', 'OBM', 'SOBM', 'OTHERS'" + (", 'BRINE'" if enabled else "")
    with op.batch_alter_table("mud_cost_section_settings") as batch:
        name = "ck_mud_cost_section_settings_mud_type"
        batch.drop_constraint(name, type_="check")
        batch.create_check_constraint(name, f"mud_type IN ({types})")
    categories = "'Cement Additives', 'Fuel', 'Drill Bits'" + (", 'Mud Chemicals'" if enabled else "")
    kinds = "'cement_additive', 'fuel', 'drill_bit'" + (", 'mud_section'" if enabled else "")
    shape = (
        "((cost_group = 'Services' AND target_kind = 'service' AND service_id IS NOT NULL "
        "AND consumable_category = '' AND item_kind = '') OR "
        "(cost_group = 'Consumables' AND target_kind IN ('consumable_item', 'consumable_category') "
        f"AND service_id IS NULL AND consumable_category IN ({categories})))"
    )
    if enabled:
        shape += (
            " AND (item_kind <> 'mud_section' OR consumable_category = 'Mud Chemicals')"
            " AND (consumable_category <> 'Mud Chemicals' OR (item_kind = 'mud_section' "
            "AND target_kind = 'consumable_item' AND item_id IS NOT NULL "
            "AND ((hole_section_id IS NULL) <> (unplanned_section_id IS NULL))))"
        )
    with op.batch_alter_table("cost_reconciliations") as batch:
        for key, sql in {
            "consumable_category": f"consumable_category IN ('', {categories})",
            "item_kind": f"item_kind IN ('', {kinds})",
            "target_shape": shape,
        }.items():
            name = "ck_cost_recon_" + key
            batch.drop_constraint(name, type_="check")
            batch.create_check_constraint(name, sql)


def upgrade():
    _checks(True)
    op.create_table(
        "mud_settlement_sources",
        sa.Column("reconciliation_id", sa.String(36), sa.ForeignKey("cost_reconciliations.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("line_id", sa.String(36), primary_key=True),
        sa.Column("mud_type", sa.String(10), nullable=False),
        sa.Column("path_id", sa.String(36)),
    )


def downgrade():
    if op.get_bind().scalar(sa.text(
        "SELECT EXISTS (SELECT 1 FROM mud_cost_section_settings WHERE mud_type = 'BRINE' "
        "UNION ALL SELECT 1 FROM cost_reconciliations WHERE item_kind = 'mud_section')"
    )):
        raise RuntimeError("Brine or settlement history requires this schema.")
    op.drop_table("mud_settlement_sources")
    _checks(False)
