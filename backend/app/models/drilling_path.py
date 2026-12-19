"""Physical well, drilling path, wellbore and engineering meterage storage.

One physical well carries one or more **drilling paths** (PH / MH / ST).  A path
is a durable identity: its type, number and code never change after use.  Only
an explicit parent establishes physical lineage, and a sidetrack always carries
the immutable ``unplanned_field_decision`` origin — it can never be planned in
advance (Revision 2, sections 2–4).

A **wellbore (section instance)** is one identifiable occurrence of a hole
section on a path, even when the same master size recurs.  A plan row reserves
an identity; confirmed physical drilling qualifies it for the drilled count.

An **origin** row records where a branch kicked off (parent path, parent
section, kick-off MD, evidence and approval) without circular foreign keys.

**Drilled intervals** are the shared engineering meterage ledger: each verified
advance has its own identity, path, section, MD range, work kind and evidence.
New drilled length is the union of verified ``new_hole`` intervals per path —
never a sum of total depths.

Storage follows the repository contract: typed relational columns only, no JSON
business columns, exact numerics and additive nullable references.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.master_data import HoleSection

# Path types. No new drilling categories beyond PH/MH/ST (section 1 exclusions).
PATH_TYPES: tuple[str, ...] = ("PH", "MH", "ST")

# Path lifecycle. ``planned`` is only ever set on PH/MH; an ST starts life at
# ``field_decision`` (a recorded, unplanned event pending execution).
PATH_STATUSES: tuple[str, ...] = (
    "planned",
    "field_decision",
    "active",
    "suspended",
    "completed",
    "abandoned",
    "cancelled",
)

# Why the path exists — immutable after creation (section 4.5).
PATH_ORIGINS: tuple[str, ...] = (
    "original",
    "added_by_revision",
    "unplanned_field_decision",
    "unresolved_legacy",
)

SECTION_ORIGINS: tuple[str, ...] = (
    "original",
    "added_by_revision",
    "field_decision",
    "unresolved_legacy",
)

SECTION_STATES: tuple[str, ...] = (
    "planned",
    "started",
    "completed",
    "abandoned",
    "cancelled",
)

EVIDENCE_STATES: tuple[str, ...] = ("pending", "verified", "rejected")

# What physically happened in a drilled interval (independent of any time
# classification — section 4.7).
WORK_KINDS: tuple[str, ...] = (
    "new_hole",
    "reaming",
    "enlargement",
    "trip",
    "repeat_pass",
    "other",
)

EVENT_TYPES: tuple[str, ...] = (
    "decision",
    "created",
    "start",
    "verify",
    "suspend",
    "resume",
    "complete",
    "abandon",
    "cancel",
    "correct",
)

# Funding / coverage kinds on an AFE-path assignment (section 5.1).
FUNDING_KINDS: tuple[str, ...] = ("original", "supplementary", "replacement")

INTERVAL_VERIFICATION: tuple[str, ...] = ("pending", "verified", "rejected")

# Numeric precision for engineering metres on the new tables: input scale plus
# four fractional places (section 4.6.2).
MD_PRECISION = 7


def uid() -> str:
    return str(uuid4())


def now() -> datetime:
    return datetime.now(timezone.utc)


class WellDrillingPath(Base):
    """One drilling path (Pilot Hole, Main Hole or Sidetrack) of a well."""

    __tablename__ = "well_drilling_paths"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "well_id", "path_type", "path_number",
            name="uq_well_drilling_paths_type_number",
        ),
        UniqueConstraint(
            "organization_id", "well_id", "path_code",
            name="uq_well_drilling_paths_code",
        ),
        CheckConstraint("path_type IN ('PH', 'MH', 'ST')", name="ck_well_drilling_paths_type"),
        CheckConstraint(
            "status IN ('planned', 'field_decision', 'active', 'suspended', 'completed', 'abandoned', 'cancelled')",
            name="ck_well_drilling_paths_status",
        ),
        CheckConstraint(
            "origin IN ('original', 'added_by_revision', 'unplanned_field_decision', 'unresolved_legacy')",
            name="ck_well_drilling_paths_origin",
        ),
        # A sidetrack always originates from an unplanned field decision; a
        # PH/MH never carries that origin. Enforced for every writer.
        CheckConstraint(
            "(path_type = 'ST') = (origin = 'unplanned_field_decision')",
            name="ck_well_drilling_paths_st_origin",
        ),
        # No self-parenting; cycles are rejected in the service layer.
        CheckConstraint(
            "parent_path_id IS NULL OR parent_path_id <> id",
            name="ck_well_drilling_paths_no_self_parent",
        ),
        Index("ix_well_drilling_paths_org_well", "organization_id", "well_id"),
        Index("ix_well_drilling_paths_parent", "parent_path_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    well_id: Mapped[str] = mapped_column(
        ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    path_type: Mapped[str] = mapped_column(String(5), nullable=False)
    # Sequence within the type: PH-01, MH-01, ST-01 … (supports > 99).
    path_number: Mapped[int] = mapped_column(Integer, nullable=False)
    path_code: Mapped[str] = mapped_column(String(20), nullable=False)
    # Programme order independent of physical origin (section 4.5).
    programme_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    # Immutable reason this path exists.
    origin: Mapped[str] = mapped_column(String(30), nullable=False)
    parent_path_id: Mapped[str | None] = mapped_column(
        ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    # Field-decision facts (ST only): when the decision was made in the field.
    decision_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_reason: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="planned", server_default="planned", nullable=False)
    # Optimistic concurrency: bumped on every state or identity change.
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    planned_td_m: Mapped[Decimal | None] = mapped_column(Numeric(28, MD_PRECISION), nullable=True)
    planned_td_input: Mapped[Decimal | None] = mapped_column(Numeric(28, MD_PRECISION), nullable=True)
    planned_td_unit: Mapped[str] = mapped_column(String(5), default="m", server_default="m", nullable=False)
    actual_td_m: Mapped[Decimal | None] = mapped_column(Numeric(28, MD_PRECISION), nullable=True)
    # Link to the plan adjustment that authorized a late MH / revised plan.
    plan_adjustment_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    remarks: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    created_by: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now, nullable=False
    )

    parent: Mapped["WellDrillingPath | None"] = relationship(
        remote_side="WellDrillingPath.id", lazy="joined"
    )


class WellSectionInstance(Base):
    """One wellbore: a durable occurrence of a hole section on a path."""

    __tablename__ = "well_section_instances"
    __table_args__ = (
        UniqueConstraint("organization_id", "well_id", "wb_number", name="uq_well_section_instances_wb_number"),
        UniqueConstraint("organization_id", "well_id", "wb_code", name="uq_well_section_instances_wb_code"),
        CheckConstraint(
            "origin IN ('original', 'added_by_revision', 'field_decision', 'unresolved_legacy')",
            name="ck_well_section_instances_origin",
        ),
        CheckConstraint(
            "execution_state IN ('planned', 'started', 'completed', 'abandoned', 'cancelled')",
            name="ck_well_section_instances_state",
        ),
        CheckConstraint(
            "evidence_state IN ('pending', 'verified', 'rejected')",
            name="ck_well_section_instances_evidence",
        ),
        CheckConstraint(
            "actual_md_from_m IS NULL OR actual_md_to_m IS NULL OR actual_md_from_m <= actual_md_to_m",
            name="ck_well_section_instances_md_order",
        ),
        Index("ix_well_section_instances_org_well", "organization_id", "well_id"),
        Index("ix_well_section_instances_path", "path_id"),
        Index("ix_well_section_instances_master", "hole_section_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    well_id: Mapped[str] = mapped_column(
        ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    path_id: Mapped[str] = mapped_column(
        ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # Well-wide wellbore number and readable code (WB-001 …, > 999 supported).
    wb_number: Mapped[int] = mapped_column(Integer, nullable=False)
    wb_code: Mapped[str] = mapped_column(String(20), nullable=False)
    hole_section_id: Mapped[str] = mapped_column(
        ForeignKey("hole_sections.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    origin: Mapped[str] = mapped_column(String(30), nullable=False)
    execution_state: Mapped[str] = mapped_column(
        String(20), default="planned", server_default="planned", nullable=False
    )
    verified_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_finish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_md_from_m: Mapped[Decimal | None] = mapped_column(Numeric(28, MD_PRECISION), nullable=True)
    actual_md_to_m: Mapped[Decimal | None] = mapped_column(Numeric(28, MD_PRECISION), nullable=True)
    evidence_state: Mapped[str] = mapped_column(
        String(10), default="pending", server_default="pending", nullable=False
    )
    # Frozen first-authorized new-drilling range (metres), captured when the
    # occurrence first enters the original configuration. A late MH or ST
    # instance keeps these NULL — zero original contribution, forever.
    original_planned_from_m: Mapped[Decimal | None] = mapped_column(Numeric(28, MD_PRECISION), nullable=True)
    original_planned_to_m: Mapped[Decimal | None] = mapped_column(Numeric(28, MD_PRECISION), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    remarks: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now, nullable=False
    )

    path: Mapped[WellDrillingPath] = relationship(lazy="joined")
    hole_section: Mapped[HoleSection] = relationship(lazy="joined")


class WellPathOrigin(Base):
    """Where a branch physically kicked off — one row per branching child."""

    __tablename__ = "well_path_origins"
    __table_args__ = (
        UniqueConstraint("path_id", name="uq_well_path_origins_path"),
        CheckConstraint(
            "kickoff_md_m IS NULL OR kickoff_md_m >= 0",
            name="ck_well_path_origins_kickoff",
        ),
        Index("ix_well_path_origins_org", "organization_id"),
        Index("ix_well_path_origins_parent_section", "parent_section_instance_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    path_id: Mapped[str] = mapped_column(
        ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    parent_path_id: Mapped[str] = mapped_column(
        ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # The parent section that physically contains the kick-off point — may
    # differ from the incident section (section 4.3.1).
    parent_section_instance_id: Mapped[str | None] = mapped_column(
        ForeignKey("well_section_instances.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    kickoff_md_m: Mapped[Decimal | None] = mapped_column(Numeric(28, MD_PRECISION), nullable=True)
    kickoff_tvd_m: Mapped[Decimal | None] = mapped_column(Numeric(28, MD_PRECISION), nullable=True)
    depth_reference: Mapped[str] = mapped_column(String(20), default="MD", server_default="MD", nullable=False)
    # Incident recorded separately from the kick-off point.
    incident_depth_m: Mapped[Decimal | None] = mapped_column(Numeric(28, MD_PRECISION), nullable=True)
    incident_description: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    # No Operations foreign key on this shared record (section 3): a free-text
    # survey tie-in reference travels through shared metadata instead.
    survey_tie_in_ref: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    evidence: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    approval: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending", nullable=False
    )
    approved_by: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)

    path: Mapped[WellDrillingPath] = relationship(foreign_keys=[path_id], lazy="joined")
    parent_path: Mapped[WellDrillingPath] = relationship(foreign_keys=[parent_path_id], lazy="joined")


class WellOccurrenceEvent(Base):
    """Append-only typed event on a path or a section instance (occurrence)."""

    __tablename__ = "well_occurrence_events"
    __table_args__ = (
        # Exactly one target: a path event or a section event.
        CheckConstraint(
            "(path_id IS NOT NULL AND section_instance_id IS NULL)"
            " OR (path_id IS NULL AND section_instance_id IS NOT NULL)",
            name="ck_well_occurrence_events_target",
        ),
        CheckConstraint(
            "event_type IN ('decision', 'created', 'start', 'verify', 'suspend', 'resume',"
            " 'complete', 'abandon', 'cancel', 'correct')",
            name="ck_well_occurrence_events_type",
        ),
        Index("ix_well_occurrence_events_path", "path_id"),
        Index("ix_well_occurrence_events_section", "section_instance_id"),
        Index("ix_well_occurrence_events_time", "effective_at"),
        # One effective start per occurrence (section 3, integrity details).
        Index(
            "uq_well_occurrence_events_path_start",
            "path_id",
            unique=True,
            sqlite_where=text("path_id IS NOT NULL AND event_type = 'start' AND superseded_event_id IS NULL"),
            postgresql_where=text("path_id IS NOT NULL AND event_type = 'start' AND superseded_event_id IS NULL"),
        ),
        Index(
            "uq_well_occurrence_events_section_start",
            "section_instance_id",
            unique=True,
            sqlite_where=text("section_instance_id IS NOT NULL AND event_type = 'start' AND superseded_event_id IS NULL"),
            postgresql_where=text("section_instance_id IS NOT NULL AND event_type = 'start' AND superseded_event_id IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    well_id: Mapped[str] = mapped_column(
        ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    path_id: Mapped[str | None] = mapped_column(
        ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    section_instance_id: Mapped[str | None] = mapped_column(
        ForeignKey("well_section_instances.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)
    previous_state: Mapped[str] = mapped_column(String(20), default="", server_default="", nullable=False)
    new_state: Mapped[str] = mapped_column(String(20), default="", server_default="", nullable=False)
    # Business time (WAT decision/effective instant) and recording time.
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    actor: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    verifier: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    authority: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    evidence_ref: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    # Corrections append a new event and supersede the earlier one; prior
    # evidence is never deleted (section 4.3.2).
    superseded_event_id: Mapped[str | None] = mapped_column(
        ForeignKey("well_occurrence_events.id", ondelete="RESTRICT"), nullable=True, index=True
    )


class WellRigAssignment(Base):
    """Dated rig assignment for a well (optionally scoped to one path)."""

    __tablename__ = "well_rig_assignments"
    __table_args__ = (
        CheckConstraint(
            "scope IN ('drilling', 'completion')", name="ck_well_rig_assignments_scope"
        ),
        Index("ix_well_rig_assignments_org_well", "organization_id", "well_id"),
        Index("ix_well_rig_assignments_rig", "rig_id"),
        # One applicable (open-ended) primary assignment per well/scope.
        Index(
            "uq_well_rig_assignments_primary",
            "organization_id",
            "well_id",
            "scope",
            unique=True,
            sqlite_where=text("effective_to IS NULL"),
            postgresql_where=text("effective_to IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    well_id: Mapped[str] = mapped_column(
        ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    rig_id: Mapped[str] = mapped_column(
        ForeignKey("rigs.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    scope: Mapped[str] = mapped_column(String(20), nullable=False)
    path_id: Mapped[str | None] = mapped_column(
        ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source: Mapped[str] = mapped_column(String(30), default="manual", server_default="manual", nullable=False)
    verification: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending", nullable=False
    )
    reason: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    actor: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    # Optimistic concurrency: bumped whenever the window is closed or edited.
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)


class WellPathPolicyHistory(Base):
    """Effective casing/completion policy per path with history."""

    __tablename__ = "well_path_policy_history"
    __table_args__ = (
        Index("ix_well_path_policy_history_path", "path_id"),
        Index("ix_well_path_policy_history_policy", "policy_id"),
        # One effective (open-ended) policy per path at any instant.
        Index(
            "uq_well_path_policy_history_effective",
            "path_id",
            unique=True,
            sqlite_where=text("effective_to IS NULL"),
            postgresql_where=text("effective_to IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    path_id: Mapped[str] = mapped_column(
        ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    policy_id: Mapped[str] = mapped_column(
        ForeignKey("casing_completion_policies.id", ondelete="RESTRICT"), nullable=False
    )
    inherited: Mapped[bool] = mapped_column(default=True, server_default="true", nullable=False)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approval: Mapped[str] = mapped_column(
        String(20), default="approved", server_default="approved", nullable=False
    )
    reason: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    policy_code_snapshot: Mapped[str] = mapped_column(String(50), default="", server_default="", nullable=False)
    policy_name_snapshot: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)
    # Optimistic concurrency: bumped when the effective window closes.
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)


class WellDrilledInterval(Base):
    """Shared engineering meterage ledger: one verified physical advance.

    The union of verified ``new_hole`` intervals per path — clipped at the
    branch origin and deduplicated against repeats — is the path's actual new
    drilled length (section 4.7).  A trip back to a shallower MD never
    subtracts prior progress; a second pass gains zero.
    """

    __tablename__ = "well_drilled_intervals"
    __table_args__ = (
        CheckConstraint(
            "work_kind IN ('new_hole', 'reaming', 'enlargement', 'trip', 'repeat_pass', 'other')",
            name="ck_well_drilled_intervals_work_kind",
        ),
        CheckConstraint(
            "verification_state IN ('pending', 'verified', 'rejected', 'withdrawn')",
            name="ck_well_drilled_intervals_verification",
        ),
        CheckConstraint(
            "from_md_m >= 0 AND to_md_m >= from_md_m",
            name="ck_well_drilled_intervals_md_order",
        ),
        Index("ix_well_drilled_intervals_org_well", "organization_id", "well_id"),
        Index("ix_well_drilled_intervals_path", "path_id"),
        Index("ix_well_drilled_intervals_section", "section_instance_id"),
        Index("ix_well_drilled_intervals_report_date", "wat_report_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    well_id: Mapped[str] = mapped_column(
        ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    path_id: Mapped[str] = mapped_column(
        ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    section_instance_id: Mapped[str | None] = mapped_column(
        ForeignKey("well_section_instances.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    # Canonical interval (metres), computed server-side from raw input.
    from_md_m: Mapped[Decimal] = mapped_column(Numeric(28, MD_PRECISION), nullable=False)
    to_md_m: Mapped[Decimal] = mapped_column(Numeric(28, MD_PRECISION), nullable=False)
    # Raw input exactly as entered, with the unit each endpoint was entered in.
    # ``from_md_m``/``to_md_m`` are the one-way canonical conversion of these
    # values; the raw pair is never recomputed from the canonical pair (F06).
    from_md_input: Mapped[Decimal | None] = mapped_column(Numeric(28, MD_PRECISION), nullable=True)
    to_md_input: Mapped[Decimal | None] = mapped_column(Numeric(28, MD_PRECISION), nullable=True)
    input_unit: Mapped[str] = mapped_column(String(5), default="m", server_default="m", nullable=False)
    # Per-endpoint units for mixed-unit entries. NULL means "same as
    # ``input_unit``" so every historical row keeps its original meaning.
    from_input_unit: Mapped[str | None] = mapped_column(String(5), nullable=True)
    to_input_unit: Mapped[str | None] = mapped_column(String(5), nullable=True)
    datum: Mapped[str] = mapped_column(String(50), default="DR", server_default="DR", nullable=False)
    work_kind: Mapped[str] = mapped_column(String(20), default="new_hole", server_default="new_hole", nullable=False)
    # Effective interval and WAT reporting date for period attribution.
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    wat_report_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    verification_state: Mapped[str] = mapped_column(
        String(10), default="pending", server_default="pending", nullable=False
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    evidence: Mapped[str] = mapped_column(String(1000), default="", server_default="", nullable=False)
    source: Mapped[str] = mapped_column(String(50), default="manual", server_default="manual", nullable=False)
    # A documented correction supersedes the earlier evidence and triggers an
    # audited recomputation; the original row is never rewritten.
    supersedes_id: Mapped[str | None] = mapped_column(
        ForeignKey("well_drilled_intervals.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    # Set only when an approved replacement becomes effective (F07). Until
    # then the predecessor stays effective and keeps counting; after that the
    # predecessor remains readable as-of any instant before ``superseded_at``.
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # A proposal closed by its author rather than a decision (F07).
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now, nullable=False
    )


class AfePathAssignment(Base):
    """Coverage of a path (optionally one section) by an AFE."""

    __tablename__ = "afe_path_assignments"
    __table_args__ = (
        CheckConstraint(
            "funding_kind IN ('original', 'supplementary', 'replacement')",
            name="ck_afe_path_assignments_funding_kind",
        ),
        Index("ix_afe_path_assignments_org_afe", "organization_id", "afe_id"),
        Index("ix_afe_path_assignments_path", "path_id"),
        # One active assignment per (afe, path, section) pair; overlapping
        # coverage windows are rejected transactionally in the service.
        Index(
            "uq_afe_path_assignments_pair",
            "afe_id",
            "path_id",
            "section_instance_id",
            unique=True,
            sqlite_where=text("is_active"),
            postgresql_where=text("is_active"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    afe_id: Mapped[str] = mapped_column(
        ForeignKey("afes.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    path_id: Mapped[str] = mapped_column(
        ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    section_instance_id: Mapped[str | None] = mapped_column(
        ForeignKey("well_section_instances.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    coverage_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    coverage_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    funding_kind: Mapped[str] = mapped_column(
        String(20), default="original", server_default="original", nullable=False
    )
    predecessor_assignment_id: Mapped[str | None] = mapped_column(
        ForeignKey("afe_path_assignments.id", ondelete="RESTRICT"), nullable=True
    )
    approval: Mapped[str] = mapped_column(
        String(20), default="approved", server_default="approved", nullable=False
    )
    approved_by: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)


class DailyCostSupplementalRateSnapshot(Base):
    """Immutable supplemental price for an item absent from the original lock.

    Created at the first committed use of a catalogue item that was added after
    the well's rate-baseline lock (section 5.5).  The original lock rows are
    never rewritten; the supplemental row is scoped to the workspace, well,
    kind, item and source revision, and is reused for later applicable entries
    under the well's rate-lock policy.  Dated versions are kept per source
    revision so a backdated entry never inherits a future price.
    """

    __tablename__ = "daily_cost_supplemental_rate_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "rate_baseline_id", "item_kind", "item_id", "revision_number",
            name="uq_daily_cost_supplemental_rate_item_revision",
        ),
        CheckConstraint(
            "unit_rate >= 0", name="ck_daily_cost_supplemental_rate_value"
        ),
        Index(
            "ix_daily_cost_supplemental_rate_lookup",
            "organization_id", "well_id", "item_kind", "item_id",
        ),
        Index("ix_daily_cost_supplemental_rate_effective", "effective_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    well_id: Mapped[str] = mapped_column(
        ForeignKey("wells.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    rate_baseline_id: Mapped[str] = mapped_column(
        ForeignKey("daily_cost_well_rate_baselines.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    item_kind: Mapped[str] = mapped_column(String(30), nullable=False)
    # Typed UUID whose target is determined by item_kind — no polymorphic FK
    # (the row must survive a master item's soft delete).
    item_id: Mapped[str] = mapped_column(String(36), nullable=False)
    item_code: Mapped[str] = mapped_column(String(50), nullable=False)
    item_name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_rate: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="", server_default="", nullable=False)
    uom: Mapped[str] = mapped_column(String(50), default="", server_default="", nullable=False)
    revision_number: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Where the price came from: master_revision, master_current, authorized.
    source: Mapped[str] = mapped_column(String(30), default="master_revision", server_default="master_revision", nullable=False)
    reason: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    captured_by: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)


class DailyCostPathWorksheet(Base):
    """One worksheet per path (or the explicit Common bucket) under a header."""

    __tablename__ = "daily_cost_path_worksheets"
    __table_args__ = (
        # ``bucket_key`` makes the "at most one common worksheet" rule enforceable
        # where NULLs do not compare equal in a unique index (section 3).
        UniqueConstraint("entry_id", "bucket_key", name="uq_daily_cost_path_worksheets_bucket"),
        Index("ix_daily_cost_path_worksheets_org", "organization_id"),
        Index("ix_daily_cost_path_worksheets_path", "path_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    entry_id: Mapped[str] = mapped_column(
        ForeignKey("daily_cost_entries.id", ondelete="CASCADE"), nullable=False, index=True
    )
    path_id: Mapped[str | None] = mapped_column(
        ForeignKey("well_drilling_paths.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    bucket_key: Mapped[str] = mapped_column(String(36), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="draft", server_default="draft", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now, nullable=False
    )


class WellboreRolloutSetting(Base):
    """Organization-scoped compatibility switch (section 9.1).

    Defaults keep legacy behaviour: enhanced writes (path administration,
    field-only sidetracks, interval certification) stay disabled until the
    workspace opts in after review.  Read-only preview of the new registers is
    separately controllable.
    """

    __tablename__ = "wellbore_rollout_settings"
    __table_args__ = (
        UniqueConstraint("organization_id", name="uq_wellbore_rollout_settings_org"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    enhanced_writes: Mapped[bool] = mapped_column(default=False, server_default="false", nullable=False)
    enhanced_reporting: Mapped[bool] = mapped_column(default=False, server_default="false", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(255), default="", server_default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now, nullable=False
    )


class WellboreMappingBatch(Base):
    """One audited run of the legacy-read mapping preview or application (F10).

    A mapping batch records what was examined, what was created and which wells
    were left as exceptions, so a repeated mapping is provably duplicate-free
    and an operator can review the source of every path and occurrence.
    """

    __tablename__ = "wellbore_mapping_batches"
    __table_args__ = (
        UniqueConstraint("batch_key", name="uq_wellbore_mapping_batches_key"),
        CheckConstraint("mode IN ('preview', 'applied')", name="ck_wellbore_mapping_mode"),
        CheckConstraint(
            "status IN ('running', 'completed', 'failed')", name="ck_wellbore_mapping_status"
        ),
        Index("ix_wellbore_mapping_batches_org", "organization_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True
    )
    batch_key: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    mapping_version: Mapped[str] = mapped_column(String(50), nullable=False)
    mode: Mapped[str] = mapped_column(String(10), default="applied", server_default="applied", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="running", server_default="running", nullable=False)
    wells_examined: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    paths_created: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    instances_created: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    exceptions: Mapped[str] = mapped_column(Text, default="", server_default="", nullable=False)
    details: Mapped[str] = mapped_column(Text, default="", server_default="", nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(255), default="migration", server_default="migration", nullable=False)
