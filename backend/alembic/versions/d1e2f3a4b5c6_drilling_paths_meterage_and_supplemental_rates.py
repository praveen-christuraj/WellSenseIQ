"""Drilling paths, wellbore register, engineering meterage, AFE path coverage,
path worksheets, supplemental rate snapshots and the rollout switch.

Additive Revision 2 migration (PostgreSQL and SQLite compatible, zero JSON
columns, no drop/recreate of business data, no rewriting of approved
snapshots):

* ``well_drilling_paths`` — durable PH/MH/ST identities with immutable origin
  (a sidetrack always carries ``unplanned_field_decision``).
* ``well_section_instances`` — permanent wellbore (WB) occurrences per path.
* ``well_path_origins`` — where a branch kicked off (parent path/section,
  kick-off MD, evidence, approval) with no Operations foreign key.
* ``well_occurrence_events`` — append-only typed path/section events with one
  effective start per occurrence.
* ``well_rig_assignments`` — dated rig assignments (one open primary per
  well/scope).
* ``well_path_policy_history`` — effective policy per path (one open row).
* ``well_drilled_intervals`` — the shared engineering meterage ledger with
  raw input, canonical metres, work kind, verification and correction links.
* ``afe_path_assignments`` — AFE coverage of paths/sections with funding kind.
* ``daily_cost_supplemental_rate_snapshots`` — §5.5 supplemental prices
  captured at first committed use of an item added after the rate lock; the
  original catalogue lock is never rewritten.
* ``daily_cost_path_worksheets`` — one worksheet per path or the explicit
  Common bucket under a daily header (``bucket_key`` enforces one common).
* ``wellbore_rollout_settings`` — organization-scoped compatibility switch
  defaulting to legacy behaviour (enhanced writes off).
* ``well_sections`` gains nullable ``path_id`` / ``instance_id`` durable
  identity links; the four daily-cost line tables gain ``worksheet_id`` and
  ``supplemental_rate_snapshot_id`` provenance columns.
* Two narrowly scoped capabilities (``rig-well:paths``,
  ``rig-well:verify``) are seeded per workspace and granted to the owner role.
* Idempotent backfill: every well with configured drilling sections receives
  one default ``MH-01`` path and one ``WB-###`` instance per section row
  (ordinary unambiguous drilling records only — PH-only and undecided cases
  are never given a blind MH).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d1e2f3a4b5c6"
down_revision: Union[str, None] = "f3a9c1e24b78"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NUM7 = sa.Numeric(28, 7)
NUM10 = sa.Numeric(28, 10)

PATH_STATUS = ("planned", "field_decision", "active", "suspended", "completed", "abandoned", "cancelled")
PATH_ORIGIN = ("original", "added_by_revision", "unplanned_field_decision", "unresolved_legacy")
SECTION_ORIGIN = ("original", "added_by_revision", "field_decision", "unresolved_legacy")
SECTION_STATE = ("planned", "started", "completed", "abandoned", "cancelled")
EVIDENCE = ("pending", "verified", "rejected")
WORK_KIND = ("new_hole", "reaming", "enlargement", "trip", "repeat_pass", "other")
EVENT_TYPE = ("decision", "created", "start", "verify", "suspend", "resume", "complete", "abandon", "cancel", "correct")
FUNDING_KIND = ("original", "supplementary", "replacement")

NEW_CAPABILITIES = (
    ("rig-well:paths", "Manage drilling paths (PH/MH) and field-initiated sidetracks"),
    ("rig-well:verify", "Record and verify drilled engineering intervals"),
)


def _in(column: str, values: Sequence[str]) -> str:
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


def upgrade() -> None:
    bind = op.get_bind()

    # ---------------------------------------------------------------- tables
    op.create_table(
        "well_drilling_paths",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("well_id", sa.String(36), sa.ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("path_type", sa.String(5), nullable=False),
        sa.Column("path_number", sa.Integer(), nullable=False),
        sa.Column("path_code", sa.String(20), nullable=False),
        sa.Column("programme_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("origin", sa.String(30), nullable=False),
        sa.Column("parent_path_id", sa.String(36), sa.ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("decision_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.String(1000), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="planned"),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("planned_td_m", NUM7, nullable=True),
        sa.Column("planned_td_input", NUM7, nullable=True),
        sa.Column("planned_td_unit", sa.String(5), nullable=False, server_default="m"),
        sa.Column("actual_td_m", NUM7, nullable=True),
        sa.Column("plan_adjustment_id", sa.String(36), nullable=True),
        sa.Column("remarks", sa.String(1000), nullable=False, server_default=""),
        sa.Column("created_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "well_id", "path_type", "path_number", name="uq_well_drilling_paths_type_number"),
        sa.UniqueConstraint("organization_id", "well_id", "path_code", name="uq_well_drilling_paths_code"),
        sa.CheckConstraint(_in("path_type", ("PH", "MH", "ST")), name="ck_well_drilling_paths_type"),
        sa.CheckConstraint(_in("status", PATH_STATUS), name="ck_well_drilling_paths_status"),
        sa.CheckConstraint(_in("origin", PATH_ORIGIN), name="ck_well_drilling_paths_origin"),
        sa.CheckConstraint(
            "(path_type = 'ST') = (origin = 'unplanned_field_decision')",
            name="ck_well_drilling_paths_st_origin",
        ),
        sa.CheckConstraint(
            "parent_path_id IS NULL OR parent_path_id <> id",
            name="ck_well_drilling_paths_no_self_parent",
        ),
    )
    op.create_index("ix_well_drilling_paths_organization_id", "well_drilling_paths", ["organization_id"])
    op.create_index("ix_well_drilling_paths_well_id", "well_drilling_paths", ["well_id"])
    op.create_index("ix_well_drilling_paths_parent_path_id", "well_drilling_paths", ["parent_path_id"])
    op.create_index("ix_well_drilling_paths_org_well", "well_drilling_paths", ["organization_id", "well_id"])

    op.create_table(
        "well_section_instances",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("well_id", sa.String(36), sa.ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("path_id", sa.String(36), sa.ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("wb_number", sa.Integer(), nullable=False),
        sa.Column("wb_code", sa.String(20), nullable=False),
        sa.Column("hole_section_id", sa.String(36), sa.ForeignKey("hole_sections.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("origin", sa.String(30), nullable=False),
        sa.Column("execution_state", sa.String(20), nullable=False, server_default="planned"),
        sa.Column("verified_start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_finish_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_md_from_m", NUM7, nullable=True),
        sa.Column("actual_md_to_m", NUM7, nullable=True),
        sa.Column("evidence_state", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("original_planned_from_m", NUM7, nullable=True),
        sa.Column("original_planned_to_m", NUM7, nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("remarks", sa.String(1000), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "well_id", "wb_number", name="uq_well_section_instances_wb_number"),
        sa.UniqueConstraint("organization_id", "well_id", "wb_code", name="uq_well_section_instances_wb_code"),
        sa.CheckConstraint(_in("origin", SECTION_ORIGIN), name="ck_well_section_instances_origin"),
        sa.CheckConstraint(_in("execution_state", SECTION_STATE), name="ck_well_section_instances_state"),
        sa.CheckConstraint(_in("evidence_state", EVIDENCE), name="ck_well_section_instances_evidence"),
        sa.CheckConstraint(
            "actual_md_from_m IS NULL OR actual_md_to_m IS NULL OR actual_md_from_m <= actual_md_to_m",
            name="ck_well_section_instances_md_order",
        ),
    )
    op.create_index("ix_well_section_instances_organization_id", "well_section_instances", ["organization_id"])
    op.create_index("ix_well_section_instances_well_id", "well_section_instances", ["well_id"])
    op.create_index("ix_well_section_instances_path_id", "well_section_instances", ["path_id"])
    op.create_index("ix_well_section_instances_hole_section_id", "well_section_instances", ["hole_section_id"])
    op.create_index("ix_well_section_instances_org_well", "well_section_instances", ["organization_id", "well_id"])

    op.create_table(
        "well_path_origins",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path_id", sa.String(36), sa.ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("parent_path_id", sa.String(36), sa.ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("parent_section_instance_id", sa.String(36), sa.ForeignKey("well_section_instances.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("kickoff_md_m", NUM7, nullable=True),
        sa.Column("kickoff_tvd_m", NUM7, nullable=True),
        sa.Column("depth_reference", sa.String(20), nullable=False, server_default="MD"),
        sa.Column("incident_depth_m", NUM7, nullable=True),
        sa.Column("incident_description", sa.String(1000), nullable=False, server_default=""),
        sa.Column("survey_tie_in_ref", sa.String(200), nullable=False, server_default=""),
        sa.Column("evidence", sa.String(1000), nullable=False, server_default=""),
        sa.Column("reason", sa.String(1000), nullable=False, server_default=""),
        sa.Column("approval", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("approved_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("path_id", name="uq_well_path_origins_path"),
        sa.CheckConstraint("kickoff_md_m IS NULL OR kickoff_md_m >= 0", name="ck_well_path_origins_kickoff"),
    )
    op.create_index("ix_well_path_origins_organization_id", "well_path_origins", ["organization_id"])
    op.create_index("ix_well_path_origins_path_id", "well_path_origins", ["path_id"])
    op.create_index("ix_well_path_origins_parent_path_id", "well_path_origins", ["parent_path_id"])
    op.create_index("ix_well_path_origins_parent_section_instance_id", "well_path_origins", ["parent_section_instance_id"])

    op.create_table(
        "well_occurrence_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("well_id", sa.String(36), sa.ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("path_id", sa.String(36), sa.ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("section_instance_id", sa.String(36), sa.ForeignKey("well_section_instances.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("event_type", sa.String(20), nullable=False),
        sa.Column("previous_state", sa.String(20), nullable=False, server_default=""),
        sa.Column("new_state", sa.String(20), nullable=False, server_default=""),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=False, server_default=""),
        sa.Column("actor", sa.String(255), nullable=False, server_default=""),
        sa.Column("verifier", sa.String(255), nullable=False, server_default=""),
        sa.Column("authority", sa.String(255), nullable=False, server_default=""),
        sa.Column("evidence_ref", sa.String(500), nullable=False, server_default=""),
        sa.Column("superseded_event_id", sa.String(36), sa.ForeignKey("well_occurrence_events.id", ondelete="RESTRICT"), nullable=True),
        sa.CheckConstraint(
            "(path_id IS NOT NULL AND section_instance_id IS NULL)"
            " OR (path_id IS NULL AND section_instance_id IS NOT NULL)",
            name="ck_well_occurrence_events_target",
        ),
        sa.CheckConstraint(_in("event_type", EVENT_TYPE), name="ck_well_occurrence_events_type"),
    )
    op.create_index("ix_well_occurrence_events_organization_id", "well_occurrence_events", ["organization_id"])
    op.create_index("ix_well_occurrence_events_well_id", "well_occurrence_events", ["well_id"])
    op.create_index("ix_well_occurrence_events_path_id", "well_occurrence_events", ["path_id"])
    op.create_index("ix_well_occurrence_events_section_instance_id", "well_occurrence_events", ["section_instance_id"])
    op.create_index("ix_well_occurrence_events_effective_at", "well_occurrence_events", ["effective_at"])
    op.create_index("ix_well_occurrence_events_superseded_event_id", "well_occurrence_events", ["superseded_event_id"])
    op.create_index(
        "uq_well_occurrence_events_path_start",
        "well_occurrence_events",
        ["path_id"],
        unique=True,
        sqlite_where=sa.text("path_id IS NOT NULL AND event_type = 'start' AND superseded_event_id IS NULL"),
        postgresql_where=sa.text("path_id IS NOT NULL AND event_type = 'start' AND superseded_event_id IS NULL"),
    )
    op.create_index(
        "uq_well_occurrence_events_section_start",
        "well_occurrence_events",
        ["section_instance_id"],
        unique=True,
        sqlite_where=sa.text("section_instance_id IS NOT NULL AND event_type = 'start' AND superseded_event_id IS NULL"),
        postgresql_where=sa.text("section_instance_id IS NOT NULL AND event_type = 'start' AND superseded_event_id IS NULL"),
    )

    op.create_table(
        "well_rig_assignments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("well_id", sa.String(36), sa.ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("rig_id", sa.String(36), sa.ForeignKey("rigs.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("path_id", sa.String(36), sa.ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source", sa.String(30), nullable=False, server_default="manual"),
        sa.Column("verification", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("reason", sa.String(1000), nullable=False, server_default=""),
        sa.Column("actor", sa.String(255), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(_in("scope", ("drilling", "completion")), name="ck_well_rig_assignments_scope"),
    )
    op.create_index("ix_well_rig_assignments_organization_id", "well_rig_assignments", ["organization_id"])
    op.create_index("ix_well_rig_assignments_well_id", "well_rig_assignments", ["well_id"])
    op.create_index("ix_well_rig_assignments_rig_id", "well_rig_assignments", ["rig_id"])
    op.create_index("ix_well_rig_assignments_path_id", "well_rig_assignments", ["path_id"])
    op.create_index("ix_well_rig_assignments_org_well", "well_rig_assignments", ["organization_id", "well_id"])
    op.create_index(
        "uq_well_rig_assignments_primary",
        "well_rig_assignments",
        ["organization_id", "well_id", "scope"],
        unique=True,
        sqlite_where=sa.text("effective_to IS NULL"),
        postgresql_where=sa.text("effective_to IS NULL"),
    )

    op.create_table(
        "well_path_policy_history",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path_id", sa.String(36), sa.ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("policy_id", sa.String(36), sa.ForeignKey("casing_completion_policies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("inherited", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approval", sa.String(20), nullable=False, server_default="approved"),
        sa.Column("reason", sa.String(1000), nullable=False, server_default=""),
        sa.Column("policy_code_snapshot", sa.String(50), nullable=False, server_default=""),
        sa.Column("policy_name_snapshot", sa.String(200), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_well_path_policy_history_path_id", "well_path_policy_history", ["path_id"])
    op.create_index("ix_well_path_policy_history_policy_id", "well_path_policy_history", ["policy_id"])
    op.create_index(
        "uq_well_path_policy_history_effective",
        "well_path_policy_history",
        ["path_id"],
        unique=True,
        sqlite_where=sa.text("effective_to IS NULL"),
        postgresql_where=sa.text("effective_to IS NULL"),
    )

    op.create_table(
        "well_drilled_intervals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("well_id", sa.String(36), sa.ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("path_id", sa.String(36), sa.ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("section_instance_id", sa.String(36), sa.ForeignKey("well_section_instances.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("from_md_m", NUM7, nullable=False),
        sa.Column("to_md_m", NUM7, nullable=False),
        sa.Column("from_md_input", NUM7, nullable=True),
        sa.Column("to_md_input", NUM7, nullable=True),
        sa.Column("input_unit", sa.String(5), nullable=False, server_default="m"),
        sa.Column("datum", sa.String(50), nullable=False, server_default="DR"),
        sa.Column("work_kind", sa.String(20), nullable=False, server_default="new_hole"),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("wat_report_date", sa.Date(), nullable=True),
        sa.Column("verification_state", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("evidence", sa.String(1000), nullable=False, server_default=""),
        sa.Column("source", sa.String(50), nullable=False, server_default="manual"),
        sa.Column("supersedes_id", sa.String(36), sa.ForeignKey("well_drilled_intervals.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("created_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(_in("work_kind", WORK_KIND), name="ck_well_drilled_intervals_work_kind"),
        sa.CheckConstraint(_in("verification_state", EVIDENCE), name="ck_well_drilled_intervals_verification"),
        sa.CheckConstraint(
            "from_md_m >= 0 AND to_md_m >= from_md_m",
            name="ck_well_drilled_intervals_md_order",
        ),
    )
    op.create_index("ix_well_drilled_intervals_organization_id", "well_drilled_intervals", ["organization_id"])
    op.create_index("ix_well_drilled_intervals_well_id", "well_drilled_intervals", ["well_id"])
    op.create_index("ix_well_drilled_intervals_path_id", "well_drilled_intervals", ["path_id"])
    op.create_index("ix_well_drilled_intervals_section_instance_id", "well_drilled_intervals", ["section_instance_id"])
    op.create_index("ix_well_drilled_intervals_wat_report_date", "well_drilled_intervals", ["wat_report_date"])
    op.create_index("ix_well_drilled_intervals_supersedes_id", "well_drilled_intervals", ["supersedes_id"])
    op.create_index("ix_well_drilled_intervals_org_well", "well_drilled_intervals", ["organization_id", "well_id"])

    op.create_table(
        "afe_path_assignments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("afe_id", sa.String(36), sa.ForeignKey("afes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("path_id", sa.String(36), sa.ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("section_instance_id", sa.String(36), sa.ForeignKey("well_section_instances.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("coverage_from", sa.Date(), nullable=True),
        sa.Column("coverage_to", sa.Date(), nullable=True),
        sa.Column("funding_kind", sa.String(20), nullable=False, server_default="original"),
        sa.Column("predecessor_assignment_id", sa.String(36), sa.ForeignKey("afe_path_assignments.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("approval", sa.String(20), nullable=False, server_default="approved"),
        sa.Column("approved_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(_in("funding_kind", FUNDING_KIND), name="ck_afe_path_assignments_funding_kind"),
    )
    op.create_index("ix_afe_path_assignments_organization_id", "afe_path_assignments", ["organization_id"])
    op.create_index("ix_afe_path_assignments_afe_id", "afe_path_assignments", ["afe_id"])
    op.create_index("ix_afe_path_assignments_path_id", "afe_path_assignments", ["path_id"])
    op.create_index("ix_afe_path_assignments_section_instance_id", "afe_path_assignments", ["section_instance_id"])
    op.create_index("ix_afe_path_assignments_org_afe", "afe_path_assignments", ["organization_id", "afe_id"])
    op.create_index(
        "uq_afe_path_assignments_pair",
        "afe_path_assignments",
        ["afe_id", "path_id", "section_instance_id"],
        unique=True,
        sqlite_where=sa.text("is_active"),
        postgresql_where=sa.text("is_active"),
    )

    op.create_table(
        "daily_cost_supplemental_rate_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("well_id", sa.String(36), sa.ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False),
        sa.Column(
            "rate_baseline_id", sa.String(36),
            sa.ForeignKey("daily_cost_well_rate_baselines.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("item_kind", sa.String(30), nullable=False),
        sa.Column("item_id", sa.String(36), nullable=False),
        sa.Column("item_code", sa.String(50), nullable=False),
        sa.Column("item_name", sa.String(200), nullable=False),
        sa.Column("unit_rate", NUM10, nullable=False),
        sa.Column("currency", sa.String(10), nullable=False, server_default=""),
        sa.Column("uom", sa.String(50), nullable=False, server_default=""),
        sa.Column("revision_number", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("effective_date", sa.Date(), nullable=True),
        sa.Column("source", sa.String(30), nullable=False, server_default="master_revision"),
        sa.Column("reason", sa.String(500), nullable=False, server_default=""),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("captured_by", sa.String(255), nullable=False, server_default=""),
        sa.UniqueConstraint(
            "rate_baseline_id", "item_kind", "item_id", "revision_number",
            name="uq_daily_cost_supplemental_rate_item_revision",
        ),
        sa.CheckConstraint("unit_rate >= 0", name="ck_daily_cost_supplemental_rate_value"),
    )
    op.create_index("ix_daily_cost_supplemental_rate_organization_id", "daily_cost_supplemental_rate_snapshots", ["organization_id"])
    op.create_index("ix_daily_cost_supplemental_rate_well_id", "daily_cost_supplemental_rate_snapshots", ["well_id"])
    op.create_index("ix_daily_cost_supplemental_rate_rate_baseline_id", "daily_cost_supplemental_rate_snapshots", ["rate_baseline_id"])
    op.create_index(
        "ix_daily_cost_supplemental_rate_lookup",
        "daily_cost_supplemental_rate_snapshots",
        ["organization_id", "well_id", "item_kind", "item_id"],
    )
    op.create_index(
        "ix_daily_cost_supplemental_rate_effective",
        "daily_cost_supplemental_rate_snapshots",
        ["effective_date"],
    )

    op.create_table(
        "daily_cost_path_worksheets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entry_id", sa.String(36), sa.ForeignKey("daily_cost_entries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path_id", sa.String(36), sa.ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("bucket_key", sa.String(36), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("entry_id", "bucket_key", name="uq_daily_cost_path_worksheets_bucket"),
    )
    op.create_index("ix_daily_cost_path_worksheets_organization_id", "daily_cost_path_worksheets", ["organization_id"])
    op.create_index("ix_daily_cost_path_worksheets_entry_id", "daily_cost_path_worksheets", ["entry_id"])
    op.create_index("ix_daily_cost_path_worksheets_path_id", "daily_cost_path_worksheets", ["path_id"])

    op.create_table(
        "wellbore_rollout_settings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("enhanced_writes", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("enhanced_reporting", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("updated_by", sa.String(255), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", name="uq_wellbore_rollout_settings_org"),
    )

    # --------------------------------------------------- additive columns
    op.add_column("well_sections", sa.Column("path_id", sa.String(36), nullable=True))
    op.add_column("well_sections", sa.Column("instance_id", sa.String(36), nullable=True))
    op.add_column(
        "well_sections",
        sa.Column("drilling_kind", sa.String(20), nullable=False, server_default="new_hole"),
    )
    op.create_index("ix_well_sections_path_id", "well_sections", ["path_id"])
    op.create_index("ix_well_sections_instance_id", "well_sections", ["instance_id"])

    # SQLite cannot ALTER constraints in place: batch mode copies the table so
    # the two typed provenance FKs travel with every legacy line row unchanged.
    for table in (
        "daily_cost_service_lines",
        "daily_cost_consumable_lines",
        "daily_cost_tangible_lines",
        "daily_cost_other_expense_lines",
    ):
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(sa.Column("worksheet_id", sa.String(36), nullable=True))
            batch_op.add_column(sa.Column("supplemental_rate_snapshot_id", sa.String(36), nullable=True))
            batch_op.create_foreign_key(
                f"fk_{table}_worksheet_id", "daily_cost_path_worksheets",
                ["worksheet_id"], ["id"], ondelete="RESTRICT",
            )
            batch_op.create_foreign_key(
                f"fk_{table}_supplemental_rate_snapshot_id", "daily_cost_supplemental_rate_snapshots",
                ["supplemental_rate_snapshot_id"], ["id"], ondelete="RESTRICT",
            )
        op.create_index(f"ix_{table}_worksheet_id", table, ["worksheet_id"])
        op.create_index(f"ix_{table}_supplemental_rate_snapshot_id", table, ["supplemental_rate_snapshot_id"])

    # Section 5.6: the sheet's attributed path (NULL when a sheet spans paths
    # or belongs to completion scope). SET NULL keeps a path row from ever
    # blocking a purge the well already owns.
    with op.batch_alter_table("daily_cost_entries") as batch_op:
        batch_op.add_column(sa.Column("path_id", sa.String(36), nullable=True))
        batch_op.create_foreign_key(
            "fk_daily_cost_entries_path_id", "well_drilling_paths",
            ["path_id"], ["id"], ondelete="SET NULL",
        )
    op.create_index("ix_daily_cost_entries_path_id", "daily_cost_entries", ["path_id"])

    # ------------------------------------------------------- capabilities
    from datetime import datetime, timezone
    from uuid import uuid4

    now = datetime.now(timezone.utc)
    permissions = sa.table(
        "permissions",
        sa.column("id", sa.String(36)),
        sa.column("organization_id", sa.String(36)),
        sa.column("key", sa.String(100)),
        sa.column("description", sa.String(500)),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    roles = sa.table("roles", sa.column("id", sa.String(36)), sa.column("organization_id", sa.String(36)), sa.column("is_owner", sa.Boolean()))
    role_permissions = sa.table(
        "role_permissions",
        sa.column("role_id", sa.String(36)),
        sa.column("permission_id", sa.String(36)),
    )
    organizations = sa.table("organizations", sa.column("id", sa.String(36)))
    for org_id in bind.execute(sa.select(organizations.c.id)).scalars():
        for key, description in NEW_CAPABILITIES:
            permission_id = bind.execute(
                sa.select(permissions.c.id).where(
                    permissions.c.organization_id == org_id, permissions.c.key == key
                )
            ).scalar()
            if permission_id is None:
                permission_id = str(uuid4())
                bind.execute(
                    permissions.insert().values(
                        id=permission_id, organization_id=org_id, key=key,
                        description=description, created_at=now,
                    )
                )
            owner_role_id = bind.execute(
                sa.select(roles.c.id).where(roles.c.organization_id == org_id, roles.c.is_owner.is_(True))
            ).scalar()
            if owner_role_id is None:
                continue
            exists = bind.execute(
                sa.select(role_permissions.c.role_id).where(
                    role_permissions.c.role_id == owner_role_id,
                    role_permissions.c.permission_id == permission_id,
                )
            ).scalar()
            if exists is None:
                bind.execute(
                    role_permissions.insert().values(role_id=owner_role_id, permission_id=permission_id)
                )

    # ------------------------------------------------------- backfill
    # Ordinary unambiguous drilling records only (section 9.4 / F10):
    #
    # * one default MH-01 is created only when the configured sections offer
    #   unambiguous conventional evidence — no PH/pilot hint, no sidetrack
    #   hint, no conflicting labels and no path suffix on the well code;
    # * every occurrence is mapped FROM its original section row (the source
    #   of truth), never by "first path of the well" or by master hole size
    #   with LIMIT 1 — a master size can recur across PH/MH/ST;
    # * the source row's own ``instance_id`` is the stable source-to-target
    #   link, so a retry of this migration maps the same row to the same
    #   occurrence and can never create a duplicate;
    # * PH-only, historical ST, suffix-labelled and conflicting wells are
    #   left unmapped for the reviewed forward-mapping ledger
    #   (b41f7c9d2e63 records them explicitly as exceptions).
    import re as _re

    def _section_hints(code: str, name: str) -> tuple[bool, bool, bool]:
        text = f"{code or ''} {name or ''}".upper()
        tokens = set(_re.split(r"[^A-Z0-9]+", text))
        ph = "PH" in tokens or "PILOT" in text
        st = "ST" in tokens or "SIDETRACK" in text or "SIDE TRACK" in text
        mh = "MH" in tokens or "MAIN" in text
        return ph, st, mh

    wells = bind.execute(
        sa.text(
            "SELECT w.id, w.organization_id, w.well_code FROM wells w "
            # Typed Boolean predicates: ``= 0`` raises "operator does not
            # exist: boolean = integer" on PostgreSQL (F01). ``IS NOT TRUE``
            # reads identically on PostgreSQL and SQLite, including NULL.
            "WHERE w.drilling_is_deleted IS NOT TRUE AND w.drilling_purged IS NOT TRUE "
            "AND EXISTS (SELECT 1 FROM well_sections s WHERE s.well_id = w.id AND s.scope = 'drilling')"
        )
    ).fetchall()
    for well_id, organization_id, well_code in wells:
        section_rows = bind.execute(
            sa.text(
                "SELECT s.id, s.hole_section_id, s.path_id, s.instance_id,"
                " COALESCE(h.section_code, ''), COALESCE(h.section_name, '')"
                " FROM well_sections s"
                " LEFT JOIN hole_sections h ON h.id = s.hole_section_id"
                " WHERE s.well_id = :wid AND s.scope = 'drilling' ORDER BY s.sort_order, s.id"
            ),
            {"wid": well_id},
        ).fetchall()
        unmapped = [row for row in section_rows if row[3] is None]
        if not unmapped:
            continue  # already mapped: a retry is a no-op for this well

        any_ph = any_st = any_mh = False
        for _sid, _hs, _p, _i, code, name in section_rows:
            ph, st, mh = _section_hints(code, name)
            any_ph = any_ph or ph
            any_st = any_st or st
            any_mh = any_mh or mh
        suffix = _re.split(r"[^A-Z0-9]+", (well_code or "").upper())
        suffix_labelled = len(suffix) > 1 and suffix[-1] in {"PH", "MH", "ST"}
        conventional = not any_ph and not any_st and not suffix_labelled

        existing_paths = bind.execute(
            sa.text(
                "SELECT id FROM well_drilling_paths WHERE well_id = :wid"
                " ORDER BY programme_order, path_number, id"
            ),
            {"wid": well_id},
        ).scalars().all()
        path_id: str | None = None
        if len(existing_paths) == 1:
            # Exactly one path already owns this well's history: no guesswork.
            path_id = existing_paths[0]
        elif len(existing_paths) > 1:
            # Several paths already exist; a section row without its own path
            # reference cannot be attributed safely — left for review.
            path_id = None
        elif conventional:
            path_id = str(uuid4())
            stamp = datetime.now(timezone.utc)
            bind.execute(
                sa.text(
                    "INSERT INTO well_drilling_paths (id, organization_id, well_id, path_type, path_number,"
                    " path_code, programme_order, origin, parent_path_id, decision_at, decision_reason, status,"
                    " revision, planned_td_m, planned_td_input, planned_td_unit, actual_td_m, plan_adjustment_id,"
                    " remarks, created_by, created_at, updated_at)"
                    " VALUES (:id, :org, :well, 'MH', 1, 'MH-01', 1, 'original', NULL, NULL, '', 'planned',"
                    " 1, NULL, NULL, 'm', NULL, NULL, 'Default Main Hole assigned by wellbore register migration',"
                    " 'migration', :now, :now)"
                ),
                {"id": path_id, "org": organization_id, "well": well_id, "now": stamp},
            )
        # else: no path and no unambiguous evidence (PH-only, ST-like,
        # suffix-labelled or conflicting) — every row stays unmapped and the
        # forward repair records the well as an exception.

        max_wb = bind.execute(
            sa.text("SELECT COALESCE(MAX(wb_number), 0) FROM well_section_instances WHERE well_id = :wid"),
            {"wid": well_id},
        ).scalar() or 0
        stamp = datetime.now(timezone.utc)
        for section_id, hole_section_id, section_path_id, _linked, _code, _name in unmapped:
            # The row's own path reference always wins; otherwise the one
            # unambiguous path resolved above. No path → unresolved (review).
            target_path = section_path_id or path_id
            if target_path is None:
                continue
            max_wb += 1
            instance_id = str(uuid4())
            bind.execute(
                sa.text(
                    "INSERT INTO well_section_instances (id, organization_id, well_id, path_id, wb_number,"
                    " wb_code, hole_section_id, origin, execution_state, verified_start_at, verified_finish_at,"
                    " actual_md_from_m, actual_md_to_m, evidence_state, revision, remarks, created_at, updated_at)"
                    " VALUES (:id, :org, :well, :path, :num, :code, :hs, 'original', 'planned', NULL, NULL,"
                    " NULL, NULL, 'pending', 1, 'Mapped from configured section by wellbore register migration',"
                    " :now, :now)"
                ),
                {
                    "id": instance_id, "org": organization_id, "well": well_id, "path": target_path,
                    "num": max_wb, "code": f"WB-{max_wb:03d}", "hs": hole_section_id, "now": stamp,
                },
            )
            # Stable source-to-target: only THIS source row is linked, and only
            # while it is still unmapped, so a repeated run can never re-point
            # a mapped row or mint a second occurrence for it.
            bind.execute(
                sa.text(
                    "UPDATE well_sections SET path_id = :path, instance_id = :inst"
                    " WHERE id = :sid AND instance_id IS NULL"
                ),
                {"path": target_path, "inst": instance_id, "sid": section_id},
            )


def downgrade() -> None:
    bind = op.get_bind()

    # Additive columns first, so the legacy tables read exactly as before.
    op.drop_index("ix_daily_cost_entries_path_id", table_name="daily_cost_entries")
    with op.batch_alter_table("daily_cost_entries") as batch_op:
        batch_op.drop_constraint("fk_daily_cost_entries_path_id", type_="foreignkey")
        batch_op.drop_column("path_id")
    for table in (
        "daily_cost_service_lines",
        "daily_cost_consumable_lines",
        "daily_cost_tangible_lines",
        "daily_cost_other_expense_lines",
    ):
        op.drop_index(f"ix_{table}_supplemental_rate_snapshot_id", table_name=table)
        op.drop_index(f"ix_{table}_worksheet_id", table_name=table)
        with op.batch_alter_table(table) as batch_op:
            batch_op.drop_constraint(f"fk_{table}_supplemental_rate_snapshot_id", type_="foreignkey")
            batch_op.drop_constraint(f"fk_{table}_worksheet_id", type_="foreignkey")
            batch_op.drop_column("supplemental_rate_snapshot_id")
            batch_op.drop_column("worksheet_id")

    op.drop_index("ix_well_sections_instance_id", table_name="well_sections")
    op.drop_index("ix_well_sections_path_id", table_name="well_sections")
    with op.batch_alter_table("well_sections") as batch_op:
        batch_op.drop_column("drilling_kind")
        batch_op.drop_column("instance_id")
        batch_op.drop_column("path_id")

    op.drop_table("wellbore_rollout_settings")
    op.drop_table("daily_cost_path_worksheets")
    op.drop_table("daily_cost_supplemental_rate_snapshots")
    op.drop_table("afe_path_assignments")
    op.drop_table("well_drilled_intervals")
    op.drop_table("well_path_policy_history")
    op.drop_table("well_rig_assignments")
    op.drop_table("well_occurrence_events")
    op.drop_table("well_path_origins")
    op.drop_table("well_section_instances")
    op.drop_table("well_drilling_paths")

    # Remove the two capabilities granted by this revision.
    keys = [key for key, _ in NEW_CAPABILITIES]
    placeholders = ", ".join(f":k{i}" for i in range(len(keys)))
    params = {f"k{i}": key for i, key in enumerate(keys)}
    perm_ids = bind.execute(
        sa.text(f"SELECT id FROM permissions WHERE key IN ({placeholders})"), params
    ).scalars().all()
    if perm_ids:
        id_placeholders = ", ".join(f":p{i}" for i in range(len(perm_ids)))
        id_params = {f"p{i}": value for i, value in enumerate(perm_ids)}
        bind.execute(
            sa.text(f"DELETE FROM role_permissions WHERE permission_id IN ({id_placeholders})"),
            id_params,
        )
        bind.execute(
            sa.text(f"DELETE FROM permissions WHERE id IN ({id_placeholders})"),
            id_params,
        )
