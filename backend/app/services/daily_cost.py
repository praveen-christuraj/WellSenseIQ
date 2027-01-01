"""Daily Cost Management domain services.

The first sheet for an AFE snapshots the saved AFE estimate, its FX factors,
the well plan, service charge cards and all active catalogue rates. Daily lines
are then priced from those immutable inputs (or a user-entered, justified
rate override), never from a live master-data price. All amounts are stored in
both their native currency and the AFE's standard currency for reconciliation.

Services, consumables and tangibles are reconciled against the AFE budget lines.
Other expenses (Lost In Hole, hole problems, claims) have no allowance to be
reconciled against: they are kept in their own group and deducted from the locked
AFE total, and each one carries a mandatory remark.
"""

from __future__ import annotations

from app.core.precision import DECIMAL_PLACES
from app.models.daily_cost import DailyCostServiceCostItem

import hashlib
import logging
import re
import threading
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time as dt_time, timedelta, timezone
from decimal import Decimal, DecimalException, ROUND_HALF_UP
from functools import cached_property
from typing import Any, Iterable, Sequence
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi import HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import Date, Numeric, Select, String, and_, case, exists, func, literal, not_, or_, select, union_all
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.time import WAT, as_utc, wat_today
from app.core.units import depth_to_meters, normalize_depth_unit
from app.models.drilling_path import (
    AfePathAssignment, DailyCostPathWorksheet,
    DailyCostSupplementalRateSnapshot,
    WellDrillingPath,
    WellSectionInstance,
)
from app.models import (
    Activity, Afe, AfeServiceLine, AuditLog, CementAdditive, Currency, DailyCostBaseline,
    DailyCostBaselineBudgetLine, DailyCostBaselineExchangeRate, DailyCostBaselinePhase,
    DailyCostBaselineSection, DailyCostBaselineServiceRate, DailyCostCatalogueRateSnapshot,
    DailyCostConsumableLine, DailyCostEntry, DailyCostOtherExpenseLine, DailyCostServiceLine,
    DailyCostServiceRateItem, DailyCostTangibleLine,
    DailyCostWellRateBaseline, DrillBit, FuelType, HoleSection, LihCostEntry, MudChemical, MudCostEntry, Phase, Rig,
    Service, Tangible, Vendor, Well, WellPhase, WellSection, WellSubActivity,
)
from app.models.daily_cost import (
    OTHER_EXPENSE_TYPE_LABELS, DailyCostCommonAllocation, DailyCostUnplannedSection, DailyCostUnplannedSectionPhase,
)
from app.models.entities import User
from app.models.rig_well import WELL_CLOSED_STATUSES, now as _model_now, uid
from app.schemas.afe import AfeEstimateOut, AfeFundingAward
from app.schemas.daily_cost import (
    DailyCostUnplannedPhaseOut,
    DailyCostUnplannedSectionIn,
    DailyCostUnplannedSectionOut,
    DailyCostUnplannedSectionUpdate,
    ALL_COST_GROUPS, DAILY_COST_MAX_LINES, OTHER_EXPENSE_MIN_REMARKS, TRACKED_COST_GROUPS,
    DailyCostAfeOption, DailyCostAfePosition, DailyCostBaselineBudgetOut, DailyCostBaselineOut,
    DailyCostBudgetComparison, DailyCostCatalogueOption, DailyCostComparison,
    DailyCostComparisonGroup, DailyCostConsumableLineIn, DailyCostConsumableLineOut,
    DailyCostDailyRow, DailyCostDateUpdate, DailyCostDayOut, DailyCostEntryCreate, DailyCostEntryOut, DailyCostExportAudit,
    DailyCostFactorGroup, DailyCostFactorRow, DailyCostGroupSummary, DailyCostIDs,
    DailyCostLihDay, DailyCostLihDeduction, DailyCostLihSummary,
    DailyCostImportRequest, DailyCostImportResponse, DailyCostOtherExpenseLineIn,
    DailyCostOtherExpenseLineOut, DailyCostOtherExpenseTypeOption, DailyCostOverview, DailyCostPreviewOut,
    DailyCostRateOut, DailyCostReference, DailyCostReopenIn, DailyCostRigOption, DailyCostSaveIn, DailyCostPathOption,
    DailyCostServiceRateItemOut,
    DailyCostSectionDepthOut, DailyCostSectionOption, DailyCostServiceLineIn, DailyCostServiceLineOut, DailyCostStatusIn,
    DailyCostSubActivityOption, DailyCostTangibleLineIn, DailyCostTangibleLineOut,
    DailyCostTrendPoint, DailyCostVendorOption, DailyCostWarnings, DailyCostWellHeader,
    DailyCostRigLatest, DailyCostRigLatestOut,
    DailyCostWellOption, DailyCostWellProgress, DailyCostWellProgressReport,
    DailyCostMudReconciliation, DailyCostMudSectionReconciliation,
    DailyCostReconciliationItem, DailyCostReconciliationSummary,
    DailyCostWellMudOverviewItem,
    DailyCostWellProgressUpdate, DailyCostWellSummary, DailyCostWellTotals,
    DailyCostForecast, DailyCostScopeForecast, DailyCostOutOfScope, DailyCostOutOfScopeLine, DailyCostCriteriaRow,
    DailyCostAttributionAmount, DailyCostCommonAllocationIn, DailyCostWorksheetIn, DailyCostWorksheetOut,
)
from app.services import afe as afe_service
from app.services import audit
from app.services import cost_reconciliation as cost_reconciliation_service
from app.services import entry_checks
from app.services import lih_cost as lih_cost_service
from app.services import mud_cost as mud_cost_service
from app.services import well_lifecycle
from app.models.catalogue import CatalogueOption
from app.core.precision import DECIMAL_QUANT
from app.domain.service_groups import service_group_rank

MONEY = DECIMAL_QUANT
RATE = DECIMAL_QUANT
FX = DECIMAL_QUANT
# Decimal ledger columns are Numeric(28, DECIMAL_PLACES). PostgreSQL rejects anything larger with a
# driver error, which would surface as an opaque 500, so the limit is checked here
# and reported to the user as ordinary validation.
MONEY_LIMIT = Decimal("9999999999999999.999")
MAX_IMPORT_ERRORS = 100
SERVICE_ONE_TIME = {"Mobilization", "Demobilization", "Fixed Charge"}
SERVICE_DAY_BASED = {"Operation", "Standby", "Personnel-Operation", "Personnel-Standby", "Others"}
QUANTITY_UNIT_FOR_BASIS = {"Day Rate": "days", "Per Service Rate": "service", "Per Section Rate": "section"}
BASIS_ALIASES = {
    "day rate": "Day Rate", "dayrate": "Day Rate", "day": "Day Rate",
    "per service rate": "Per Service Rate", "perservicerate": "Per Service Rate", "service": "Per Service Rate",
    "per section rate": "Per Section Rate", "persectionrate": "Per Section Rate", "section": "Per Section Rate",
}
CONSUMABLE_KIND_MODEL: dict[str, tuple[type[Any], str, str, str]] = {
    "mud_chemical": (MudChemical, "chemical_code", "chemical_name", "Mud Chemicals"),
    "cement_additive": (CementAdditive, "additive_code", "additive_name", "Cement Additives"),
    "fuel": (FuelType, "fuel_code", "fuel_name", "Fuel"),
    "drill_bit": (DrillBit, "bit_code", "bit_name", "Drill Bits"),
    "tangible": (Tangible, "tangible_code", "tangible_name", "Tangibles"),
}
LINE_MODELS: tuple[tuple[type[Any], str], ...] = (
    (DailyCostServiceLine, "Services"),
    (DailyCostConsumableLine, "Consumables"),
    (DailyCostTangibleLine, "Tangibles"),
    # No AFE budget lines exist for this group; it is deducted from the AFE total.
    (DailyCostOtherExpenseLine, "Other Expenses"),
)
# Entry relationship that owns each line model, used wherever a whole sheet is
# replaced or read back.
LINE_RELATIONSHIP: dict[type[Any], str] = {
    DailyCostServiceLine: "service_lines",
    DailyCostConsumableLine: "consumable_lines",
    DailyCostTangibleLine: "tangible_lines",
    DailyCostOtherExpenseLine: "other_expense_lines",
}
OTHER_EXPENSE_RATE_SOURCE = "other_expense"
OTHER_EXPENSE_UNITS = ("unit", "days", "hours")
# The synthetic budget key of the Tangibles lump-sum comparison row.
TANGIBLE_LUMP_SUM_BUDGET_KEY = "tangible:__tangible_lump_sum__"
TANGIBLE_LUMP_SUM_NOTE = (
    "AFE tangibles total vs recorded tangibles total. Tangibles are whole-well items charged to the "
    "well on the day they are recorded — the cost-incurring date, not the date of consumption. "
    "Per-item differences are informational: the actual items need not match the AFE estimate."
)
TANGIBLE_DETAIL_NOTE = (
    "Detail line — informational only; tangibles are compared by lump sum."
)
# Line-type labels accepted by the daily-sheet importer for an unbudgeted charge.
OTHER_EXPENSE_LINE_TYPES = ("other", "others", "other_expense", "other_expenses", "unbudgeted", "other_cost")
# Spoken aliases an importer is likely to type instead of the stored code.
OTHER_EXPENSE_TYPE_ALIASES = {
    "lost in hole": "LIH", "lost_in_hole": "LIH", "lih": "LIH",
    "hole problem": "HOLE_PROBLEM", "hole problems": "HOLE_PROBLEM", "hole_problem": "HOLE_PROBLEM",
    "fishing": "FISHING", "fishing & recovery": "FISHING", "fishing and recovery": "FISHING",
    "recovery": "FISHING", "fishing_recovery": "FISHING",
    "side track": "SIDE_TRACK", "sidetrack": "SIDE_TRACK", "side_track": "SIDE_TRACK",
    "equipment damage": "EQUIPMENT_DAMAGE", "damage": "EQUIPMENT_DAMAGE", "equipment": "EQUIPMENT_DAMAGE",
    "third party claim": "THIRD_PARTY_CLAIM", "third-party claim": "THIRD_PARTY_CLAIM", "claim": "THIRD_PARTY_CLAIM",
    "penalty": "PENALTY", "fine": "PENALTY", "penalty / fine": "PENALTY",
    "misc": "MISC", "miscellaneous": "MISC", "other": "MISC",
}

log = logging.getLogger("app.daily_cost")

# SQLite ignores SELECT FOR UPDATE. These process locks also serialize snapshot
# creation and whole-sheet replacements in single-process local deployments.
_WRITE_LOCK = threading.RLock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _money(value: Decimal | int | str) -> Decimal:
    amount = Decimal(value).quantize(MONEY, rounding=ROUND_HALF_UP)
    if abs(amount) > MONEY_LIMIT:
        raise HTTPException(
            status_code=422,
            detail="This amount is too large for the cost ledger. Reduce the quantity or rate, "
                   "or record the cost in a more suitable unit.",
        )
    return amount


def _rate(value: Decimal | int | str) -> Decimal:
    return Decimal(value).quantize(RATE, rounding=ROUND_HALF_UP)


def _fx(value: Decimal | int | str) -> Decimal:
    return Decimal(value).quantize(FX, rounding=ROUND_HALF_UP)


def _label(code: str, name: str) -> str:
    return " — ".join(part for part in (code, name) if part)


# The operating date inside a sheet code. The code is a stable identity — it is
# quoted on the sheet, the printed reports and the audit trail — but the date it
# shows must follow a draft date correction, so a code is re-derived (and the
# previous value recorded in the audit trail) when the sheet moves to another
# day. Kept in one place so the register, imports and reports agree.
SHEET_CODE_DATE = re.compile(r"-(\d{8})-")


def _sheet_code(well_code: str, cost_date: date, afe_code: str) -> str:
    """The sheet code a well/AFE/date combination gets at creation."""
    return f"DC-{well_code[:35]}-{cost_date:%Y%m%d}-{afe_code[:35]}"[:100]


def _sheet_code_for(entry: DailyCostEntry) -> str:
    """The code a moved sheet must carry for its new operating date."""
    return _sheet_code(entry.well_code_snapshot, entry.cost_date, entry.afe_code_snapshot)


def _sheet_code_in_use(db: Session, organization_id: str, code: str, *, exclude_id: str) -> bool:
    """Whether another sheet — active or in Deleted Entries — already owns a code.

    A code is unique per workspace even across soft-deleted sheets (that is the
    database constraint), so a moved sheet whose new code is taken falls back to
    a dated suffix rather than failing the save with a conflict the user cannot
    resolve from the sheet.
    """
    return db.scalar(select(DailyCostEntry.id).where(
        DailyCostEntry.organization_id == organization_id,
        DailyCostEntry.daily_cost_code == code,
        DailyCostEntry.id != exclude_id,
    )) is not None


def _reject_taken_day(
    db: Session,
    organization_id: str,
    well: Any,
    afe: Any,
    cost_date: date,
    *,
    exclude_id: str = "",
    well_code: str = "",
    afe_code: str = "",
) -> None:
    """Refuse a day that already carries a sheet, and say how to recover it.

    A soft-deleted sheet still owns its well/AFE/date row (the unique constraint
    is workspace-wide, not conditional on `is_deleted`), so a day that looks free
    in the register can still be refused by the database. Name the Deleted
    Entries sheet here instead of letting the save fail with a generic conflict.
    """
    taken = db.execute(
        select(DailyCostEntry.id, DailyCostEntry.daily_cost_code, DailyCostEntry.is_deleted)
        .where(
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.well_id == well.id,
            DailyCostEntry.afe_id == afe.id,
            DailyCostEntry.cost_date == cost_date,
            *( [DailyCostEntry.id != exclude_id] if exclude_id else [] ),
        )
    ).first()
    if taken is None:
        return
    label = well_code or getattr(well, "well_code", "") or "this well"
    afe_label = afe_code or getattr(afe, "afe_code", "") or "this AFE"
    if taken.is_deleted:
        raise HTTPException(
            status_code=409,
            detail=(
                f"{label} already has a deleted daily sheet for {afe_label} on {cost_date.isoformat()} "
                f"(sheet {taken.daily_cost_code}). Restore it from Deleted Entries to correct it, "
                "or permanently delete it to record that day again."
            ),
        )
    raise HTTPException(
        status_code=409,
        detail=(
            f"A daily cost sheet already exists for {label}, {afe_label} and {cost_date.isoformat()}. "
            "Open the existing sheet from the register instead of creating a duplicate."
        ),
    )


def _moved_sheet_code(db: Session, entry: DailyCostEntry, preferred: str) -> str:
    """`preferred`, or the same code with a numbered suffix when it is taken."""
    if not _sheet_code_in_use(db, entry.organization_id, preferred, exclude_id=entry.id):
        return preferred
    for attempt in range(2, 100):
        suffix = f"-{attempt}"
        candidate = f"{preferred[:100 - len(suffix)]}{suffix}"
        if not _sheet_code_in_use(db, entry.organization_id, candidate, exclude_id=entry.id):
            return candidate
    raise HTTPException(
        status_code=409,
        detail="This sheet's code is already used by too many other sheets. Contact the administrator.",
    )


def classify_activity(activity: Any) -> str:
    """Derive the Planned / UPA / NPT classification from a Master Data Activity.

    The daily cost entry has no separate classification field: the selected
    Activity already carries that meaning (organizations name/code their
    activities accordingly), so the line classification is derived from the
    activity's code and name and stored with each priced line.
    """
    text = f"{getattr(activity, 'activity_code', '')} {getattr(activity, 'activity_name', '')}".lower()
    if re.search(r"\bnpt\b", text) or re.search(r"non[ -]?productive", text):
        return "NPT"
    if re.search(r"\bupa\b", text) or "unplanned" in text:
        return "UPA"
    return "Planned"


def _normalise_basis(value: Any) -> str:
    """Accept charging bases as written in an imported sheet, case and spacing aside."""
    text = str(value or "").strip()
    return BASIS_ALIASES.get(text.casefold(), text)


def _actor_name(user: User) -> str:
    return user.full_name or user.email


def _database_http_error(error: SQLAlchemyError, *, operation: str) -> HTTPException:
    """Turn SQLAlchemy write failures into actionable API errors.

    Flushes are deliberately handled the same way as commits.  A flush is a
    write too, and baseline creation performs several flushes before the final
    commit.  Letting one escape as a raw driver exception was the source of
    opaque HTTP 500 responses for otherwise recoverable daily-sheet errors.
    """
    if isinstance(error, IntegrityError):
        return HTTPException(
            status_code=409,
            detail="This daily cost change conflicts with an existing entry or dependent workspace record. "
                   "Refresh the register and retry.",
        )
    if isinstance(error, DataError):
        return HTTPException(
            status_code=422,
            detail="A value on this daily sheet is outside the range the cost ledger accepts. "
                   "Reduce the quantity or rate and save again.",
        )
    reference = uuid4().hex[:12]
    # The traceback is the only place the real driver error survives; the reference
    # ties this log line to the message the user sees, so an administrator can find
    # the failing statement without asking the user to reproduce anything.
    log.exception("Daily cost %s failed with a database error [%s]", operation, reference)
    return HTTPException(
        status_code=503,
        detail="The daily cost ledger could not complete this change because the database rejected it. "
               f"Retry; if it continues, contact the administrator quoting reference {reference}.",
    )


def _flush(db: Session, *, operation: str) -> None:
    """Flush a Daily Cost write without leaking a driver exception as HTTP 500."""
    try:
        db.flush()
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_http_error(error, operation=operation) from error


def _commit(db: Session) -> None:
    try:
        db.commit()
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_http_error(error, operation="save") from error


def _audit(
    db: Session,
    *,
    user: User,
    action: str,
    entity_type: str,
    entity_id: str | None,
    label: str,
    summary: str,
    request: Request | None,
) -> None:
    audit.record(
        db, organization_id=user.organization_id, actor=user, action=action,
        entity_type=entity_type, entity_id=entity_id, entity_label=label,
        summary=summary, request=request,
    )


def _lock_row_id(db: Session, model: type[Any], *criteria: Any) -> str | None:
    """Row-lock one workspace row with a statement PostgreSQL will accept.

    ``SELECT ... FOR UPDATE`` is rejected by PostgreSQL when the statement joins
    the nullable side of an outer join ("FOR UPDATE cannot be applied to the
    nullable side of an outer join").  The Daily Cost models declare several
    ``lazy="joined"`` many-to-one references, so locking an entity-shaped SELECT
    -- or any SELECT that eager-loads one -- raises a driver error on PostgreSQL
    while SQLite silently ignores the locking clause, which is why the SQLite
    test suite stayed green.  Selecting only the primary key keeps the locking
    statement single-table by construction, no matter which loader strategies the
    models declare now or later.  The row is then read normally inside the same
    transaction, while the lock is held.

    Returns the locked row id, or ``None`` when no row matched.
    """
    return db.scalar(select(model.id).where(*criteria).with_for_update())  # type: ignore[attr-defined]


def _get_entry(
    db: Session,
    entry_id: str,
    organization_id: str,
    *,
    deleted: bool | None = False,
    lock: bool = False,
    lock_well: bool = False,
) -> DailyCostEntry:
    if lock_well:
        well_id = db.scalar(select(DailyCostEntry.well_id).where(
            DailyCostEntry.id == entry_id, DailyCostEntry.organization_id == organization_id,
        ))
        # Match the AFE funding/engineering write order: well first, then header.
        if well_id is None or _lock_row_id(db, Well, Well.id == well_id, Well.organization_id == organization_id) is None:
            raise HTTPException(status_code=404, detail="Daily cost entry not found in this workspace")
    if lock:
        # Lock first, load second: the lock must not join (see _lock_row_id) while
        # the sheet and its baseline still need their usual eager loading.
        criteria: list[Any] = [
            DailyCostEntry.id == entry_id, DailyCostEntry.organization_id == organization_id,
        ]
        if deleted is not None:
            criteria.append(DailyCostEntry.is_deleted.is_(deleted))
        if _lock_row_id(db, DailyCostEntry, *criteria) is None:
            raise HTTPException(status_code=404, detail="Daily cost entry not found in this workspace")
    statement = (
        select(DailyCostEntry)
        .options(
            joinedload(DailyCostEntry.rig), joinedload(DailyCostEntry.well), joinedload(DailyCostEntry.afe),
            selectinload(DailyCostEntry.baseline).selectinload(DailyCostBaseline.budget_lines),
            selectinload(DailyCostEntry.baseline).selectinload(DailyCostBaseline.service_rates),
            selectinload(DailyCostEntry.baseline).selectinload(DailyCostBaseline.well_sections).selectinload(DailyCostBaselineSection.phases),
            selectinload(DailyCostEntry.baseline).selectinload(DailyCostBaseline.exchange_rates),
            selectinload(DailyCostEntry.rate_baseline).selectinload(DailyCostWellRateBaseline.catalogue_rates),
            selectinload(DailyCostEntry.service_lines), selectinload(DailyCostEntry.consumable_lines),
            selectinload(DailyCostEntry.tangible_lines), selectinload(DailyCostEntry.other_expense_lines),
        )
        .where(DailyCostEntry.id == entry_id, DailyCostEntry.organization_id == organization_id)
    )
    if deleted is not None:
        statement = statement.where(DailyCostEntry.is_deleted.is_(deleted))
    entry = db.scalars(statement.execution_options(populate_existing=True)).unique().first()
    if entry is None:
        raise HTTPException(status_code=404, detail="Daily cost entry not found in this workspace")
    return entry


def _section_map(baseline: DailyCostBaseline) -> dict[str, DailyCostBaselineSection]:
    return {section.hole_section_id: section for section in baseline.well_sections}


def _scope_labels(baseline: DailyCostBaseline) -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    """Printed section and phase labels for one locked well plan."""

    sections = {
        section.hole_section_id: _label(section.section_code_snapshot, section.section_name_snapshot)
        for section in baseline.well_sections
    }
    phases = {
        (section.hole_section_id, phase.phase_id): _label(phase.phase_code_snapshot, phase.phase_name_snapshot)
        for section in baseline.well_sections for phase in section.phases
    }
    return sections, phases


def _section_option(section: DailyCostBaselineSection) -> DailyCostSectionOption:
    return DailyCostSectionOption(
        hole_section_id=section.hole_section_id, section_code=section.section_code_snapshot,
        section_name=section.section_name_snapshot, from_depth=section.from_depth,
        to_depth=section.to_depth, total_days=section.total_days,
        # Permanent occurrence identity (F04): lets the entry form price the
        # exact locked row when one master occurs twice.
        instance_id=section.section_instance_id,
        phases=[{
            "phase_id": phase.phase_id, "phase_code": phase.phase_code_snapshot,
            "phase_name": phase.phase_name_snapshot, "days": phase.days,
        } for phase in section.phases],
    )


def _active_master(db: Session, model: Any, record_id: str, organization_id: str, label: str, *, allow_deleted: bool = False) -> Any:
    row = db.scalar(select(model).where(model.id == record_id, model.organization_id == organization_id))
    if row is None:
        raise HTTPException(status_code=422, detail=f"Choose a {label} from this workspace")
    if row.is_deleted and not allow_deleted:
        raise HTTPException(status_code=422, detail=f"{label.capitalize()} is in Deleted Entries; choose an active record")
    return row


def _well_or_422(
    db: Session,
    organization_id: str,
    well_id: str,
    configuration_scope: str = "drilling",
) -> Well:
    scope = configuration_scope if configuration_scope in ("drilling", "completion") else "drilling"
    well = db.scalars(
        select(Well)
        .options(
            joinedload(Well.rig), selectinload(Well.sections).selectinload(WellSection.hole_section),
            selectinload(Well.sections).selectinload(WellSection.phases).joinedload(WellPhase.phase),
            selectinload(Well.completion_sections).selectinload(WellSection.hole_section),
            selectinload(Well.completion_sections).selectinload(WellSection.phases).joinedload(WellPhase.phase),
        )
        .where(Well.id == well_id, Well.organization_id == organization_id, Well.is_deleted.is_(False))
    ).unique().first()
    if well is None:
        raise HTTPException(status_code=422, detail="Select an active well from this workspace")
    if well.rig is None or well.rig.organization_id != organization_id or well.rig.is_deleted:
        raise HTTPException(status_code=409, detail="Restore the well's rig before tracking daily costs")
    # One rule, shared with AFEs and SOW adjustments: a scope takes new costs
    # only while it is active on a configured plan (Package B §3.1: Upcoming
    # scopes cannot create sheets and cost entry never auto-activates them).
    # A scope in final review or completed is a state conflict (409); a plan
    # that is not signed off yet is missing input (422).
    _enforce_well_operation(well, scope, "create_day", purpose="starting a daily cost sheet")
    blocker = well_lifecycle.planning_blocker(well, scope, "starting a daily cost sheet")
    if blocker:
        closed = well.scope_is_deleted(scope) or well.scope_value(scope, "status") in WELL_CLOSED_STATUSES
        raise HTTPException(status_code=409 if closed else 422, detail=blocker)
    return well


def persisted_entry_scope(db: Session, entry: DailyCostEntry) -> str | None:
    """The scope persisted on the entry's AFE (never a drilling fallback)."""
    if entry.afe is not None and entry.afe.configuration_scope in ("drilling", "completion"):
        return entry.afe.configuration_scope
    if entry.afe_id:
        scope = db.scalar(select(Afe.configuration_scope).where(Afe.id == entry.afe_id))
        if scope in ("drilling", "completion"):
            return scope
    return None


def _enforce_operation(db: Session, entry: DailyCostEntry, purpose: str, action: str) -> None:
    """Lifecycle operation policy for one entry's persisted scope (Package B §3.1)."""
    well = db.get(Well, entry.well_id)
    if well is None:
        return
    scope = persisted_entry_scope(db, entry)
    if scope is None:
        scope = entry.afe.configuration_scope if entry.afe is not None else "drilling"
    _enforce_well_operation(well, scope, action, purpose=purpose)


def _enforce_well_operation(well: Well, scope: str, action: str, *, purpose: str = "") -> dict:
    decision = well_lifecycle.operation_policy(well, scope, action)
    if not decision["allowed"]:
        raise HTTPException(
            status_code=409,
            detail=decision["reason"] + (f" ({purpose})" if purpose else ""),
        )
    return decision


def _require_scope_allowed(db: Session, entry: DailyCostEntry, purpose: str, action: str) -> None:
    _enforce_operation(db, entry, purpose, action)


def _require_scope_not_signed_off(db: Session, entry: DailyCostEntry, purpose: str) -> None:
    """Package B operation gate for an existing sheet.

    The persisted scope of the entry (its AFE) decides; a Completed scope is
    fully frozen and Final review denies only structural work. The purpose
    string names the action callers attempted, mapped to the nearest policy
    verb so the stable reason codes stay meaningful.
    """
    if "date" in purpose:
        action = "structural_change"
    elif "delet" in purpose or "restor" in purpose:
        action = "structural_change"
    elif "reopen" in purpose:
        action = "reopen_sheet"
    elif "import" in purpose:
        action = "edit_existing"
    elif "worksheet" in purpose:
        action = "edit_existing"
    else:
        action = "edit_existing"
    _enforce_operation(db, entry, purpose, action)


def _estimate_for_daily_cost(db: Session, organization_id: str, afe: Afe) -> AfeEstimateOut:
    """Load an AFE estimate with a user-facing error for malformed legacy data.

    Daily-sheet creation is a workflow boundary. A stale or partially migrated
    AFE must not make that boundary return an unhelpful driver/serialization
    500; it should tell the operator which prerequisite needs attention.
    """
    afe_code = afe.afe_code
    try:
        return afe_service.get_estimate(db, organization_id, afe.id)
    except HTTPException:
        raise
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_http_error(error, operation="reading the AFE estimate") from error
    except Exception as error:  # noqa: BLE001 - isolate malformed legacy AFE data from Daily Cost
        db.rollback()
        log.exception("Unable to load AFE %s while starting a daily cost sheet", afe_code)
        raise HTTPException(
            status_code=422,
            detail=f"The saved estimate for {afe_code} cannot be used for Daily Cost Management. "
                   "Open the AFE, correct or resave its estimate, then retry.",
        ) from error


def _afe_or_422(db: Session, organization_id: str, afe_id: str, well_id: str) -> Afe:
    afe = db.scalar(select(Afe).where(Afe.id == afe_id, Afe.organization_id == organization_id))
    if afe is None or afe.is_deleted:
        raise HTTPException(status_code=422, detail="Select an active AFE from this workspace")
    if afe.well_id != well_id:
        raise HTTPException(status_code=422, detail="The selected AFE does not belong to this well")
    if afe.estimate_saved_at is None:
        raise HTTPException(status_code=422, detail=f"Save the estimate for {afe.afe_code} before starting daily cost tracking")
    estimate = _estimate_for_daily_cost(db, organization_id, afe)
    if estimate.summary.total is None or not estimate.summary.currency.converted:
        raise HTTPException(status_code=422, detail=f"Complete the AFE currency setup for {afe.afe_code} before comparing daily costs")
    return afe


def _catalogue_rate_value(item: Any, kind: str) -> Decimal:
    if kind in ("drill_bit", "tangible") and item.final_cost is not None:
        return Decimal(item.final_cost)
    return Decimal(item.unit_rate)


def is_catalogue_line(kind: str | None) -> bool:
    """Daily-cost lines priced from catalogue items (section 5.5)."""
    return kind in ("mud_chemical", "cement_additive", "fuel", "drill_bit", "tangible")


def _catalogue_rate_as_of(
    db: Session,
    organization_id: str,
    kind: str,
    item: Any,
    cost_date: date,
) -> tuple[Decimal, str, int, date | None] | None:
    """Latest catalogue price effective on or before ``cost_date``.

    Returns ``(rate, currency, revision_number, effective_date)`` or None when
    the item has no price that qualifies as of that date. Revisioned masters
    (mud chemicals, cement additives, tangibles) resolve from their append-only
    revision history; fuel and drill bits carry an undated/current price which
    only qualifies when its ``effective_date`` is on or before the cost date.
    """
    if kind in ("mud_chemical", "cement_additive", "tangible"):
        # Append-only revision history (never edited in place); the newest
        # revision effective on or before the cost date is the as-of price.
        qualifying = [
            revision
            for revision in getattr(item, "revisions", [])
            if revision.effective_date <= cost_date
        ]
        if qualifying:
            revision = max(qualifying, key=lambda row: (row.effective_date, row.revision_number)) if kind == "mud_chemical" else max(qualifying, key=lambda row: row.revision_number)
            return (
                Decimal(revision.unit_rate),
                (revision.currency or "").upper(),
                int(revision.revision_number),
                revision.effective_date,
            )
    # No qualifying revision: the current undated price only counts when its
    # own effective date is on or before the cost date (never a future price).
    price = _catalogue_rate_value(item, kind)
    effective = getattr(item, "effective_date", None)
    if price and (effective is None or effective <= cost_date):
        return (
            price,
            (getattr(item, "currency", "") or "USD").upper(),
            int(getattr(item, "current_revision_number", 0) or 0),
            effective,
        )
    return None


def resolve_catalogue_rate(
    db: Session,
    organization_id: str,
    *,
    item: Any,
    kind: str,
    cost_date: date,
    baseline: DailyCostWellRateBaseline | None,
    well_id: str = "",
    capture_actor: str = "",
    capture_snapshot: bool = True,
) -> dict[str, Any]:
    """Section 5.5 resolution for one catalogue item on one sheet.

    Mud chemicals use the dated price for each new line. For other items:

    1. The first original supplemental snapshot whose effective-from instant has
       passed — the exact locked rate. Later master revisions never restate it.
    2. A supplemental snapshot that exists but is not yet effective → 422 dated
       message naming the exact expected date.
    3. The latest catalogue revision effective on or before the cost date,
       captured transactionally as a new supplemental snapshot (prospective).
    4. Otherwise the current undated price when its effective date qualifies,
       also captured as a snapshot.
    5. Otherwise 422 with a dated message naming the exact date the price needs.

    Returns ``{"rate", "currency", "revision_number", "effective_date",
    "snapshot_id"}``. Raises HTTPException 422 when nothing qualifies.
    """
    label = _label(
        getattr(item, "chemical_code", None)
        or getattr(item, "additive_code", None)
        or getattr(item, "fuel_code", None)
        or getattr(item, "bit_code", None)
        or getattr(item, "tangible_code", None)
        or "",
        getattr(item, "chemical_name", None)
        or getattr(item, "additive_name", None)
        or getattr(item, "fuel_name", None)
        or getattr(item, "bit_name", None)
        or getattr(item, "tangible_name", None)
        or "",
    )
    snapshots: list[DailyCostSupplementalRateSnapshot] = []
    # Mud prices are locked per consumption line, never for the life of the well.
    if kind == "mud_chemical" and baseline is not None and capture_snapshot:
        db.execute(select(DailyCostWellRateBaseline.id).where(
            DailyCostWellRateBaseline.id == baseline.id,
            DailyCostWellRateBaseline.organization_id == organization_id,
        ).with_for_update())
    # Legacy undated masters without revision history have no newer authoritative
    # version. Preserve the exact retained price, including its source precision.
    legacy_undated = kind == "mud_chemical" and not (
        getattr(item, "revisions", None) or getattr(item, "effective_date", None)
        or getattr(item, "current_revision_number", None)
    )
    if baseline is not None and (kind != "mud_chemical" or legacy_undated):
        snapshots = list(
            db.scalars(
                select(DailyCostSupplementalRateSnapshot)
                .where(
                    DailyCostSupplementalRateSnapshot.organization_id == organization_id,
                    DailyCostSupplementalRateSnapshot.rate_baseline_id == baseline.id,
                    DailyCostSupplementalRateSnapshot.item_kind == kind,
                    DailyCostSupplementalRateSnapshot.item_id == item.id,
                )
                .order_by(DailyCostSupplementalRateSnapshot.revision_number)
            ).all()
        )
    for snapshot in snapshots:
        # An undated captured price is always in force; a dated one qualifies
        # from its own effective date forward.
        if snapshot.effective_date is None or snapshot.effective_date <= cost_date:
            return {
                "rate": Decimal(snapshot.unit_rate),
                "currency": (snapshot.currency or "").upper(),
                "revision_number": int(snapshot.revision_number),
                "effective_date": snapshot.effective_date,
                "snapshot_id": snapshot.id,
            }
    if snapshots:
        expected = min(snapshot.effective_date for snapshot in snapshots)
        raise HTTPException(
            status_code=422,
            detail=(
                f"Item {label}: the locked rate for this sheet takes effect from "
                f"{expected.isoformat()}; price this line on or after that date "
                f"(cost date is {cost_date.isoformat()})."
            ),
        )
    priced = _catalogue_rate_as_of(db, organization_id, kind, item, cost_date)
    if priced is None:
        expected_date = getattr(item, "effective_date", None)
        expected_text = (
            f"effective from {expected_date.isoformat()}"
            if expected_date is not None
            else "with no effective price yet"
        )
        raise HTTPException(
            status_code=422,
            detail=(
                f"Item {label}: no catalogue price is effective on or before "
                f"{cost_date.isoformat()}; the master price is {expected_text}."
            ),
        )
    rate, currency, revision_number, effective_date = priced
    snapshot: DailyCostSupplementalRateSnapshot | None = None
    if baseline is not None and capture_snapshot:
        existing = db.scalar(
            select(DailyCostSupplementalRateSnapshot).where(
                DailyCostSupplementalRateSnapshot.organization_id == organization_id,
                DailyCostSupplementalRateSnapshot.rate_baseline_id == baseline.id,
                DailyCostSupplementalRateSnapshot.item_kind == kind,
                DailyCostSupplementalRateSnapshot.item_id == item.id,
                DailyCostSupplementalRateSnapshot.revision_number == revision_number,
            )
        )
        if existing is not None:
            # Already captured for this rate-lock era: replay it verbatim so
            # two sheets never disagree about the same revision.
            return {
                "rate": Decimal(existing.unit_rate),
                "currency": (existing.currency or "").upper(),
                "revision_number": int(existing.revision_number),
                "effective_date": existing.effective_date,
                "snapshot_id": existing.id,
            }
        # The snapshot carries the PRICE's own effective date (never wall-clock
        # capture time, or every backdated sheet would trip the "not yet
        # effective" refusal on the next read); an undated current price stays
        # effective for every sheet of this rate-lock era.
        snapshot = DailyCostSupplementalRateSnapshot(
            id=uid(),
            organization_id=organization_id,
            well_id=well_id,
            rate_baseline_id=baseline.id,
            item_kind=kind,
            item_id=item.id,
            item_code=str(
                getattr(item, "chemical_code", None)
                or getattr(item, "additive_code", None)
                or getattr(item, "fuel_code", None)
                or getattr(item, "bit_code", None)
                or getattr(item, "tangible_code", None)
                or ""
            ),
            item_name=str(
                getattr(item, "chemical_name", None)
                or getattr(item, "additive_name", None)
                or getattr(item, "fuel_name", None)
                or getattr(item, "bit_name", None)
                or getattr(item, "tangible_name", None)
                or ""
            ),
            uom=str(getattr(item, "uom", "") or ""),
            revision_number=revision_number,
            unit_rate=rate,
            currency=currency,
            effective_date=effective_date,
            source="master_revision",
            captured_by=capture_actor,
        )
        db.add(snapshot)
        db.flush()
    return {
        "rate": rate,
        "currency": currency,
        "revision_number": revision_number,
        "effective_date": effective_date,
        "snapshot_id": snapshot.id if snapshot is not None else None,
    }


def _capture_catalogue_rates(db: Session, organization_id: str, well: Well, baseline: DailyCostWellRateBaseline) -> list[DailyCostCatalogueRateSnapshot]:
    specs = (
        ("mud_chemical", MudChemical, "chemical_code", "chemical_name"),
        ("cement_additive", CementAdditive, "additive_code", "additive_name"),
        ("fuel", FuelType, "fuel_code", "fuel_name"),
        ("drill_bit", DrillBit, "bit_code", "bit_name"),
        ("tangible", Tangible, "tangible_code", "tangible_name"),
    )
    snapshots: list[DailyCostCatalogueRateSnapshot] = []
    for kind_order, (kind, model, code_attr, name_attr) in enumerate(specs):
        rows = db.scalars(
            select(model).where(model.organization_id == organization_id, model.is_deleted.is_(False))
            .order_by(getattr(model, code_attr), model.id)
        ).all()
        for index, row in enumerate(rows):
            snapshots.append(DailyCostCatalogueRateSnapshot(
                id=uid(), organization_id=organization_id, rate_baseline_id=baseline.id, well_id=well.id,
                item_kind=kind, item_id=row.id, item_code=getattr(row, code_attr), item_name=getattr(row, name_attr),
                unit_rate=_rate(_catalogue_rate_value(row, kind)), currency=(row.currency or "").strip().upper(),
                uom=getattr(row, "uom", "") or "unit", revision_number=int(getattr(row, "current_revision_number", 0) or 0),
                effective_date=getattr(row, "effective_date", None), sort_order=kind_order * 100000 + index,
            ))
    return snapshots


def _rate_baseline_by_id(
    db: Session, organization_id: str, rate_baseline_id: str,
) -> DailyCostWellRateBaseline:
    """The well's immutable catalogue-rate snapshot, with its captured rates."""
    baseline = db.scalars(
        select(DailyCostWellRateBaseline)
        .options(selectinload(DailyCostWellRateBaseline.catalogue_rates))
        .where(DailyCostWellRateBaseline.id == rate_baseline_id,
               DailyCostWellRateBaseline.organization_id == organization_id)
        .execution_options(populate_existing=True)
    ).unique().first()
    if baseline is None:
        raise HTTPException(status_code=404, detail="Daily cost rate baseline not found in this workspace")
    return baseline


def _baseline_for(db: Session, organization_id: str, baseline_id: str) -> DailyCostBaseline:
    """The AFE's locked baseline snapshot, with every child the day sheet prices from."""
    baseline = db.scalars(
        select(DailyCostBaseline)
        .options(
            selectinload(DailyCostBaseline.budget_lines), selectinload(DailyCostBaseline.service_rates),
            selectinload(DailyCostBaseline.well_sections).selectinload(DailyCostBaselineSection.phases),
            selectinload(DailyCostBaseline.exchange_rates),
            selectinload(DailyCostBaseline.rate_baseline).selectinload(DailyCostWellRateBaseline.catalogue_rates),
        )
        .where(DailyCostBaseline.id == baseline_id, DailyCostBaseline.organization_id == organization_id)
        .execution_options(populate_existing=True)
    ).unique().first()
    if baseline is None:
        raise HTTPException(status_code=404, detail="Daily cost baseline not found in this workspace")
    return baseline


def _ensure_rate_baseline(db: Session, organization_id: str, well: Well, user: User) -> DailyCostWellRateBaseline:
    with _WRITE_LOCK:
        locked_id = _lock_row_id(
            db, DailyCostWellRateBaseline,
            DailyCostWellRateBaseline.organization_id == organization_id,
            DailyCostWellRateBaseline.well_id == well.id,
        )
        if locked_id is not None:
            return _rate_baseline_by_id(db, organization_id, locked_id)
        baseline = DailyCostWellRateBaseline(
            id=uid(), organization_id=organization_id, well_id=well.id, locked_at=_now(), locked_by=_actor_name(user)
        )
        baseline.catalogue_rates = _capture_catalogue_rates(db, organization_id, well, baseline)
        db.add(baseline)
        try:
            _flush(db, operation="locking the well catalogue-rate baseline")
        except HTTPException as error:
            # Another application worker may have created the immutable
            # well-level snapshot between our existence check and flush. The
            # winner's snapshot is safe to reuse; only re-raise if it cannot be
            # found after the transaction was rolled back.
            if error.status_code != 409:
                raise
            existing_id = db.scalar(select(DailyCostWellRateBaseline.id).where(
                DailyCostWellRateBaseline.organization_id == organization_id,
                DailyCostWellRateBaseline.well_id == well.id,
            ))
            if existing_id is None:
                raise
            return _rate_baseline_by_id(db, organization_id, existing_id)
        return baseline


def _make_budget_line(
    organization_id: str, baseline: DailyCostBaseline, *, cost_group: str, budget_kind: str,
    item_key: str, item_code: str, item_name: str, source_line_id: str,
    section_id: str | None, phase_id: str | None, quantity: Decimal,
    unit_rate: Decimal, native_amount: Decimal, currency: str, fx_rate: Decimal,
    uom: str, sort_order: int, service_group: str = "", scope_key: str = "",
) -> DailyCostBaselineBudgetLine:
    return DailyCostBaselineBudgetLine(
        id=uid(), organization_id=organization_id, baseline_id=baseline.id, cost_group=cost_group,
        budget_kind=budget_kind,
        # A Day Rate service configured once for the whole well fans out to one
        # allowance per section and phase; the scope suffix keeps every
        # allowance and every budget_key distinct and clubbed per scope.
        item_key=f"{item_key}{scope_key}"[:64], item_code_snapshot=item_code, item_name_snapshot=item_name,
        service_group=(service_group or "").strip(),
        source_afe_line_id=source_line_id, section_id=section_id, phase_id=phase_id,
        quantity=Decimal(quantity), unit_rate=_rate(unit_rate), native_amount=_money(native_amount),
        currency=(currency or "").strip().upper(), exchange_rate=_fx(fx_rate),
        planned_amount=_money(Decimal(native_amount) * Decimal(fx_rate)), uom=uom or "", sort_order=sort_order,
    )


def _scope_key(section_id: str | None, phase_id: str | None) -> str:
    """A short, stable suffix that keeps one allowance per service scope.

    ``item_key``/``budget_key`` are the clubbing keys of the daily report, so a
    service priced on several scopes needs a distinct key per scope; the digest
    keeps the key inside the column length without depending on the plan order.
    """

    digest = hashlib.sha1(f"{section_id or ''}|{phase_id or ''}".encode("utf-8"), usedforsecurity=False).hexdigest()
    return f"~{digest[:8]}"


def _service_budget_scopes(line: Any, standard_currency: str) -> list[tuple[str, str | None, str | None, Decimal]]:
    """Split one AFE service allowance into one allowance per priced scope.

    A Day Rate service configured once for the whole well contributes one
    planned allowance for each section and phase it is used on, so the daily
    sheet reconciles each scope separately and the report still prints the
    service once. A single-scope line keeps the untouched legacy item key.
    """

    configured_scopes = any(
        getattr(row, "hole_section_id", None) for row in (getattr(line, "scope_rates", ()) or ())
    ) or any(
        getattr(row, "hole_section_id", None) for row in (getattr(line, "scope_days", ()) or ())
    )
    if not configured_scopes:
        # One allowance for the line, exactly as before: a well-wide rate card
        # is already a single clubbed allowance and keeps its leg-through key.
        return [("", line.hole_section_id, line.phase_id, Decimal(line.amount))]
    components = getattr(line, "components", ()) or ()
    grouped: dict[tuple[str | None, str | None], Decimal] = {}
    for component in components:
        key = (component.section_id, component.phase_id)
        grouped[key] = grouped.get(key, Decimal("0")) + Decimal(component.amount)
    if len(grouped) <= 1:
        section_id, phase_id = next(iter(grouped), (None, None))
        return [("", section_id, phase_id, Decimal(line.amount))]
    ordered = sorted(
        grouped.items(),
        key=lambda item: (
            item[0][0] is None,
            str(item[0][0] or ""),
            str(item[0][1] or ""),
        ),
    )
    return [(_scope_key(section_id, phase_id), section_id, phase_id, amount) for (section_id, phase_id), amount in ordered]


def _service_rate_snapshots(organization_id: str, line: Any, order: int) -> list[DailyCostBaselineServiceRate]:
    """Freeze the AFE rate card as daily-selectable rates.

    A Day Rate service configured once for the whole well contributes one rate
    row per section (and phase) it is priced on, so the daily sheet matches the
    right rate for the scope the activity happened in.
    """

    service_rates: list[DailyCostBaselineServiceRate] = []
    currency = line.currency.upper()
    if line.charging_basis == "Day Rate":
        index = 0
        seen: set[tuple[str, str | None, str | None]] = set()
        for row in getattr(line, "scope_rates", ()):
            key = (row.category, row.hole_section_id, row.phase_id)
            if key in seen:
                continue
            seen.add(key)
            service_rates.append(DailyCostBaselineServiceRate(
                id=uid(), organization_id=organization_id, service_id=line.service_id,
                source_afe_line_id=line.id, service_code_snapshot=line.service_code,
                service_name_snapshot=line.service_name, charging_basis=line.charging_basis,
                rate_kind="day_rate", charge_category=row.category, hole_section_id=row.hole_section_id,
                phase_id=row.phase_id, unit_rate=_rate(row.unit_rate), currency=currency,
                sort_order=order * 100 + index,
            ))
            index += 1
        for row in line.rates:
            service_rates.append(DailyCostBaselineServiceRate(
                id=uid(), organization_id=organization_id, service_id=line.service_id,
                source_afe_line_id=line.id, service_code_snapshot=line.service_code,
                service_name_snapshot=line.service_name, charging_basis=line.charging_basis,
                rate_kind="day_rate", charge_category=row.category, hole_section_id=line.hole_section_id,
                phase_id=line.phase_id, unit_rate=_rate(row.unit_rate), currency=currency,
                sort_order=order * 100 + index,
            ))
            index += 1
    elif line.charging_basis == "Per Service Rate":
        service_rates.append(DailyCostBaselineServiceRate(
            id=uid(), organization_id=organization_id, service_id=line.service_id,
            source_afe_line_id=line.id, service_code_snapshot=line.service_code,
            service_name_snapshot=line.service_name, charging_basis=line.charging_basis,
            rate_kind="per_service", charge_category="Operation", hole_section_id=line.hole_section_id,
            phase_id=line.phase_id, unit_rate=_rate(line.service_amount), currency=currency,
            sort_order=order * 100,
        ))
    else:
        for index, row in enumerate(line.section_rates):
            service_rates.append(DailyCostBaselineServiceRate(
                id=uid(), organization_id=organization_id, service_id=line.service_id,
                source_afe_line_id=line.id, service_code_snapshot=line.service_code,
                service_name_snapshot=line.service_name, charging_basis=line.charging_basis,
                rate_kind="per_section", charge_category="Operation", hole_section_id=row.hole_section_id,
                phase_id=row.phase_id, unit_rate=_rate(row.amount), currency=currency,
                sort_order=order * 100 + index,
            ))
    return service_rates


def _estimate_allowances(baseline, estimate, conversion, *, capture_rates=False):
    """Build the same scoped budget keys for initial capture and read-only SOW comparisons."""
    organization_id = baseline.organization_id
    budgets: list[DailyCostBaselineBudgetLine] = []
    service_rates: list[DailyCostBaselineServiceRate] = []
    order = 0
    for line in estimate.services:
        if not line.id:
            raise HTTPException(status_code=409, detail="A saved AFE service line has no stable identifier")
        currency, factor = line.currency.upper(), conversion.get(line.currency.upper())
        if factor is None or factor <= 0:
            raise HTTPException(status_code=422, detail=f"AFE is missing a conversion factor for {currency}")
        for scope_key, section_id, phase_id, native_amount in _service_budget_scopes(
            line, estimate.summary.currency.standard_currency
        ):
            budgets.append(_make_budget_line(
                organization_id, baseline, cost_group="Services", budget_kind="service",
                item_key=line.id, item_code=line.service_code, item_name=line.service_name,
                source_line_id=line.id, section_id=section_id, phase_id=phase_id, quantity=Decimal("1"),
                unit_rate=Decimal(line.service_amount), native_amount=native_amount, currency=currency,
                fx_rate=factor, uom="", sort_order=order, service_group=line.service_group,
                scope_key=scope_key,
            ))
            order += 1
        if capture_rates:
            service_rates.extend(_service_rate_snapshots(organization_id, line, order))

    for line in estimate.consumables:
        if not line.id:
            raise HTTPException(status_code=409, detail="A saved AFE consumable line has no stable identifier")
        currency, factor = line.currency.upper(), conversion.get(line.currency.upper())
        if factor is None or factor <= 0:
            raise HTTPException(status_code=422, detail=f"AFE is missing a conversion factor for {currency}")
        if line.category == "Drill Bits":
            kind, item_key = "drill_bit", line.drill_bit_id or ""
            item_code, item_name = line.bit_code or "DRILL-BIT", line.bit_name or "Drill bit allowance"
            rate_value, uom = Decimal(line.effective_rate or line.captured_rate or Decimal("0")), "unit"
        else:
            kind, item_key = "consumable_category", line.category
            item_code = f"BULK-{line.category.upper().replace(' ', '-')}"
            item_name, rate_value, uom = f"{line.category} allowance", Decimal("0"), ""
        budgets.append(_make_budget_line(
            organization_id, baseline, cost_group="Consumables", budget_kind=kind, item_key=item_key,
            item_code=item_code, item_name=item_name, source_line_id=line.id,
            section_id=line.hole_section_id, phase_id=line.phase_id, quantity=Decimal(line.quantity),
            unit_rate=rate_value, native_amount=Decimal(line.amount), currency=currency,
            fx_rate=factor, uom=uom, sort_order=order,
        ))
        order += 1

    for line in estimate.tangibles:
        if not line.id:
            raise HTTPException(status_code=409, detail="A saved AFE tangible line has no stable identifier")
        currency, factor = line.currency.upper(), conversion.get(line.currency.upper())
        if factor is None or factor <= 0:
            raise HTTPException(status_code=422, detail=f"AFE is missing a conversion factor for {currency}")
        budgets.append(_make_budget_line(
            organization_id, baseline, cost_group="Tangibles", budget_kind="tangible", item_key=line.tangible_id,
            item_code=line.tangible_code, item_name=line.tangible_name, source_line_id=line.id,
            section_id=None, phase_id=None, quantity=Decimal(line.quantity), unit_rate=Decimal(line.effective_rate),
            native_amount=Decimal(line.amount), currency=currency, fx_rate=factor, uom=line.uom, sort_order=order,
        ))
        order += 1
    return budgets, service_rates


def _report_allowances(db: Session, baseline: DailyCostBaseline, adjustment) -> list[DailyCostBaselineBudgetLine]:
    """Project signed SOW lines without updating the baseline, actuals or daily rate card."""
    if adjustment is None:
        return list(baseline.budget_lines)
    from app.services import sow_adjustment as sow

    org = baseline.organization_id
    bundle = sow._bundle_out(db, org, adjustment, "after")
    # A paired service retains its original ledger key only while it still
    # represents the same service. New lines keep their own revision identity.
    afe = db.get(Afe, baseline.afe_id)
    originals = dict(sow._source_rows(afe, None, "service_lines", "sv"))
    locked = {r.source_afe_line_id for r in baseline.budget_lines if r.cost_group == "Services"}
    services = []
    for line in bundle.services:
        original = originals.get(line.client_key)
        if original and original.id in locked and original.service_id == line.service_id:
            line = line.model_copy(update={"id": original.id})
        services.append(line)
    conversion = {r.currency_code.upper(): Decimal(r.rate) for r in bundle.summary.currency.exchange_rates}
    conversion[baseline.standard_currency.upper()] = Decimal("1")
    projected, _ = _estimate_allowances(baseline, bundle.model_copy(update={"services": services}), conversion)
    # Preserve the booked key when a single-scope service becomes multi-scope
    # or vice versa. Never assign one old key to an unrelated section.
    old_keys = {(r.source_afe_line_id, r.section_id, r.phase_id): r.item_key
                for r in baseline.budget_lines if r.cost_group == "Services"}
    for row in projected:
        if row.cost_group == "Services":
            identity = row.source_afe_line_id, row.section_id, row.phase_id
            row.item_key = old_keys.get(identity, row.item_key)
    # Signed group totals are authoritative even for aggregate-only legacy
    # approvals or a difference introduced by per-line currency rounding.
    for group, target in (("Services", adjustment.adjusted_services_total),
                          ("Consumables", adjustment.adjusted_consumables_total),
                          ("Tangibles", adjustment.adjusted_tangibles_total)):
        difference = _money(Decimal(target) - sum(r.planned_amount for r in projected if r.cost_group == group))
        if difference:
            projected.append(_make_budget_line(
                org, baseline, cost_group=group, budget_kind="sow_adjustment", item_key=f"{adjustment.id}:{group}",
                item_code="SOW", item_name=f"SOW Rev {adjustment.revision_number} · {group} adjustment",
                source_line_id=adjustment.id, section_id=None, phase_id=None, quantity=Decimal(1),
                unit_rate=Decimal(0), native_amount=difference, currency=baseline.standard_currency,
                fx_rate=Decimal(1), uom="", sort_order=len(projected),
            ))
    return projected


def _ensure_afe_baseline(
    db: Session, organization_id: str, well: Well, afe: Afe,
    rate_baseline: DailyCostWellRateBaseline, user: User,
) -> DailyCostBaseline:
    with _WRITE_LOCK:
        # Lock the AFE's baseline row (if it exists) without joining: the baseline
        # model loads its rate baseline with ``lazy="joined"``, and PostgreSQL
        # refuses ``FOR UPDATE`` over the nullable side of an outer join.
        locked_id = _lock_row_id(
            db, DailyCostBaseline,
            DailyCostBaseline.organization_id == organization_id, DailyCostBaseline.afe_id == afe.id,
        )
        if locked_id is not None:
            return _baseline_for(db, organization_id, locked_id)
        estimate = _estimate_for_daily_cost(db, organization_id, afe)
        if estimate.summary.total is None or not estimate.summary.currency.converted:
            raise HTTPException(status_code=422, detail="AFE estimate must have a complete standard-currency total")
        standard = estimate.summary.currency.standard_currency.upper()
        conversion: dict[str, Decimal] = {standard: Decimal("1")}
        for row in estimate.summary.currency.exchange_rates:
            conversion[row.currency_code.upper()] = Decimal(row.rate)
        for currency in estimate.summary.currency.currencies:
            conversion.setdefault(currency.upper(), Decimal("1") if currency.upper() == standard else Decimal("0"))
        if any(value <= 0 for value in conversion.values()):
            raise HTTPException(status_code=422, detail="AFE estimate is missing one or more currency conversion factors")

        baseline = DailyCostBaseline(
            id=uid(), organization_id=organization_id, well_id=well.id, afe_id=afe.id,
            rate_baseline_id=rate_baseline.id, afe_code_snapshot=afe.afe_code, afe_name_snapshot=afe.afe_name,
            standard_currency=standard,
            services_total=_money(estimate.summary.services_total or Decimal("0")),
            consumables_total=_money(estimate.summary.consumables_total or Decimal("0")),
            tangibles_total=_money(estimate.summary.tangibles_total or Decimal("0")),
            total_amount=_money(estimate.summary.total), afe_estimate_saved_at=afe.estimate_saved_at,
            locked_at=_now(), locked_by=_actor_name(user),
        )
        baseline.exchange_rates = [
            DailyCostBaselineExchangeRate(
                id=uid(), organization_id=organization_id, currency_code=code, rate=_fx(value), sort_order=index,
            ) for index, (code, value) in enumerate(sorted(conversion.items()))
        ]
        section_snapshots: dict[str, DailyCostBaselineSection] = {}
        for section_index, section in enumerate(estimate.well.sections):
            # Identity is the permanent occurrence (F04): a PH 0–1,000 and an
            # MH 0–3,000 using the same master both survive as separate frozen
            # rows. Legacy/complete scopes without an occurrence keep a stable
            # per-row key so nothing collapses silently.
            instance_id = getattr(section, "instance_id", None)
            scope_key = instance_id or f"section:{getattr(section, 'section_id', None) or section_index}"
            if scope_key in section_snapshots:
                scope_key = f"{scope_key}#{section_index}"
            snapshot = DailyCostBaselineSection(
                id=uid(), organization_id=organization_id, hole_section_id=section.hole_section_id,
                section_instance_id=instance_id,
                scope_key=scope_key,
                section_code_snapshot=section.section_code, section_name_snapshot=section.section_name,
                from_depth=depth_to_meters(section.from_depth, estimate.well.depth_unit) or Decimal("0.00"),
                to_depth=depth_to_meters(section.to_depth, estimate.well.depth_unit) or Decimal("0.00"),
                total_days=Decimal(section.total_days), sort_order=section_index,
            )
            snapshot.phases = [
                DailyCostBaselinePhase(
                    id=uid(), organization_id=organization_id, phase_id=phase.phase_id,
                    phase_code_snapshot=phase.phase_code, phase_name_snapshot=phase.phase_name,
                    days=Decimal(phase.days), sort_order=phase_index,
                ) for phase_index, phase in enumerate(section.phases)
            ]
            section_snapshots[scope_key] = snapshot
        baseline.well_sections = list(section_snapshots.values())

        budgets, service_rates = _estimate_allowances(baseline, estimate, conversion, capture_rates=True)
        baseline.budget_lines = budgets
        baseline.service_rates = service_rates
        db.add(baseline)
        try:
            _flush(db, operation="locking the AFE baseline")
        except HTTPException as error:
            # A second worker can race the first sheet for the same AFE. Once
            # the insert conflict rolls back, reuse the immutable baseline that
            # won the race instead of presenting a transient server failure.
            if error.status_code != 409:
                raise
            existing_id = db.scalar(select(DailyCostBaseline.id).where(
                DailyCostBaseline.organization_id == organization_id,
                DailyCostBaseline.afe_id == afe.id,
            ))
            if existing_id is None:
                raise
            return _baseline_for(db, organization_id, existing_id)
        return baseline


def _rate_snapshot_index(rate_baseline: DailyCostWellRateBaseline) -> dict[tuple[str, str], DailyCostCatalogueRateSnapshot]:
    return {(row.item_kind, row.item_id): row for row in rate_baseline.catalogue_rates}


def _daily_rate_option(row: DailyCostBaselineServiceRate, section_names: dict[str, str], phase_names: dict[tuple[str, str], str]) -> DailyCostRateOut:
    label = _label(row.service_code_snapshot, row.service_name_snapshot)
    if row.charge_category and row.rate_kind == "day_rate":
        label += f" · {row.charge_category}"
    if row.hole_section_id:
        label += f" · {section_names.get(row.hole_section_id, 'Section')}"
    if row.phase_id and row.hole_section_id:
        label += f" / {phase_names.get((row.hole_section_id, row.phase_id), 'Phase')}"
    return DailyCostRateOut(
        id=row.id, service_id=row.service_id, source_afe_line_id=row.source_afe_line_id,
        service_code=row.service_code_snapshot, service_name=row.service_name_snapshot,
        charging_basis=row.charging_basis, rate_kind=row.rate_kind, charge_category=row.charge_category, is_current=row.is_current,
        hole_section_id=row.hole_section_id, section_label=section_names.get(row.hole_section_id or "", ""),
        phase_id=row.phase_id, phase_label=phase_names.get((row.hole_section_id or "", row.phase_id or ""), ""),
        unit_rate=Decimal(row.unit_rate), currency=row.currency,
        display_name=f"{label} · {row.currency} {Decimal(row.unit_rate):,.4f}",
    )


def _snapshot_option(row: DailyCostCatalogueRateSnapshot) -> DailyCostCatalogueOption:
    _, _, _, category = CONSUMABLE_KIND_MODEL[row.item_kind]
    return DailyCostCatalogueOption(
        id=row.item_id, item_kind=row.item_kind, category=category, item_code=row.item_code,
        item_name=row.item_name, description="", uom=row.uom, captured_rate=Decimal(row.unit_rate),
        currency=row.currency, revision_number=row.revision_number, effective_date=row.effective_date,
        display_name=_label(row.item_code, row.item_name),
    )


def _baseline_out(baseline: DailyCostBaseline, rate_baseline: DailyCostWellRateBaseline) -> DailyCostBaselineOut:
    sections = _section_map(baseline)
    section_names = {key: _label(row.section_code_snapshot, row.section_name_snapshot) for key, row in sections.items()}
    phase_names = {
        (section.hole_section_id, phase.phase_id): _label(phase.phase_code_snapshot, phase.phase_name_snapshot)
        for section in baseline.well_sections for phase in section.phases
    }
    return DailyCostBaselineOut(
        id=baseline.id, rate_baseline_id=rate_baseline.id, afe_id=baseline.afe_id,
        afe_code=baseline.afe_code_snapshot, afe_name=baseline.afe_name_snapshot,
        standard_currency=baseline.standard_currency, total_amount=Decimal(baseline.total_amount),
        locked_at=baseline.locked_at, locked_by=baseline.locked_by,
        afe_estimate_saved_at=baseline.afe_estimate_saved_at,
        catalogue_rates=[_snapshot_option(row) for row in rate_baseline.catalogue_rates],
        service_rates=[_daily_rate_option(row, section_names, phase_names) for row in baseline.service_rates],
        budget_lines=[DailyCostBaselineBudgetOut(
            id=row.id, cost_group=row.cost_group, budget_kind=row.budget_kind, item_key=row.item_key,
            item_code=row.item_code_snapshot, item_name=row.item_name_snapshot, service_group=row.service_group,
            source_afe_line_id=row.source_afe_line_id,
            section_id=row.section_id, phase_id=row.phase_id, quantity=Decimal(row.quantity), unit_rate=Decimal(row.unit_rate),
            native_amount=Decimal(row.native_amount), currency=row.currency, exchange_rate=Decimal(row.exchange_rate),
            planned_amount=Decimal(row.planned_amount), uom=row.uom,
        ) for row in baseline.budget_lines],
        sections=[_section_option(section) for section in baseline.well_sections],
        exchange_rates={row.currency_code: Decimal(row.rate) for row in baseline.exchange_rates},
    )


def refresh_service_rates(db: Session, organization_id: str, entry_id: str, user: User, request: Request | None) -> DailyCostBaselineOut:
    """Append rate versions; never rewrite the budgets or an existing actual line."""
    with _WRITE_LOCK:
        entry = _get_entry(db, entry_id, organization_id, deleted=False)
        _lock_row_id(db, DailyCostBaseline, DailyCostBaseline.id == entry.baseline_id)
        baseline = _baseline_for(db, organization_id, entry.baseline_id)
        afe = _afe_or_422(db, organization_id, entry.afe_id, entry.well_id)
        estimate = _estimate_for_daily_cost(db, organization_id, afe)
        def signature(row: Any) -> tuple:
            return (row.service_id, row.source_afe_line_id, row.charging_basis, row.rate_kind,
                    row.charge_category, row.hole_section_id, row.phase_id, Decimal(row.unit_rate), row.currency)
        existing = {signature(row): row for row in baseline.service_rates}
        wanted = [_service_rate_snapshots(organization_id, line, index)
                  for index, line in enumerate(estimate.services)]
        wanted_keys = {signature(row) for rows in wanted for row in rows}
        changed = any(row.is_current != (signature(row) in wanted_keys) for row in baseline.service_rates)
        for row in baseline.service_rates:
            row.is_current = signature(row) in wanted_keys
        for rows in wanted:
            for row in rows:
                if signature(row) not in existing:
                    row.is_current = True
                    baseline.service_rates.append(row)
                    changed = True
        if changed:
            _audit(db, user=user, action="update", entity_type="daily_cost", entity_id=entry.id, label=entry.daily_cost_code, summary="Refreshed current AFE service rates; historical actuals and AFE budget retained", request=request)
        _commit(db)
        return _baseline_out(baseline, entry.rate_baseline)


def context_for_entry(db: Session, organization_id: str, entry_id: str) -> DailyCostBaselineOut:
    entry = _get_entry(db, entry_id, organization_id, deleted=False)
    return _baseline_out(entry.baseline, entry.rate_baseline)


def reference_data(db: Session, organization_id: str) -> DailyCostReference:
    rigs = db.scalars(select(Rig).where(Rig.organization_id == organization_id, Rig.is_deleted.is_(False)).order_by(Rig.rig_code)).all()
    wells = db.scalars(
        select(Well).options(
            joinedload(Well.rig), selectinload(Well.sections).selectinload(WellSection.hole_section),
            selectinload(Well.sections).selectinload(WellSection.phases).joinedload(WellPhase.phase),
            selectinload(Well.completion_sections).selectinload(WellSection.hole_section),
            selectinload(Well.completion_sections).selectinload(WellSection.phases).joinedload(WellPhase.phase),
        ).where(Well.organization_id == organization_id, Well.is_deleted.is_(False)).order_by(Well.well_code)
    ).unique().all()
    activities = db.scalars(select(Activity).where(Activity.organization_id == organization_id, Activity.is_deleted.is_(False)).order_by(Activity.activity_code)).all()
    sub_activities = db.scalars(
        select(WellSubActivity).options(joinedload(WellSubActivity.activity))
        .where(WellSubActivity.organization_id == organization_id, WellSubActivity.is_deleted.is_(False))
        .order_by(WellSubActivity.well_id, WellSubActivity.sub_activity_code)
    ).all()
    services = db.scalars(
        select(Service).options(joinedload(Service.vendor))
        .where(Service.organization_id == organization_id, Service.is_deleted.is_(False)).order_by(Service.service_code)
    ).unique().all()
    services = sorted(services, key=lambda service: (service_group_rank(service.service_group), service.service_code))
    vendors = db.scalars(select(Vendor).where(
        Vendor.organization_id == organization_id, Vendor.is_deleted.is_(False), Vendor.status == "active"
    ).order_by(Vendor.vendor_code)).all()
    currencies = db.scalars(select(Currency).where(
        Currency.organization_id == organization_id, Currency.is_deleted.is_(False)
    ).order_by(Currency.currency_code)).all()
    afe_rows = db.scalars(select(Afe).where(
        Afe.organization_id == organization_id, Afe.is_deleted.is_(False), Afe.estimate_saved_at.is_not(None)
    ).order_by(Afe.afe_code)).all()
    afe_options: list[DailyCostAfeOption] = []
    for afe in afe_rows:
        try:
            estimate = afe_service.get_estimate(db, organization_id, afe.id)
        except HTTPException:
            continue
        except Exception:  # noqa: BLE001 - one unusable AFE must not break the whole module
            db.rollback()  # a failed read would otherwise poison the rest of this request
            log.exception("Skipping AFE %s while building daily cost reference data", afe.afe_code)
            continue
        if estimate.summary.total is None or not estimate.summary.currency.converted:
            continue
        afe_options.append(DailyCostAfeOption(
            id=afe.id, well_id=afe.well_id, afe_code=afe.afe_code, afe_name=afe.afe_name,
            afe_type=afe.afe_type, status=afe.status, configuration_scope=afe.configuration_scope,
            standard_currency=estimate.summary.currency.standard_currency,
            total_cost=Decimal(estimate.summary.total), estimate_saved_at=afe.estimate_saved_at,
            display_name=f"{afe.afe_code} — {afe.afe_name} · {estimate.summary.currency.standard_currency} {Decimal(estimate.summary.total):,.3f}",
        ))

    catalogue_items: list[DailyCostCatalogueOption] = []
    # Category / subcategory / manufacturer labels shown while adding a line.
    option_names: dict[str, str] = dict(db.execute(
        select(CatalogueOption.id, CatalogueOption.value)
        .where(CatalogueOption.organization_id == organization_id)
    ).all())
    specs = (
        ("mud_chemical", MudChemical, "chemical_code", "chemical_name", "Mud Chemicals"),
        ("cement_additive", CementAdditive, "additive_code", "additive_name", "Cement Additives"),
        ("fuel", FuelType, "fuel_code", "fuel_name", "Fuel"),
        ("drill_bit", DrillBit, "bit_code", "bit_name", "Drill Bits"),
        ("tangible", Tangible, "tangible_code", "tangible_name", "Tangibles"),
    )
    for kind, model, code_attr, name_attr, category in specs:
        rows = db.scalars(select(model).where(
            model.organization_id == organization_id, model.is_deleted.is_(False)
        ).order_by(getattr(model, code_attr))).all()
        for row in rows:
            catalogue_items.append(DailyCostCatalogueOption(
                id=row.id, item_kind=kind, category=category, item_code=getattr(row, code_attr),
                item_name=getattr(row, name_attr), description=getattr(row, "description", "") or "",
                uom=getattr(row, "uom", "") or "unit", captured_rate=_rate(_catalogue_rate_value(row, kind)),
                currency=(getattr(row, "currency", "") or "").upper(),
                revision_number=int(getattr(row, "current_revision_number", 0) or 0),
                effective_date=getattr(row, "effective_date", None),
                # Section 5.5: an item whose master price is not yet effective
                # (or has no price at all) cannot be priced on save, so the
                # dialog must not offer it as a no-override choice.
                rate_available=_catalogue_rate_as_of(
                    db, organization_id, kind, row, date.today()
                ) is not None,
                display_name=_label(getattr(row, code_attr), getattr(row, name_attr)),
                unit_rate=Decimal(getattr(row, "unit_rate", 0) or 0),
                po_number=getattr(row, "po_number", "") or "",
                manufacturer_name=option_names.get(getattr(row, "manufacturer_id", None) or "") or "",
                category_name=option_names.get(getattr(row, "category_id", None) or "") or "",
                subcategory_name=option_names.get(getattr(row, "subcategory_id", None) or "") or "",
            ))
    # Multi-path register (section 5.6): every drilling path in the workspace
    # so a sheet can be filtered — or created — per path. Completion-only
    # wells simply have no rows here.
    path_rows = db.scalars(
        select(WellDrillingPath)
        .where(WellDrillingPath.organization_id == organization_id)
        .order_by(WellDrillingPath.well_id, WellDrillingPath.path_number)
    ).all()
    path_options = [
        DailyCostPathOption(
            id=row.id,
            well_id=row.well_id,
            path_code=row.path_code,
            path_name=f"{row.path_code} ({row.path_type})",
            path_type=row.path_type,
            status=row.status,
            origin=row.origin,
            parent_path_id=row.parent_path_id,
        )
        for row in path_rows
    ]
    instance_ids = {
        section.instance_id
        for well in wells
        for section in (*well.sections, *well.completion_sections)
        if section.instance_id
    }
    wb_by_instance: dict[str, str] = {}
    if instance_ids:
        wb_by_instance = dict(
            db.execute(
                select(WellSectionInstance.id, WellSectionInstance.wb_code).where(
                    WellSectionInstance.organization_id == organization_id,
                    WellSectionInstance.id.in_(instance_ids),
                )
            ).all()
        )
    rig_ids = {row.id for row in rigs}
    return DailyCostReference(
        paths=path_options,
        rigs=[DailyCostRigOption(id=row.id, rig_code=row.rig_code, rig_name=row.rig_name, display_name=_label(row.rig_code, row.rig_name)) for row in rigs],
        wells=[DailyCostWellOption(
            id=well.id, rig_id=well.rig_id, well_code=well.well_code, well_name=well.well_name,
            # The rig's own code/name travel with the well so a picker, register
            # partition or template can name the rig without a second lookup.
            rig_code=well.rig.rig_code if well.rig else "",
            rig_name=well.rig.rig_name if well.rig else "",
            display_name=_label(well.well_code, well.well_name), status=well.status, config_status=well.config_status,
            completion_status=well.completion_status,
            completion_config_status=well.completion_config_status,
            drilling_is_deleted=well.drilling_is_deleted,
            completion_is_deleted=well.completion_is_deleted,
            objective=well.objective,
            sections=[DailyCostSectionOption(
                hole_section_id=section.hole_section_id, section_code=section.hole_section.section_code,
                section_name=section.hole_section.section_name,
                from_depth=depth_to_meters(section.from_depth, well.depth_unit) or Decimal("0.00"),
                to_depth=depth_to_meters(section.to_depth, well.depth_unit) or Decimal("0.00"),
                total_days=sum((Decimal(phase.days) for phase in section.phases), Decimal("0")),
                phases=[{
                    "phase_id": phase.phase_id, "phase_code": phase.phase.phase_code,
                    "phase_name": phase.phase.phase_name, "days": Decimal(phase.days),
                } for phase in section.phases],
                path_id=section.path_id,
                instance_id=section.instance_id,
                wb_code=wb_by_instance.get(section.instance_id or "", None),
                drilling_kind=getattr(section, "drilling_kind", "new_hole") or "new_hole",
            ) for section in well.sections],
            completion_sections=[DailyCostSectionOption(
                hole_section_id=section.hole_section_id, section_code=section.hole_section.section_code,
                section_name=section.hole_section.section_name,
                from_depth=depth_to_meters(section.from_depth, well.depth_unit) or Decimal("0.00"),
                to_depth=depth_to_meters(section.to_depth, well.depth_unit) or Decimal("0.00"),
                total_days=sum((Decimal(phase.days) for phase in section.phases), Decimal("0")),
                phases=[{
                    "phase_id": phase.phase_id, "phase_code": phase.phase.phase_code,
                    "phase_name": phase.phase.phase_name, "days": Decimal(phase.days),
                } for phase in section.phases],
                path_id=section.path_id,
                instance_id=section.instance_id,
                wb_code=wb_by_instance.get(section.instance_id or "", None),
                drilling_kind=getattr(section, "drilling_kind", "new_hole") or "new_hole",
            ) for section in well.completion_sections],
        ) for well in wells if well.rig_id in rig_ids and well.rig and not well.rig.is_deleted],
        afes=afe_options,
        activities=[{"id": row.id, "activity_code": row.activity_code, "activity_name": row.activity_name, "display_name": _label(row.activity_code, row.activity_name)} for row in activities],
        sub_activities=[DailyCostSubActivityOption(
            id=row.id, well_id=row.well_id,
            scope=(row.scope if row.scope in ("drilling", "completion") else "drilling"),
            activity_id=row.activity_id, sub_activity_code=row.sub_activity_code,
            sub_activity_name=row.sub_activity_name, responsible_party=row.responsible_party,
            display_name=_label(row.sub_activity_code, row.sub_activity_name),
        ) for row in sub_activities],
        services=[{
            "id": row.id, "service_code": row.service_code, "service_name": row.service_name,
            "service_category": row.service_category, "service_group": row.service_group,
            "provider_type": row.provider_type,
            "vendor_id": row.vendor_id, "vendor_code": row.vendor.vendor_code if row.vendor else "",
            "vendor_name": row.vendor.vendor_name if row.vendor else "",
            "display_name": _label(row.service_code, row.service_name),
        } for row in services],
        catalogue_items=catalogue_items,
        vendors=[DailyCostVendorOption(
            id=row.id, vendor_code=row.vendor_code, vendor_name=row.vendor_name, vendor_type=row.vendor_type,
            status=row.status, display_name=_label(row.vendor_code, row.vendor_name),
        ) for row in vendors],
        currencies=sorted({*(row.currency_code.upper() for row in currencies), "USD"}),
        charge_categories=["Mobilization", "Demobilization", "Operation", "Standby", "Personnel-Operation", "Personnel-Standby", "Fixed Charge", "Others"],
        charge_bases=["Day Rate", "Per Service Rate", "Per Section Rate"],
        quantity_units=["days", "hours", "service", "section", "unit"],
        classifications=["Planned", "UPA", "NPT"],
        consumable_categories=["Mud Chemicals", "Cement Additives", "Fuel", "Drill Bits"],
        other_expense_types=[
            DailyCostOtherExpenseTypeOption(code=code, label=label)
            for code, label in OTHER_EXPENSE_TYPE_LABELS.items()
        ],
    )


def _created_day_or_503(db: Session, organization_id: str, entry_id: str) -> DailyCostDayOut:
    """Read the newly committed sheet without turning a read failure into a raw 500."""
    try:
        return get_day(db, organization_id, entry_id)
    except HTTPException:
        raise
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_http_error(error, operation="reading the created daily cost sheet") from error
    except Exception as error:  # noqa: BLE001 - response hydration is a workflow boundary
        db.rollback()
        log.exception("Daily cost %s was committed but could not be read back", entry_id)
        raise HTTPException(
            status_code=503,
            detail="The daily cost sheet was created, but the server could not load its details. "
                   "Refresh the register before trying again.",
        ) from error


def create_entry(db: Session, organization_id: str, data: DailyCostEntryCreate, user: User, request: Request | None) -> DailyCostDayOut:
    try:
        with _WRITE_LOCK:
            if _lock_row_id(db, Well, Well.id == data.well_id, Well.organization_id == organization_id) is None:
                raise HTTPException(status_code=422, detail="Select an active well from this workspace")
            # The AFE selects the independent Drilling or Completion well plan.
            # Validate that scope, never the legacy Drilling columns by default.
            afe = _afe_or_422(db, organization_id, data.afe_id, data.well_id)
            if _has_path_funding(db, organization_id, afe.id) and _dated_award(db, organization_id, afe, data.cost_date) is None:
                raise _no_dated_coverage(data.cost_date)
            entry_scope = afe.configuration_scope if afe.configuration_scope in ("drilling", "completion") else "drilling"
            well = _well_or_422(db, organization_id, data.well_id, entry_scope)
            has_sub_activity = db.scalar(
                select(WellSubActivity.id).where(
                    WellSubActivity.organization_id == organization_id,
                    WellSubActivity.well_id == well.id,
                    WellSubActivity.scope == entry_scope,
                    WellSubActivity.is_deleted.is_(False),
                ).limit(1)
            )
            if not has_sub_activity:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Configure the {entry_scope} well sub activities for {well.well_code} in Rig & Well Management "
                        "before entering daily costs. Every daily cost line needs the Activity and Sub activity."
                    ),
                )
            _reject_taken_day(db, organization_id, well, afe, data.cost_date)
            # Package B §3.1: cost entry never activates a scope. ``_well_or_422``
            # already enforced create_day against the persisted AFE scope
            # (Upcoming / Final review / Completed are denied there).
            rate_baseline = _ensure_rate_baseline(db, organization_id, well, user)
            baseline = _ensure_afe_baseline(db, organization_id, well, afe, rate_baseline, user)
            entry_usd_fx = Decimal("1.000000")
            if baseline.standard_currency.upper() != "USD":
                if data.usd_exchange_rate is not None:
                    entry_usd_fx = _fx(data.usd_exchange_rate)
                else:
                    baseline_fx = {row.currency_code.upper(): Decimal(row.rate) for row in baseline.exchange_rates}
                    if baseline_fx.get("USD") and baseline_fx["USD"] > 0:
                        entry_usd_fx = _fx(Decimal("1") / baseline_fx["USD"])
                    else:
                        prior_usd_fx = db.scalar(
                            select(DailyCostEntry.usd_exchange_rate)
                            .where(
                                DailyCostEntry.organization_id == organization_id,
                                DailyCostEntry.well_id == well.id,
                                DailyCostEntry.standard_currency == baseline.standard_currency,
                                DailyCostEntry.is_deleted.is_(False),
                                DailyCostEntry.usd_exchange_rate > 0,
                            )
                            .order_by(DailyCostEntry.cost_date.desc(), DailyCostEntry.created_at.desc())
                            .limit(1)
                        )
                        if prior_usd_fx is not None:
                            entry_usd_fx = _fx(prior_usd_fx)
            cost_code = _sheet_code(well.well_code, data.cost_date, afe.afe_code)
            entry = DailyCostEntry(
                id=uid(), organization_id=organization_id, rig_id=well.rig_id,
                rig_code_snapshot=well.rig.rig_code, rig_name_snapshot=well.rig.rig_name,
                well_id=well.id, well_code_snapshot=well.well_code, well_name_snapshot=well.well_name,
                afe_id=afe.id, afe_code_snapshot=afe.afe_code, afe_name_snapshot=afe.afe_name,
                afe_status_at_create=afe.status, rate_baseline_id=rate_baseline.id, baseline_id=baseline.id,
                daily_cost_code=cost_code, cost_date=data.cost_date, standard_currency=baseline.standard_currency,
                usd_exchange_rate=entry_usd_fx,
                remarks=data.remarks, status="draft", created_by=_actor_name(user), updated_by=_actor_name(user),
            )
            db.add(entry)
            _audit(
                db, user=user, action="create", entity_type="daily_cost", entity_id=entry.id, label=cost_code,
                summary=f"Started daily cost tracking for {well.well_code} on {data.cost_date.isoformat()} under AFE {afe.afe_code}; locked AFE budget and well catalogue rates",
                request=request,
            )
            _commit(db)
    except HTTPException:
        # Baseline construction can have flushed rows waiting in this
        # transaction. Always clear them before the request returns an error so
        # a dependency/session reuse cannot poison the next Daily Cost call.
        db.rollback()
        raise
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_http_error(error, operation="creating a daily cost sheet") from error
    except (DecimalException, ValidationError, ValueError, TypeError, KeyError, AttributeError) as error:
        db.rollback()
        log.exception("Daily cost creation rejected data for organization %s", organization_id)
        raise HTTPException(
            status_code=422,
            detail="The selected well or AFE contains data that cannot be used to start a Daily Cost Sheet. "
                   "Correct the AFE estimate or well setup, then retry.",
        ) from error
    except Exception as error:  # noqa: BLE001 - do not expose an opaque 500 at this workflow boundary
        db.rollback()
        log.exception("Unexpected Daily Cost creation failure for organization %s", organization_id)
        raise HTTPException(
            status_code=503,
            detail="Daily Cost Management could not start this sheet right now. "
                   "Refresh the register and retry; if it continues, contact the administrator.",
        ) from error
    return _created_day_or_503(db, organization_id, entry.id)


# The remaining validators, save/read lifecycles and dashboard functions follow below.


def _validate_scope(
    baseline: DailyCostBaseline,
    *,
    hole_section_id: str | None,
    phase_id: str | None,
    require_section: bool = False,
    section_instance_id: str | None = None,
) -> tuple[DailyCostBaselineSection | None, DailyCostBaselinePhase | None]:
    """Resolve the frozen scope row a line prices (F04).

    The permanent occurrence wins when the client names it. Without one, a
    master that occurs on several frozen rows is refused with a row error —
    two occurrences of one size (pilot and main hole) must never silently
    collapse onto whichever row the dictionary kept last.
    """
    if require_section and not hole_section_id and not section_instance_id:
        raise HTTPException(status_code=422, detail="Select a hole section for this daily cost line")
    section: DailyCostBaselineSection | None = None
    if section_instance_id:
        section = next(
            (row for row in baseline.well_sections if row.section_instance_id == section_instance_id),
            None,
        )
        if section is None:
            raise HTTPException(
                status_code=422,
                detail="The selected wellbore occurrence is not in this AFE's locked well plan",
            )
        if hole_section_id and section.hole_section_id != hole_section_id:
            raise HTTPException(
                status_code=422,
                detail="The selected occurrence belongs to a different hole section master",
            )
    elif hole_section_id:
        candidates = [row for row in baseline.well_sections if row.hole_section_id == hole_section_id]
        if len(candidates) > 1:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"This AFE locks {len(candidates)} occurrences of hole section "
                    f"{hole_section_id}. Choose the wellbore occurrence (section_instance_id) "
                    "this line prices."
                ),
            )
        section = candidates[0] if candidates else None
        if section is None:
            raise HTTPException(
                status_code=422, detail="The selected hole section is not in this AFE's locked well plan"
            )
    phase = None
    if phase_id:
        if section is None:
            raise HTTPException(status_code=422, detail="Choose a hole section before selecting a phase")
        phase = next((row for row in section.phases if row.phase_id == phase_id), None)
        if phase is None:
            raise HTTPException(status_code=422, detail="The selected phase is not configured under this hole section")
    return section, phase


def _existing_line_maps(entry: DailyCostEntry) -> dict[type[Any], dict[str, Any]]:
    return {model: {row.id: row for row in getattr(entry, attr)} for model, attr in LINE_RELATIONSHIP.items()}


def _check_line_id(line_id: str | None, existing: dict[str, Any], label: str) -> Any | None:
    if not line_id:
        return None
    row = existing.get(line_id)
    if row is None:
        raise HTTPException(status_code=422, detail=f"{label} line {line_id} does not belong to this daily sheet")
    return row


def _get_activity(
    db: Session, organization_id: str, activity_id: str, *, existing: bool, label: str
) -> Activity:
    row = _active_master(db, Activity, activity_id, organization_id, "Activity", allow_deleted=existing)
    if row.is_deleted and not existing:
        raise HTTPException(status_code=422, detail=f"{label}: select an active Master Data Activity")
    return row


def _get_vendor(
    db: Session, organization_id: str, vendor_id: str | None, *, existing: bool, label: str
) -> Vendor | None:
    if not vendor_id:
        return None
    vendor = _active_master(db, Vendor, vendor_id, organization_id, "vendor", allow_deleted=existing)
    if vendor.is_deleted and not existing:
        raise HTTPException(status_code=422, detail=f"{label}: select an active vendor")
    if vendor.status != "active" and not existing:
        raise HTTPException(status_code=422, detail=f"{label}: select an active vendor")
    return vendor


def _get_sub_activity(
    db: Session,
    organization_id: str,
    well_id: str,
    sub_activity_id: str | None,
    activity_id: str,
    *,
    expected_scope: str | None = None,
    existing: bool,
    label: str,
) -> WellSubActivity:
    if not sub_activity_id:
        raise HTTPException(
            status_code=422,
            detail=(
                f"{label}: select the well sub activity for this line. Configuring the well's sub activities "
                "in Rig & Well Management is mandatory before daily cost entry."
            ),
        )
    row = db.scalar(
        select(WellSubActivity).where(
            WellSubActivity.id == sub_activity_id,
            WellSubActivity.organization_id == organization_id,
            WellSubActivity.well_id == well_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=422, detail=f"{label}: select a sub activity configured for this well")
    if row.is_deleted and not existing:
        raise HTTPException(status_code=422, detail=f"{label}: the selected sub activity is inactive")
    if not existing and expected_scope in ("drilling", "completion") and row.scope != expected_scope:
        raise HTTPException(
            status_code=422,
            detail=f"{label}: select a sub activity configured for this sheet's {expected_scope} scope",
        )
    if row.activity_id != activity_id:
        raise HTTPException(status_code=422, detail=f"{label}: the sub activity must belong to the selected Master Data Activity")
    return row


def _resolve_fx(
    baseline: DailyCostBaseline,
    currency: str,
    label: str,
    *,
    line_exchange_rate: Decimal | None = None,
    entry_usd_fx: Decimal = Decimal("1"),
    extra_rates: dict[str, Decimal] | None = None,
    saved_line: Any | None = None,
) -> tuple[Decimal, Decimal]:
    """Return ``(factor_to_entry_standard, factor_to_usd)`` for ``currency``.

    When ``currency`` differs from ``USD`` / the locked currency setup, an
    explicit ``line_exchange_rate`` (1 unit of ``currency`` in ``USD``) satisfies
    conversion directly and can be stored column-wise on ``baseline.exchange_rates``.
    """
    code = (currency or "").strip().upper()
    if not code:
        raise HTTPException(status_code=422, detail=f"{label}: enter a currency")
    if (saved_line is not None and code == saved_line.currency.upper()
            and saved_line.exchange_rate > 0 and saved_line.usd_exchange_rate > 0
            and line_exchange_rate in (None, saved_line.usd_exchange_rate)):
        return Decimal(saved_line.exchange_rate), Decimal(saved_line.usd_exchange_rate)
    entry_std = (baseline.standard_currency or "USD").strip().upper()
    conversion = {row.currency_code.upper(): Decimal(row.rate) for row in baseline.exchange_rates}
    if extra_rates:
        conversion.update(extra_rates)

    # 1. Resolve factor to the sheet's standard currency.
    if code == entry_std:
        factor = _fx(Decimal("1"))
    elif line_exchange_rate is not None:
        if entry_std == "USD":
            factor = _fx(line_exchange_rate)
        elif code == "USD":
            factor = _fx(Decimal("1") / entry_usd_fx)
        else:
            factor = _fx(Decimal(line_exchange_rate) / entry_usd_fx)
    else:
        raw = conversion.get(code)
        if raw is None or raw <= 0:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{label}: currency {code} requires a USD conversion rate (exchange_rate) "
                    f"because {code} is not in the locked AFE currency setup."
                ),
            )
        factor = _fx(raw)

    # 2. Resolve standardized USD factor (1 unit of `code` = `usd_fx` USD).
    if code == "USD":
        usd_fx = _fx(Decimal("1"))
    elif line_exchange_rate is not None:
        usd_fx = _fx(line_exchange_rate)
    elif entry_std == "USD":
        usd_fx = factor
    else:
        usd_fx = _fx(factor * entry_usd_fx)
    return factor, usd_fx


def _rate_factor(
    baseline: DailyCostBaseline,
    currency: str,
    label: str,
    *,
    line_exchange_rate: Decimal | None = None,
    entry_usd_fx: Decimal = Decimal("1"),
    extra_rates: dict[str, Decimal] | None = None,
) -> Decimal:
    factor, _ = _resolve_fx(
        baseline,
        currency,
        label,
        line_exchange_rate=line_exchange_rate,
        entry_usd_fx=entry_usd_fx,
        extra_rates=extra_rates,
    )
    return factor


def _scope_snapshots(
    baseline: DailyCostBaseline, section: DailyCostBaselineSection | None
) -> tuple[str, str, str, str]:
    if section is None:
        return "", "", "", ""
    phase = next(
        (row for row in section.phases if row.phase_id == getattr(section, "_daily_phase_id", None)),
        None,
    )
    # Callers supply the phase separately below; this helper intentionally only
    # returns the section snapshots and keeps the return shape uniform.
    return section.section_code_snapshot, section.section_name_snapshot, "", ""


def _base_fields(
    db: Session,
    entry: DailyCostEntry,
    data: Any,
    *,
    label: str,
    require_section: bool = False,
    quantity_unit: str = "unit",
    existing_row: Any | None,
) -> tuple[dict[str, Any], Activity, DailyCostBaselineSection | None, DailyCostBaselinePhase | None, Vendor | None, WellSubActivity]:
    existing = existing_row is not None
    activity = _get_activity(db, entry.organization_id, data.activity_id, existing=existing, label=label)
    # Classification (Planned / UPA / NPT) comes from the Master Data Activity,
    # which already serves that job; nothing is entered on the daily line.
    classification = classify_activity(activity)
    unplanned = _unplanned_for_line_or_none(db, entry, data, label=label)
    if unplanned is not None:
        section, phase = _unplanned_scope(db, entry.organization_id, unplanned, data, label=label)
    else:
        section, phase = _validate_scope(
            entry.baseline,
            hole_section_id=data.hole_section_id,
            phase_id=data.phase_id,
            require_section=require_section,
            section_instance_id=data.section_instance_id,
        )
    entry_scope = (
        entry.afe.configuration_scope
        if entry.afe is not None and entry.afe.configuration_scope in ("drilling", "completion")
        else None
    )
    sub_activity = _get_sub_activity(
        db, entry.organization_id, entry.well_id, data.sub_activity_id, activity.id,
        expected_scope=entry_scope,
        existing=existing, label=label,
    )
    vendor = _get_vendor(db, entry.organization_id, data.vendor_id, existing=existing, label=label)
    party = data.party_name or (vendor.vendor_name if vendor else "")
    if classification in ("UPA", "NPT") and not (vendor or party):
        raise HTTPException(status_code=422, detail=f"{label}: identify the vendor or responsible party for UPA/NPT")

    code_currency = (data.currency or "").strip().upper()
    override = Decimal(data.override_rate) if data.override_rate is not None else None
    revision_number = None
    effective_date = None
    depth_unit = normalize_depth_unit(getattr(data, "actual_depth_unit", "m"))
    depth_input = (
        Decimal(data.actual_depth).quantize(MONEY, rounding=ROUND_HALF_UP)
        if getattr(data, "actual_depth", None) is not None
        else None
    )
    depth_meters = depth_to_meters(depth_input, depth_unit)
    section_code = section.section_code_snapshot if section else ""
    section_name = section.section_name_snapshot if section else ""
    phase_code = phase.phase_code_snapshot if phase else ""
    phase_name = phase.phase_name_snapshot if phase else ""
    return (
        {
            "organization_id": entry.organization_id,
            "entry_id": entry.id,
            "activity_id": activity.id,
            "activity_code_snapshot": activity.activity_code,
            "activity_name_snapshot": activity.activity_name,
            "section_code_snapshot": section_code,
            "section_name_snapshot": section_name,
            "phase_code_snapshot": phase_code,
            "phase_name_snapshot": phase_name,
            "sub_activity_id": sub_activity.id if sub_activity else None,
            "sub_activity_code_snapshot": sub_activity.sub_activity_code if sub_activity else "",
            "sub_activity_name_snapshot": sub_activity.sub_activity_name if sub_activity else "",
            "sub_activity_party_snapshot": sub_activity.responsible_party if sub_activity else "",
            "hole_section_id": section.hole_section_id if section else None,
            "section_instance_id": getattr(section, "section_instance_id", None),
            "worksheet_id": None,  # Assigned after pricing and historical scope checks.
            "phase_id": phase.phase_id if phase else None,
            "unplanned_section_id": unplanned.id if unplanned is not None else None,
            "classification": classification,
            "vendor_id": vendor.id if vendor else None,
            "vendor_code_snapshot": vendor.vendor_code if vendor else "",
            "vendor_name_snapshot": vendor.vendor_name if vendor else "",
            "party_name": party,
            "quantity": Decimal(data.quantity),
            "quantity_unit": quantity_unit,
            "captured_rate": Decimal("0"),
            "override_rate": override,
            "currency": code_currency,
            "exchange_rate": Decimal("0"),
            "amount": Decimal("0.00"),
            "standard_amount": Decimal("0.00"),
            "usd_exchange_rate": Decimal("1"),
            "usd_amount": Decimal("0.00"),
            "actual_depth": depth_meters,
            "actual_depth_input": depth_input,
            "actual_depth_unit": depth_unit,
            "depth_entry_seq": 0,
            "rate_source": "",
            "rate_revision_number": revision_number,
            "rate_effective_date": effective_date,
            "baseline_budget_line_id": None,
            "budget_key": "",
            "override_reason": data.override_reason,
            "remarks": data.remarks,
            "sort_order": 0,
        },
        activity,
        section,
        phase,
        vendor,
        sub_activity,
    )


def _budget_by_key(baseline: DailyCostBaseline) -> dict[str, list[DailyCostBaselineBudgetLine]]:
    result: dict[str, list[DailyCostBaselineBudgetLine]] = defaultdict(list)
    for row in baseline.budget_lines:
        result[f"{row.budget_kind}:{row.item_key}"].append(row)
    return result


def _service_budgets_for(
    budgets: dict[str, list[DailyCostBaselineBudgetLine]], source_line_id: str,
) -> list[DailyCostBaselineBudgetLine]:
    """Every locked allowance of one AFE service line, one per priced scope.

    A scope-aware line keys its allowances ``service:<line id>~<scope>``; a
    single-scope line keeps the plain ``service:<line id>`` key, so both forms
    are returned together.
    """

    exact = budgets.get(f"service:{source_line_id}")
    if exact is not None:
        return exact
    prefix = f"service:{source_line_id}~"
    return [row for key, rows in budgets.items() if key.startswith(prefix) for row in rows]


def _budget_for_scope(
    matching: Sequence[DailyCostBaselineBudgetLine], section_id: str | None, phase_id: str | None,
) -> DailyCostBaselineBudgetLine | None:
    """The allowance of exactly this scope, when the scope identifies only one.

    A rate entered for a whole section prices every phase under it, so an exact
    (section, phase) allowance is preferred and a section-only allowance is the
    fallback; anything still ambiguous stays unmatched rather than mis-clubbed.
    """

    exact = [row for row in matching if row.section_id == section_id and row.phase_id == phase_id]
    if len(exact) == 1:
        return exact[0]
    section_only = [row for row in matching if row.section_id == section_id]
    if len(section_only) == 1:
        return section_only[0]
    return None


def _match_service_budget(
    candidates: dict[str, DailyCostBaselineBudgetLine],
    line: DailyCostServiceLineIn,
    fallback_key: str,
) -> tuple[list[DailyCostBaselineBudgetLine], str]:
    """Match a service actual to the allowance of the line's own scope.

    A service priced on several scopes has one allowance per scope, so the
    scoped match wins; whole-well allowances remain the fallback.
    """

    scoped = [
        row for row in candidates.values()
        if row.section_id == line.hole_section_id and row.phase_id == line.phase_id
    ]
    if len(scoped) == 1:
        return scoped, f"service:{scoped[0].item_key}"
    resolved = scoped if scoped else list(candidates.values())
    if len(resolved) == 1:
        return resolved, f"service:{resolved[0].item_key}"
    return [], fallback_key


def _weighted_rate(lines: Sequence[DailyCostBaselineBudgetLine]) -> Decimal:
    """The single unit rate a clubbed allowance charges, weighted by quantity.

    A drill-bit or tangible allowance can be saved as several rows for the same
    item (a revision, a second purchase). Pricing the actual off the first row
    would quietly pick one of them, so the rate is the quantity-weighted average
    and falls back to the only unit rate when no quantity was recorded.
    """

    quantity = sum((Decimal(row.quantity) for row in lines), Decimal("0"))
    if quantity > 0:
        return _rate(sum((Decimal(row.quantity) * Decimal(row.unit_rate) for row in lines), Decimal("0")) / quantity)
    return _rate(lines[0].unit_rate) if lines else Decimal("0")


def _service_rate_or_422(
    entry: DailyCostEntry,
    line: DailyCostServiceLineIn,
    service: Service,
    classification: str,
) -> DailyCostBaselineServiceRate | None:
    baseline = entry.baseline
    unplanned = bool(getattr(line, "unplanned_section_id", None))
    if line.baseline_service_rate_id:
        rate = next((row for row in baseline.service_rates if row.id == line.baseline_service_rate_id), None)
        if rate is None or rate.service_id != service.id:
            raise HTTPException(status_code=422, detail=f"Service {service.service_code}: choose a rate from this AFE's locked estimate")
        if line.charging_basis and line.charging_basis != rate.charging_basis:
            raise HTTPException(status_code=422, detail=f"Service {service.service_code}: charging basis must match the saved AFE rate")
        if not unplanned and rate.hole_section_id and line.hole_section_id != rate.hole_section_id:
            raise HTTPException(status_code=422, detail=f"Service {service.service_code}: the AFE rate applies to a different hole section")
        if not unplanned and rate.phase_id and line.phase_id != rate.phase_id:
            raise HTTPException(status_code=422, detail=f"Service {service.service_code}: the AFE rate applies to a different phase")
        if rate.rate_kind == "day_rate" and line.charge_category != rate.charge_category:
            raise HTTPException(status_code=422, detail=f"Service {service.service_code}: charge category must match the selected Day Rate")
        return rate
    if classification == "Planned":
        # A service configured once for the whole well has one locked rate per
        # section and phase: resolve the rate of the scope this line records,
        # so the daily sheet never mixes one section's rate into another's.
        candidates = [
            row for row in baseline.service_rates
            if row.service_id == service.id and row.is_current
        ]
        if unplanned:
            # Price reference only: prefer the rate on the same section, else any AFE rate.
            candidates.sort(key=lambda row: row.hole_section_id != line.hole_section_id)
        for candidate in candidates:
            if not unplanned and candidate.hole_section_id and candidate.hole_section_id != line.hole_section_id:
                continue
            if not unplanned and candidate.phase_id and candidate.phase_id != line.phase_id:
                continue
            if line.charge_category and candidate.rate_kind == "day_rate" and candidate.charge_category != line.charge_category:
                continue
            if line.charging_basis and candidate.charging_basis != line.charging_basis:
                continue
            return candidate
    if classification == "Planned" and not unplanned:
        # F18: an authorized override — an entered rate plus its saved reason
        # and charging basis — is a valid Planned exception. Only a bare
        # Planned line with neither a locked rate nor such an override is
        # refused; the override path prices the line like any manual entry.
        if line.override_rate is not None and line.charging_basis:
            return None
        raise HTTPException(
            status_code=422,
            detail=(
                f"Service {service.service_code}: select its saved AFE rate, or enter an "
                "authorized override rate with a reason and charging basis, or record the "
                "service under a UPA/NPT Master Data Activity."
            ),
        )
    if line.override_rate is None:
        raise HTTPException(status_code=422, detail=f"Service {service.service_code}: an unplanned service needs an entered rate and reason")
    if not line.charging_basis:
        raise HTTPException(status_code=422, detail=f"Service {service.service_code}: select a charging basis for the manual UPA/NPT rate")
    return None


def _validate_service_unit(line: DailyCostServiceLineIn, basis: str, label: str) -> None:
    if basis == "Day Rate":
        if line.charge_category in SERVICE_ONE_TIME:
            if line.quantity_unit != "unit":
                raise HTTPException(status_code=422, detail=f"{label}: {line.charge_category} is a one-time unit charge")
        elif line.quantity_unit not in ("days", "hours"):
            raise HTTPException(status_code=422, detail=f"{label}: use days or hours for this Day Rate category")
        if line.quantity_unit == "hours" and line.quantity > Decimal("24"):
            raise HTTPException(status_code=422, detail=f"{label}: hours cannot exceed 24 for one daily line; enter days instead")
    elif basis == "Per Service Rate":
        if line.quantity_unit != "service":
            raise HTTPException(status_code=422, detail=f"{label}: select service as the quantity unit for a Per Service Rate")
    elif line.quantity_unit not in ("section", "unit"):
        raise HTTPException(status_code=422, detail=f"{label}: select section as the quantity unit for a Per Section Rate")


def _normalise_service(
    db: Session,
    entry: DailyCostEntry,
    line: DailyCostServiceLineIn,
    existing_rows: dict[str, Any],
    snapshots: dict[tuple[str, str], DailyCostCatalogueRateSnapshot],
    budgets: dict[str, list[DailyCostBaselineBudgetLine]],
    *,
    entry_usd_fx: Decimal = Decimal("1"),
    extra_rates: dict[str, Decimal] | None = None,
) -> tuple[dict[str, Any], Any | None, str]:
    """Price one visible service row and retain every priced AFE component."""
    old = _check_line_id(line.id, existing_rows, "Service")
    service = _active_master(
        db, Service, line.service_id, entry.organization_id, "service", allow_deleted=old is not None
    )
    if service.is_deleted and old is None:
        raise HTTPException(status_code=422, detail=f"Service {service.service_code} is inactive in Master Data")
    base, activity, section, phase, selected_vendor, sub_activity = _base_fields(
        db,
        entry,
        line,
        label=f"Service {service.service_code}",
        quantity_unit=line.quantity_unit,
        existing_row=old,
    )
    default_vendor = None
    if line.vendor_id is None and service.vendor_id:
        default_vendor = _get_vendor(db, entry.organization_id, service.vendor_id, existing=old is not None, label=f"Service {service.service_code}")
    vendor = selected_vendor or default_vendor
    base["vendor_id"] = vendor.id if vendor else None
    base["vendor_code_snapshot"] = vendor.vendor_code if vendor else ""
    base["vendor_name_snapshot"] = vendor.vendor_name if vendor else ""
    if not base["party_name"] and vendor:
        base["party_name"] = vendor.vendor_name

    # New clients send an explicit component list. Legacy API/import rows still
    # arrive through the scalar rate fields and are treated as one component.
    specs = list(line.rate_items) if line.rate_items else [None]
    if len(specs) > 1 and line.cost_items:
        raise HTTPException(
            status_code=422,
            detail=f"Service {service.service_code}: manual actual-cost breakdowns can only be used with one AFE cost item; keep them separate from multi-item rate detail.",
        )
    if any(spec is not None and not spec.baseline_service_rate_id for spec in specs) and not (
        len(specs) == 1 and specs[0] is not None and specs[0].override_rate is not None
    ):
        raise HTTPException(status_code=422, detail=f"Service {service.service_code}: each selected AFE cost item must identify its locked rate")
    component_fields: list[dict[str, Any]] = []
    audit_changes: list[tuple[Any, ...]] = []
    for index, spec in enumerate(specs):
        rate_id = spec.baseline_service_rate_id if spec is not None else line.baseline_service_rate_id
        selected_rate = next((row for row in entry.baseline.service_rates if row.id == rate_id), None) if rate_id else None
        category = selected_rate.charge_category if selected_rate and selected_rate.rate_kind == "day_rate" else line.charge_category
        basis_hint = selected_rate.charging_basis if selected_rate else line.charging_basis
        qty_unit = spec.quantity_unit if spec and spec.quantity_unit else None
        if qty_unit is None:
            if basis_hint == "Per Service Rate":
                qty_unit = "service"
            elif basis_hint == "Per Section Rate":
                qty_unit = "section"
            elif category in SERVICE_ONE_TIME:
                qty_unit = "unit"
            else:
                qty_unit = line.quantity_unit
        quantity = Decimal(spec.quantity if spec and spec.quantity is not None else line.quantity)
        if category in SERVICE_ONE_TIME and basis_hint == "Day Rate":
            quantity = Decimal("1")
        component_line = line.model_copy(update={
            "baseline_service_rate_id": rate_id,
            "charge_category": category,
            "charging_basis": basis_hint,
            "quantity": quantity,
            "quantity_unit": qty_unit,
            "currency": (spec.currency if spec and spec.currency else line.currency),
            "exchange_rate": (spec.exchange_rate if spec and spec.exchange_rate is not None else line.exchange_rate),
            "override_rate": (spec.override_rate if spec and spec.override_rate is not None else (line.override_rate if index == 0 else None)),
            "override_reason": (spec.override_reason if spec and spec.override_rate is not None else (line.override_reason if index == 0 and line.override_rate is not None else "")),
        })
        rate = _service_rate_or_422(entry, component_line, service, base["classification"])
        basis = rate.charging_basis if rate else component_line.charging_basis
        if not basis:
            raise HTTPException(status_code=422, detail=f"Service {service.service_code}: select a charging basis for this line")
        _validate_service_unit(component_line, basis, f"Service {service.service_code}")
        if basis in ("Per Service Rate", "Per Section Rate") and not component_line.hole_section_id:
            raise HTTPException(status_code=422, detail=f"Service {service.service_code}: select a hole section for this charging basis")
        if rate:
            base_rate = Decimal(rate.unit_rate)
            base_currency = rate.currency.upper()
            source = "afe_baseline"
            component_rate_id = rate.id
            budget_key = f"service:{rate.source_afe_line_id}"
            matching = _service_budgets_for(budgets, rate.source_afe_line_id)
            if not matching:
                candidates = {row.id: row for previous in entry.baseline.service_rates
                              if previous.service_id == service.id
                              for row in _service_budgets_for(budgets, previous.source_afe_line_id)}
                matching, budget_key = _match_service_budget(candidates, component_line, budget_key)
            budget = matching[0] if matching else None
            if rate.source_afe_line_id and len(matching) > 1:
                scoped_budget = _budget_for_scope(matching, component_line.hole_section_id, component_line.phase_id)
                if scoped_budget is not None:
                    budget = scoped_budget
                    budget_key = f"service:{budget.item_key}"
            if component_line.hole_section_id and not base["unplanned_section_id"]:
                _validate_scope(
                    entry.baseline, hole_section_id=component_line.hole_section_id,
                    phase_id=component_line.phase_id, require_section=True,
                    section_instance_id=getattr(component_line, "section_instance_id", None),
                )
        else:
            base_rate = Decimal("0")
            base_currency = (component_line.currency or "").upper()
            source = "manual_unplanned"
            component_rate_id = None
            budget_key = f"unplanned:service:{service.id}"
            budget = None
        currency = (component_line.currency or base_currency).upper()
        if not currency:
            raise HTTPException(status_code=422, detail=f"Service {service.service_code}: a currency is required")
        if component_line.override_rate is None and base_currency and currency != base_currency:
            raise HTTPException(status_code=422, detail=f"Service {service.service_code}: daily rate currency must match the locked AFE rate ({base_currency})")
        saved_component = None
        if old is not None and entry_usd_fx == entry.usd_exchange_rate:
            saved_component = next((item for item in old.rate_items if item.baseline_service_rate_id == component_rate_id), None)
            if saved_component is None and not old.rate_items and old.baseline_service_rate_id == component_rate_id:
                saved_component = old
        factor, usd_fx = _resolve_fx(
            entry.baseline, currency, f"Service {service.service_code}",
            line_exchange_rate=component_line.exchange_rate,
            entry_usd_fx=entry_usd_fx, extra_rates=extra_rates, saved_line=saved_component,
        )
        if component_line.exchange_rate is not None and extra_rates is not None:
            extra_rates[currency] = factor
        effective_rate = _rate(component_line.override_rate if component_line.override_rate is not None else base_rate)
        if component_line.override_rate is not None:
            source = "daily_override" if rate else "manual_unplanned"
        billable_quantity = Decimal("1") if basis == "Day Rate" and component_line.charge_category in SERVICE_ONE_TIME else quantity
        if basis == "Day Rate" and component_line.quantity_unit == "hours" and component_line.charge_category not in SERVICE_ONE_TIME:
            billable_quantity = quantity / Decimal("24")
        amount = _money(sum((item.amount for item in line.cost_items), Decimal("0"))) if index == 0 and line.cost_items else _money(billable_quantity * effective_rate)
        reason = component_line.override_reason
        if component_line.override_rate is not None:
            old_override = Decimal(old.override_rate) if old and index == 0 and old.override_rate is not None else None
            old_reason = old.override_reason if old and index == 0 else ""
            if old_override != Decimal(component_line.override_rate) or old_reason != reason:
                audit_changes.append((old_override, Decimal(component_line.override_rate), reason, currency, _label(service.service_code, service.service_name)))
        elif old and index == 0 and old.override_rate is not None:
            audit_changes.append((Decimal(old.override_rate), None, old.override_reason, currency, _label(service.service_code, service.service_name)))
        if base["unplanned_section_id"]:
            # An unplanned section never draws down an AFE allowance, even where its
            # price comes from the AFE rate of another section.
            budget = None
            budget_key = _unplanned_budget_key(base["unplanned_section_id"], f"service:{service.id}")
        component_fields.append({
            "baseline_service_rate_id": component_rate_id,
            "charge_category": component_line.charge_category,
            "charging_basis": basis,
            "quantity": quantity,
            "quantity_unit": component_line.quantity_unit,
            "captured_rate": _rate(base_rate),
            "override_rate": _rate(component_line.override_rate) if component_line.override_rate is not None else None,
            "currency": currency,
            "exchange_rate": factor,
            "amount": amount,
            "standard_amount": _money(amount * factor),
            "usd_exchange_rate": usd_fx,
            "usd_amount": _money(amount * usd_fx),
            "rate_source": source,
            "baseline_budget_line_id": budget.id if budget else None,
            "budget_key": budget_key,
            "override_reason": reason,
            "sort_order": index,
        })

    currencies = {item["currency"] for item in component_fields}
    factors = {item["exchange_rate"] for item in component_fields}
    if len(currencies) > 1 or len(factors) > 1:
        raise HTTPException(status_code=422, detail=f"Service {service.service_code}: cost items combined on one line must use the same currency and exchange rate")
    primary = component_fields[0]
    amount = _money(sum((item["amount"] for item in component_fields), Decimal("0")))
    standard_amount = _money(sum((item["standard_amount"] for item in component_fields), Decimal("0")))
    usd_amount = _money(sum((item["usd_amount"] for item in component_fields), Decimal("0")))
    base.update({
        "cost_items": [DailyCostServiceCostItem(description=item.description, amount=item.amount, sort_order=index) for index, item in enumerate(line.cost_items)],
        "rate_items": [DailyCostServiceRateItem(**item) for item in component_fields],
        "service_id": service.id,
        "service_code_snapshot": service.service_code,
        "service_name_snapshot": service.service_name,
        "service_group_snapshot": service.service_group,
        "charging_basis": primary["charging_basis"],
        "charge_category": primary["charge_category"],
        "baseline_service_rate_id": primary["baseline_service_rate_id"],
        "captured_rate": primary["captured_rate"],
        "override_rate": primary["override_rate"],
        "currency": primary["currency"],
        "exchange_rate": primary["exchange_rate"],
        "amount": amount,
        "standard_amount": standard_amount,
        "usd_exchange_rate": primary["usd_exchange_rate"],
        "usd_amount": usd_amount,
        "rate_source": primary["rate_source"],
        "baseline_budget_line_id": primary["baseline_budget_line_id"],
        "budget_key": primary["budget_key"],
        "sort_order": 0,
        "override_reason": primary["override_reason"],
        "remarks": line.remarks,
        "quantity": Decimal(line.quantity),
        "quantity_unit": line.quantity_unit,
    })
    if audit_changes:
        base["_override_audits"] = audit_changes
    return base, old, _label(service.service_code, service.service_name)


def _normalise_catalogue_line(
    db: Session,
    entry: DailyCostEntry,
    line: DailyCostConsumableLineIn | DailyCostTangibleLineIn,
    model: type[Any],
    kind: str,
    item_id: str,
    existing_rows: dict[str, Any],
    snapshots: dict[tuple[str, str], DailyCostCatalogueRateSnapshot],
    budgets: dict[str, list[DailyCostBaselineBudgetLine]],
    *,
    tangible: bool,
    entry_usd_fx: Decimal = Decimal("1"),
    extra_rates: dict[str, Decimal] | None = None,
    capture_snapshot: bool = True,
) -> tuple[dict[str, Any], Any | None, str]:
    label_group = "Tangible" if tangible else "Consumable"
    old = _check_line_id(line.id, existing_rows, label_group)
    item = _active_master(db, model, item_id, entry.organization_id, label_group.lower(), allow_deleted=old is not None)
    if item.is_deleted and old is None:
        raise HTTPException(status_code=422, detail=f"{label_group} {getattr(item, 'tangible_code', getattr(item, 'chemical_code', getattr(item, 'additive_code', getattr(item, 'fuel_code', getattr(item, 'bit_code', '')))))} is inactive in Master Data")
    item_code = getattr(item, "tangible_code", getattr(item, "chemical_code", getattr(item, "additive_code", getattr(item, "fuel_code", getattr(item, "bit_code", "")))))
    item_name = getattr(item, "tangible_name", getattr(item, "chemical_name", getattr(item, "additive_name", getattr(item, "fuel_name", getattr(item, "bit_name", "")))))
    base, activity, section, phase, vendor, sub_activity = _base_fields(
        db,
        entry,
        line,
        label=f"{label_group} {item_code}",
        require_section=not tangible,
        quantity_unit="unit",
        existing_row=old,
    )
    snapshot = snapshots.get((kind, item.id))
    # Section 5.5: a line already priced from a supplemental snapshot keeps
    # that exact locked rate forever — later master-data edits never restate
    # it (the A41 $100 stays $100 even after the master price becomes $15).
    supplemental_id: str | None = None
    supplemental_revision: int | None = None
    supplemental_effective: date | None = None
    old_supplemental: DailyCostSupplementalRateSnapshot | None = None
    if old is not None and getattr(old, "supplemental_rate_snapshot_id", None):
        old_supplemental = db.scalar(select(DailyCostSupplementalRateSnapshot).where(
            DailyCostSupplementalRateSnapshot.id == old.supplemental_rate_snapshot_id,
            DailyCostSupplementalRateSnapshot.organization_id == entry.organization_id,
            DailyCostSupplementalRateSnapshot.rate_baseline_id == entry.rate_baseline_id,
            DailyCostSupplementalRateSnapshot.item_kind == kind,
            DailyCostSupplementalRateSnapshot.item_id == item_id,
            or_(DailyCostSupplementalRateSnapshot.effective_date.is_(None),
                DailyCostSupplementalRateSnapshot.effective_date <= entry.cost_date),
        ))

    def _lock_supplemental() -> tuple[Decimal, str]:
        """Run the §5.5 four-step resolver and remember its snapshot for this line."""
        nonlocal supplemental_id, supplemental_revision, supplemental_effective
        resolved = resolve_catalogue_rate(
            db,
            entry.organization_id,
            item=item,
            kind=kind,
            cost_date=entry.cost_date,
            baseline=entry.rate_baseline,
            well_id=entry.well_id,
            capture_snapshot=capture_snapshot,
        )
        supplemental_id = resolved["snapshot_id"]
        supplemental_revision = resolved["revision_number"]
        supplemental_effective = resolved["effective_date"]
        return resolved["rate"], resolved["currency"]

    def _apply_locked_supplemental() -> tuple[Decimal, str]:
        nonlocal supplemental_id, supplemental_revision, supplemental_effective
        if old_supplemental is None:
            raise HTTPException(status_code=409, detail="The locked supplemental rate is unavailable")
        supplemental_id = old_supplemental.id
        supplemental_revision = int(old_supplemental.revision_number)
        supplemental_effective = old_supplemental.effective_date
        return Decimal(old_supplemental.unit_rate), (old_supplemental.currency or "").upper()

    if kind == "drill_bit":
        item_key = f"drill_bit:{item.id}"
        matching_budget = budgets.get(item_key, [])
    elif tangible:
        item_key = f"tangible:{item.id}"
        matching_budget = budgets.get(item_key, [])
    else:
        item_key = f"consumable_category:{line.category}"
        matching_budget = budgets.get(item_key, [])
    if kind == "mud_chemical":
        budget = matching_budget[0] if matching_budget else None
        saved = old is not None and old.item_kind == kind and old.item_id == item_id
        if saved:
            if old.rate_effective_date and old.rate_effective_date > entry.cost_date:
                raise HTTPException(status_code=422, detail="The saved mud price starts after this cost date. Review the sheet date.")
            base_rate, base_currency = Decimal(old.captured_rate), old.currency
            supplemental_id = old.supplemental_rate_snapshot_id
            supplemental_revision = old.rate_revision_number
            supplemental_effective = old.rate_effective_date
            source = old.rate_source
            if not old.catalogue_rate_snapshot_id:
                snapshot = None
        elif item.is_deleted:
            raise HTTPException(status_code=422, detail="Choose an active mud chemical.")
        elif line.override_rate is not None:
            base_rate, base_currency = (Decimal(snapshot.unit_rate), snapshot.currency) if snapshot else (Decimal("0"), "")
            source = "daily_override"
        else:
            base_rate, base_currency = _lock_supplemental()
            if line.expected_mud_revision is not None and line.expected_mud_revision != supplemental_revision:
                raise HTTPException(status_code=409, detail="Mud price changed. Refresh the pricing preview and review the new rate.")
            source = "supplemental_rate_snapshot"
            snapshot = None
    elif kind in ("cement_additive", "fuel"):
        # Bulk AFE allowances are budget envelopes, not unit prices. Price each
        # daily chemical/item from the frozen well catalogue, while mapping the
        # actual to its category allowance so the AFE balance still reconciles.
        budget = matching_budget[0] if matching_budget else None
        if old_supplemental is not None:
            base_rate, base_currency = _apply_locked_supplemental()
            source = "supplemental_rate_snapshot"
        elif snapshot:
            base_rate = Decimal(snapshot.unit_rate)
            base_currency = snapshot.currency.upper()
            source = "catalogue_baseline"
        elif line.override_rate is not None:
            base_rate = Decimal("0")
            base_currency = ""
            source = "manual_unplanned"
        else:
            # Item absent from the original lock: resolve prospectively against
            # the master catalogue and freeze a supplemental snapshot (5.5).
            base_rate, base_currency = _lock_supplemental()
            source = "supplemental_rate_snapshot"
    elif old_supplemental is not None:
        budget = None
        base_rate, base_currency = _apply_locked_supplemental()
        source = "supplemental_rate_snapshot"
    elif matching_budget:
        base_rate = _weighted_rate(matching_budget)
        base_currency = matching_budget[0].currency.upper()
        budget = matching_budget[0]
        source = "afe_baseline"
    elif snapshot:
        base_rate = Decimal(snapshot.unit_rate)
        base_currency = snapshot.currency.upper()
        budget = budgets.get(item_key, [None])[0]
        source = "catalogue_baseline"
    elif line.override_rate is not None:
        base_rate = Decimal("0")
        base_currency = ""
        budget = None
        source = "manual_unplanned"
    else:
        # No baseline row and no override: the §5.5 resolver prices the item
        # from its master history (capturing a supplemental snapshot), or
        # refuses with a dated message when no price qualifies.
        budget = None
        base_rate, base_currency = _lock_supplemental()
        source = "supplemental_rate_snapshot"
    currency = (line.currency or base_currency).upper()
    if kind == "mud_chemical" and line.override_rate is None:
        currency = base_currency.upper()
    if not currency:
        raise HTTPException(status_code=422, detail=f"{label_group} {item_code}: enter a currency")
    if line.override_rate is None and base_currency and currency != base_currency:
        raise HTTPException(status_code=422, detail=f"{label_group} {item_code}: daily rate currency must match the locked baseline rate ({base_currency})")
    factor, usd_fx = _resolve_fx(
        entry.baseline,
        currency,
        f"{label_group} {item_code}",
        line_exchange_rate=line.exchange_rate,
        entry_usd_fx=entry_usd_fx,
        extra_rates=extra_rates,
        saved_line=old if entry_usd_fx == entry.usd_exchange_rate else None,
    )
    if line.exchange_rate is not None and extra_rates is not None:
        extra_rates[currency] = factor
    effective_rate = _rate(line.override_rate if line.override_rate is not None else base_rate)
    quantity = Decimal(line.quantity)
    amount = _money(quantity * effective_rate)
    if line.override_rate is not None:
        source = "daily_override" if base_currency else "manual_unplanned"
    old_override = Decimal(old.override_rate) if old and old.override_rate is not None else None
    old_reason = old.override_reason if old else ""
    label = _label(item_code, item_name)
    audit_change = None
    if line.override_rate is not None and (old_override != Decimal(line.override_rate) or old_reason != line.override_reason):
        audit_change = (old_override, Decimal(line.override_rate), line.override_reason, currency, label)
    elif old_override is not None and line.override_rate is None:
        audit_change = (old_override, None, old_reason, currency, label)
    base.update(
        {
            "captured_rate": _rate(base_rate),
            "override_rate": _rate(line.override_rate) if line.override_rate is not None else None,
            "currency": currency,
            "exchange_rate": factor,
            "amount": amount,
            "standard_amount": _money(amount * factor),
            "usd_exchange_rate": usd_fx,
            "usd_amount": _money(amount * usd_fx),
            "rate_source": source,
            "rate_revision_number": snapshot.revision_number if snapshot else supplemental_revision,
            "rate_effective_date": snapshot.effective_date if snapshot else supplemental_effective,
            "baseline_budget_line_id": None if base["unplanned_section_id"] else (budget.id if budget else None),
            "budget_key": (
                _unplanned_budget_key(base["unplanned_section_id"], item_key)
                if base["unplanned_section_id"]
                else (item_key if budget else f"unplanned:{item_key}")
            ),
            "override_reason": line.override_reason,
            "remarks": line.remarks,
            "quantity": quantity,
            "quantity_unit": "unit",
            "catalogue_rate_snapshot_id": snapshot.id if snapshot else None,
            "supplemental_rate_snapshot_id": supplemental_id,
        }
    )
    if audit_change:
        base["_override_audit"] = audit_change
    if tangible:
        base.update(
            {
                "tangible_id": item.id,
                "tangible_code_snapshot": item_code,
                "tangible_name_snapshot": item_name,
                "uom": snapshot.uom if snapshot else (getattr(item, "uom", "") or "unit"),
            }
        )
    else:
        if not isinstance(line, DailyCostConsumableLineIn):
            raise HTTPException(status_code=422, detail="Expected a consumable cost line")
        base.update(
            {
                "category": line.category,
                "item_kind": kind,
                "item_id": item.id,
                "item_code_snapshot": item_code,
                "item_name_snapshot": item_name,
                "uom": snapshot.uom if snapshot else (getattr(item, "uom", "") or "unit"),
            }
        )
    return base, old, label


def _normalise_other_expense(
    db: Session,
    entry: DailyCostEntry,
    line: DailyCostOtherExpenseLineIn,
    existing_rows: dict[str, Any],
    *,
    entry_usd_fx: Decimal = Decimal("1"),
    extra_rates: dict[str, Decimal] | None = None,
) -> tuple[dict[str, Any], Any | None, str]:
    """Price one unexpected charge (Lost In Hole, hole problem, claim) on the sheet.

    These costs have no AFE or catalogue allowance, so the entered unit rate is the
    price, the line never carries a rate override, and the amount is deducted from
    the locked AFE total instead of reconciled against a budget line. The remark is
    mandatory because it is the only narrative that explains the charge.
    """
    old = _check_line_id(line.id, existing_rows, "Other expense")
    type_label = OTHER_EXPENSE_TYPE_LABELS.get(line.expense_type, line.expense_type)
    remarks = line.remarks.strip()
    if len(remarks) < OTHER_EXPENSE_MIN_REMARKS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Other expense {type_label}: remarks are mandatory (at least "
                f"{OTHER_EXPENSE_MIN_REMARKS} characters). State what was lost in hole, the incident, "
                "or the claim this charge covers."
            ),
        )
    base, _activity, _section, _phase, _vendor, _sub_activity = _base_fields(
        db,
        entry,
        line,
        label=f"Other expense {type_label}",
        quantity_unit=line.quantity_unit,
        existing_row=old,
    )
    currency = (line.currency or entry.standard_currency).upper()
    factor, usd_fx = _resolve_fx(
        entry.baseline,
        currency,
        f"Other expense {type_label}",
        line_exchange_rate=line.exchange_rate,
        entry_usd_fx=entry_usd_fx,
        extra_rates=extra_rates,
        saved_line=old if entry_usd_fx == entry.usd_exchange_rate else None,
    )
    if line.exchange_rate is not None and extra_rates is not None:
        extra_rates[currency] = factor
    quantity = Decimal(line.quantity)
    amount = _money(quantity * _rate(line.unit_rate))
    base.update(
        {
            "captured_rate": _rate(line.unit_rate),
            "override_rate": None,
            "override_reason": "",
            "currency": currency,
            "exchange_rate": factor,
            "amount": amount,
            "standard_amount": _money(amount * factor),
            "usd_exchange_rate": usd_fx,
            "usd_amount": _money(amount * usd_fx),
            "rate_source": OTHER_EXPENSE_RATE_SOURCE,
            "baseline_budget_line_id": None,
            "budget_key": f"other:{line.expense_type}",
            "remarks": remarks,
            "quantity": quantity,
            "quantity_unit": line.quantity_unit,
            "expense_type": line.expense_type,
            "expense_type_label": type_label,
            "expense_description": line.expense_description,
        }
    )
    return base, old, _label(line.expense_type, type_label)


def _service_allocation_scope(fields: dict[str, Any]) -> tuple[str, str, str, str, str, str]:
    return (
        fields.get("activity_id") or "", fields.get("sub_activity_id") or "",
        fields.get("section_instance_id") or fields.get("hole_section_id") or "",
        fields.get("phase_id") or "", fields.get("worksheet_id") or "", fields.get("unplanned_section_id") or "",
    )


def _club_duplicate_service_fields(services: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse repeated payload rows for the same service allocation.

    This also upgrades sheets that historically had one payload row per cost
    category. Distinct locked rate ids are combined; repeated ids remain an
    error rather than silently double billing.
    """
    result: list[dict[str, Any]] = []
    positions: dict[tuple[str, ...], int] = {}
    for fields in services:
        key = (fields["service_id"], *_service_allocation_scope(fields))
        index = positions.get(key)
        if index is None:
            positions[key] = len(result)
            result.append(fields)
            continue
        current = result[index]
        if current.get("_existing") and fields.get("_existing"):
            # Two independently saved identities are never collapsed on resave.
            raise HTTPException(status_code=422, detail="Two saved service lines use the same activity and worksheet scope. Review them before merging.")
        if fields.get("_existing"):
            current, fields = fields, current
            result[index] = current
        current_items = list(current.get("rate_items") or [])
        next_items = list(fields.get("rate_items") or [])
        current_ids = {item.baseline_service_rate_id for item in current_items if item.baseline_service_rate_id}
        next_ids = {item.baseline_service_rate_id for item in next_items if item.baseline_service_rate_id}
        if not next_items or not current_items or current_ids.intersection(next_ids):
            code = fields.get("service_code_snapshot") or fields["service_id"]
            raise HTTPException(status_code=422, detail=f"Service {code}: the same AFE cost item is already entered under this activity, sub activity and scope. Use a different sub activity for distinct work.")
        if current.get("currency") != fields.get("currency") or current.get("exchange_rate") != fields.get("exchange_rate"):
            code = fields.get("service_code_snapshot") or fields["service_id"]
            raise HTTPException(status_code=422, detail=f"Service {code}: cost items combined on one line must use the same currency and exchange rate.")
        if (current.get("cost_items") or fields.get("cost_items")) and len(current_items + next_items) > 1:
            code = fields.get("service_code_snapshot") or fields["service_id"]
            raise HTTPException(
                status_code=422,
                detail=f"Service {code}: manual actual-cost breakdowns can only be used with one AFE cost item; keep them separate from multi-item rate detail.",
            )
        current["rate_items"] = current_items + next_items
        current["cost_items"] = list(current.get("cost_items") or []) + list(fields.get("cost_items") or [])
        for name in ("amount", "standard_amount", "usd_amount"):
            current[name] = _money(Decimal(current[name]) + Decimal(fields[name]))
        current["_override_audits"] = list(current.get("_override_audits") or []) + list(fields.get("_override_audits") or [])
        # Retain a primary-row override audit emitted in the legacy path.
        if fields.get("_override_audit"):
            current.setdefault("_override_audits", []).append(fields["_override_audit"])
    return result


def _reject_duplicate_service_sub_activity(services: list[dict[str, Any]]) -> None:
    """One parent service row per activity/sub-activity/operational scope.

    Different locked AFE rates are retained as children of that row. The exact
    rate id, rather than its display category, identifies a duplicate component.
    """
    parent_keys: set[tuple[str, ...]] = set()
    allocation_hours: dict[tuple[str, ...], Decimal] = {}
    for fields in services:
        identity = (fields["service_id"], *_service_allocation_scope(fields))
        if identity in parent_keys:
            code = fields.get("service_code_snapshot") or fields["service_id"]
            sub = fields.get("sub_activity_code_snapshot") or "the same sub activity"
            raise HTTPException(
                status_code=422,
                detail=f"Service {code} is already entered under sub activity {sub} for this activity and scope. Add its other cost items to the existing service line.",
            )
        parent_keys.add(identity)
        components = fields.get("rate_items") or []
        seen_rate_ids: set[str] = set()
        if not components:
            components = [{
                "baseline_service_rate_id": fields.get("baseline_service_rate_id"),
                "charge_category": fields.get("charge_category"),
                "charging_basis": fields.get("charging_basis"),
                "quantity_unit": fields.get("quantity_unit"),
                "quantity": fields.get("quantity"),
            }]
        def item_value(item: Any, name: str, default: Any = None) -> Any:
            return item.get(name, default) if isinstance(item, dict) else getattr(item, name, default)

        for item in components:
            rate_id = item_value(item, "baseline_service_rate_id")
            if rate_id and rate_id in seen_rate_ids:
                raise HTTPException(status_code=422, detail="The same AFE cost item cannot be selected twice for one service.")
            if rate_id:
                seen_rate_ids.add(rate_id)
            category = item_value(item, "charge_category", fields.get("charge_category")) or "Operation"
            basis = item_value(item, "charging_basis", fields.get("charging_basis"))
            unit = item_value(item, "quantity_unit", fields.get("quantity_unit"))
            quantity = Decimal(item_value(item, "quantity", fields.get("quantity", 0)))
            if basis == "Day Rate" and unit == "hours" and category not in SERVICE_ONE_TIME:
                alloc_key = (*identity, category)
                allocation_hours[alloc_key] = max(allocation_hours.get(alloc_key, Decimal("0")), quantity)

    totals: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    for key, hours in allocation_hours.items():
        service_id, category = key[0], key[-1]
        totals[(service_id, category)] += hours
        if totals[(service_id, category)] > 24:
            service = next((row for row in services if row["service_id"] == service_id), {})
            code = service.get("service_code_snapshot") or service_id
            raise HTTPException(status_code=422, detail=f"Service {code}: total allocated {category} hours cannot exceed 24 on one daily sheet")

    operational_hours: dict[tuple[str, ...], Decimal] = {}
    for fields in services:
        components = fields.get("rate_items") or [{
            "charge_category": fields.get("charge_category"),
            "charging_basis": fields.get("charging_basis"),
            "quantity_unit": fields.get("quantity_unit"),
            "quantity": fields.get("quantity"),
        }]
        durations = [
            Decimal(item_value(item, "quantity", fields.get("quantity", 0)))
            for item in components
            if item_value(item, "charging_basis", fields.get("charging_basis")) == "Day Rate"
            and item_value(item, "charge_category", fields.get("charge_category")) not in SERVICE_ONE_TIME
            and item_value(item, "quantity_unit", fields.get("quantity_unit")) == "hours"
        ]
        if durations:
            key = (fields.get("classification") or "Planned", *_service_allocation_scope(fields))
            operational_hours[key] = max(operational_hours.get(key, Decimal("0")), max(durations))
    total_operational_hours = sum(operational_hours.values(), Decimal("0"))
    if total_operational_hours > Decimal("24"):
        raise HTTPException(
            status_code=422,
            detail=(f"Whole-well operational allocations total {total_operational_hours:g} hours on this daily sheet. "
                    "After repeated service charges are deduplicated, Planned, NPT and UPA time together cannot exceed 24 hours."),
        )


def _max_depth_seq_for_well_date(
    db: Session,
    organization_id: str,
    well_id: str,
    cost_date: date,
) -> int:
    highest = 0
    for model, _group in LINE_MODELS:
        val = db.scalar(
            select(func.max(model.depth_entry_seq))
            .join(DailyCostEntry, model.entry_id == DailyCostEntry.id)
            .where(
                model.organization_id == organization_id,
                DailyCostEntry.organization_id == organization_id,
                DailyCostEntry.well_id == well_id,
                DailyCostEntry.cost_date == cost_date,
                DailyCostEntry.is_deleted.is_(False),
            )
        )
        if val is not None and int(val) > highest:
            highest = int(val)
    return highest


def _normalize_payload(
    db: Session,
    entry: DailyCostEntry,
    payload: DailyCostSaveIn,
    worksheets: _Worksheets,
    *,
    append: bool = False,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    dict[str, Decimal],
    Decimal,
]:
    entry_usd_fx = (
        _fx(payload.usd_exchange_rate)
        if payload.usd_exchange_rate is not None and entry.standard_currency.upper() != "USD"
        else _fx(Decimal(entry.usd_exchange_rate or Decimal("1")))
    )
    if entry.standard_currency.upper() == "USD":
        entry_usd_fx = _fx(Decimal("1"))

    extra_rates: dict[str, Decimal] = {}
    existing_maps = _existing_line_maps(entry)
    snapshots = _rate_snapshot_index(entry.rate_baseline)
    budgets = _budget_by_key(entry.baseline)
    services: list[dict[str, Any]] = []
    consumables: list[dict[str, Any]] = []
    tangibles: list[dict[str, Any]] = []
    other_expenses: list[dict[str, Any]] = []
    staged: list[tuple[int, Any, Any | None, dict[str, Any]]] = []

    def preserving_input(line: Any, model: type[Any]) -> Any:
        old = existing_maps[model].get(line.id)
        # An omitted occurrence on an existing line preserves the exact locked
        # scope. A different explicit master is an intentional scope change.
        if old is None:
            return line
        preserved = {key: getattr(old, key) for key in ("hole_section_id", "phase_id") if key not in line.model_fields_set}
        if line.section_instance_id is None and preserved.get("hole_section_id", line.hole_section_id) == old.hole_section_id:
            preserved["section_instance_id"] = old.section_instance_id
        return line.model_copy(update=preserved) if preserved else line

    if append:
        # Keep imported-to rows exactly as stored, including historical rates,
        # FX, manual rates and relationships; never reprice them to append rows.
        for model, group in zip(LINE_RELATIONSHIP, (services, consumables, tangibles, other_expenses), strict=True):
            for row in existing_maps[model].values():
                group.append({column.key: getattr(row, column.key) for column in model.__table__.columns})
                group[-1]["_existing"] = True
                if model is DailyCostServiceLine:
                    group[-1].update(rate_items=list(row.rate_items), cost_items=list(row.cost_items))

    def stage(group: list[dict[str, Any]], line: Any, fields: dict[str, Any], old: Any | None) -> None:
        fields["sort_order"] = len(group)
        fields["id"] = old.id if old else uid()
        fields["_existing"] = old is not None
        fields["worksheet_id"] = worksheets.resolve_line(line, old, fields)
        group.append(fields)
        staged.append((len(staged), line, old, fields))

    for line in payload.services:
        line = preserving_input(line, DailyCostServiceLine)
        fields, old, _ = _normalise_service(
            db, entry, line, existing_maps[DailyCostServiceLine], snapshots, budgets,
            entry_usd_fx=entry_usd_fx, extra_rates=extra_rates,
        )
        stage(services, line, fields, old)
    services = _club_duplicate_service_fields(services)
    _reject_duplicate_service_sub_activity(services)
    for line in payload.consumables:
        line = preserving_input(line, DailyCostConsumableLine)
        fields, old, _ = _normalise_catalogue_line(
            db, entry, line, CONSUMABLE_KIND_MODEL[line.item_kind][0], line.item_kind, line.item_id,
            existing_maps[DailyCostConsumableLine], snapshots, budgets, tangible=False,
            entry_usd_fx=entry_usd_fx, extra_rates=extra_rates, capture_snapshot=worksheets.persist,
        )
        stage(consumables, line, fields, old)
    for line in payload.tangibles:
        line = preserving_input(line, DailyCostTangibleLine)
        fields, old, _ = _normalise_catalogue_line(
            db, entry, line, Tangible, "tangible", line.tangible_id,
            existing_maps[DailyCostTangibleLine], snapshots, budgets, tangible=True,
            entry_usd_fx=entry_usd_fx, extra_rates=extra_rates, capture_snapshot=worksheets.persist,
        )
        stage(tangibles, line, fields, old)
    for line in payload.other_expenses:
        line = preserving_input(line, DailyCostOtherExpenseLine)
        fields, old, _ = _normalise_other_expense(
            db, entry, line, existing_maps[DailyCostOtherExpenseLine],
            entry_usd_fx=entry_usd_fx, extra_rates=extra_rates,
        )
        stage(other_expenses, line, fields, old)

    if any(len(group) > DAILY_COST_MAX_LINES for group in (services, consumables, tangibles, other_expenses)):
        raise HTTPException(status_code=422, detail=f"A daily sheet can hold at most {DAILY_COST_MAX_LINES} lines per cost group.")

    # Assign monotonic depth_entry_seq so the actual depth for (date, well, section)
    # strictly equals the LAST depth value entered in the daily cost register.
    next_seq = _max_depth_seq_for_well_date(db, entry.organization_id, entry.well_id, entry.cost_date)
    to_sequence: list[tuple[tuple[int, int, int], dict[str, Any]]] = []
    for pos, line, old, fields in staged:
        same_existing = (
            old is not None
            and old.actual_depth_input == fields["actual_depth_input"]
            and old.actual_depth_unit == fields["actual_depth_unit"]
            and old.hole_section_id == fields["hole_section_id"]
            and line.depth_seq is None
            and int(old.depth_entry_seq or 0) > 0
        )
        if same_existing:
            fields["depth_entry_seq"] = int(old.depth_entry_seq)
        else:
            sort_key = (0, int(line.depth_seq), pos) if line.depth_seq is not None else (1, pos, pos)
            to_sequence.append((sort_key, fields))
    to_sequence.sort(key=lambda item: item[0])
    for _, fields in to_sequence:
        next_seq += 1
        fields["depth_entry_seq"] = next_seq

    return services, consumables, tangibles, other_expenses, extra_rates, entry_usd_fx


def _sum_group(lines: Sequence[Any]) -> Decimal:
    return _money(sum((Decimal(row.standard_amount) for row in lines), Decimal("0")))


def _sum_group_usd(lines: Sequence[Any]) -> Decimal:
    return _money(sum((Decimal(row.usd_amount) for row in lines), Decimal("0")))


def _sum_classification(lines: Iterable[Any], classification: str) -> Decimal:
    return _money(sum((Decimal(row.standard_amount) for row in lines if row.classification == classification), Decimal("0")))


def _sum_classification_usd(lines: Iterable[Any], classification: str) -> Decimal:
    return _money(sum((Decimal(row.usd_amount) for row in lines if row.classification == classification), Decimal("0")))


def _line_snapshot_for_audit(fields: dict[str, Any]) -> tuple[Decimal | None, str, str]:
    value = fields.pop("_override_audit", None)
    if value is None:
        return None, "", ""
    old_rate, new_rate, reason, currency, label = value
    # Kept in the transient dictionary only for the same-transaction audit below.
    fields["_override_audit_data"] = value
    return new_rate, reason, label


def _line_fields_for(model: type[Any], fields: dict[str, Any]) -> dict[str, Any]:
    """Keys of a priced-line dict the target ORM model actually maps.

    ``_base_fields()`` always carries ``unplanned_section_id``, but only service
    and consumable lines map that column; constructing a tangible or
    other-expense line with it raises ``TypeError`` (preview → 500, save → 422).
    Filtering at the two construction sites keeps any future field/model drift
    from surfacing as an opaque error.
    """
    return {
        key: value for key, value in fields.items()
        if not key.startswith("_") and hasattr(model, key)
    }


def _persist_group(entry: DailyCostEntry, model: type[Any], fields_group: list[dict[str, Any]]) -> tuple[list[Any], list[tuple[Any, Any]]]:
    existing = {row.id: row for row in getattr(entry, LINE_RELATIONSHIP[model])}
    persisted: list[Any] = []
    overrides: list[tuple[Any, Any]] = []
    for fields in fields_group:
        clean = _line_fields_for(model, fields)
        row_id = clean["id"]
        row = existing.get(row_id)
        audit_change = fields.get("_override_audit")
        audit_changes = fields.get("_override_audits", [])
        if row is None:
            row = model(**clean)
        else:
            for key, value in clean.items():
                if key not in ("id", "created_at"):
                    setattr(row, key, value)
        persisted.append(row)
        if audit_change:
            overrides.append((row, audit_change))
        overrides.extend((row, change) for change in audit_changes)
    setattr(entry, LINE_RELATIONSHIP[model], persisted)
    return persisted, overrides


def _upsert_lines(
    db: Session,
    entry: DailyCostEntry,
    services: list[dict[str, Any]],
    consumables: list[dict[str, Any]],
    tangibles: list[dict[str, Any]],
    other_expenses: list[dict[str, Any]],
    *,
    extra_rates: dict[str, Decimal] | None = None,
    entry_usd_fx: Decimal = Decimal("1"),
    user: User,
    request: Request | None,
) -> None:
    if extra_rates:
        by_code = {row.currency_code.upper(): row for row in entry.baseline.exchange_rates}
        next_sort = max((row.sort_order for row in entry.baseline.exchange_rates), default=-1) + 1
        for code, rate_val in sorted(extra_rates.items()):
            existing_rate = by_code.get(code.upper())
            if existing_rate is None:
                entry.baseline.exchange_rates.append(
                    DailyCostBaselineExchangeRate(
                        id=uid(),
                        organization_id=entry.organization_id,
                        currency_code=code.upper(),
                        rate=_fx(rate_val),
                        sort_order=next_sort,
                    )
                )
                next_sort += 1
    _, service_overrides = _persist_group(entry, DailyCostServiceLine, services)
    _, consumable_overrides = _persist_group(entry, DailyCostConsumableLine, consumables)
    _, tangible_overrides = _persist_group(entry, DailyCostTangibleLine, tangibles)
    _, other_overrides = _persist_group(entry, DailyCostOtherExpenseLine, other_expenses)
    _flush(db, operation="saving daily cost lines")
    all_lines = [*entry.service_lines, *entry.consumable_lines, *entry.tangible_lines, *entry.other_expense_lines]
    entry.usd_exchange_rate = _fx(entry_usd_fx)
    entry.services_total = _sum_group(entry.service_lines)
    entry.consumables_total = _sum_group(entry.consumable_lines)
    entry.tangibles_total = _sum_group(entry.tangible_lines)
    # Other expenses are totalled on their own so the AFE reconciliation can show
    # the deduction, then they join the day's actual cost like any other group.
    entry.other_expenses_total = _sum_group(entry.other_expense_lines)
    # Highlighted sub-totals: the same cost already sits in services_total and
    # consumables_total, so these only say how much of it is unplanned.
    entry.unplanned_services_total = _sum_group([row for row in entry.service_lines if row.unplanned_section_id])
    entry.unplanned_consumables_total = _sum_group([row for row in entry.consumable_lines if row.unplanned_section_id])
    entry.total_cost = _money(
        entry.services_total + entry.consumables_total + entry.tangibles_total + entry.other_expenses_total
    )
    entry.upa_total = _sum_classification(all_lines, "UPA")
    entry.npt_total = _sum_classification(all_lines, "NPT")
    entry.services_total_usd = _sum_group_usd(entry.service_lines)
    entry.consumables_total_usd = _sum_group_usd(entry.consumable_lines)
    entry.tangibles_total_usd = _sum_group_usd(entry.tangible_lines)
    entry.other_expenses_total_usd = _sum_group_usd(entry.other_expense_lines)
    entry.total_cost_usd = _money(
        entry.services_total_usd + entry.consumables_total_usd + entry.tangibles_total_usd + entry.other_expenses_total_usd
    )
    entry.upa_total_usd = _sum_classification_usd(all_lines, "UPA")
    entry.npt_total_usd = _sum_classification_usd(all_lines, "NPT")
    entry.updated_by = _actor_name(user)
    entry.updated_at = _now()
    for line, change in [*service_overrides, *consumable_overrides, *tangible_overrides, *other_overrides]:
        old_rate, new_rate, reason, currency, label = change
        if new_rate is None:
            action = "rate_override_removed"
            summary = f"Removed daily override for {label}; prior rate {old_rate} {currency}; reason on prior entry: {reason}"
        else:
            action = "rate_override"
            old_text = f" (previously {old_rate} {currency})" if old_rate is not None else ""
            summary = f"Daily unit-rate override for {label}: {new_rate} {currency}{old_text}. Reason: {reason}"
        _audit(
            db, user=user, action=action, entity_type="daily_cost_line", entity_id=line.id,
            label=entry.daily_cost_code, summary=summary, request=request,
        )


def _budget_label_map(baseline: DailyCostBaseline) -> dict[str, DailyCostBaselineBudgetLine]:
    labels: dict[str, DailyCostBaselineBudgetLine] = {}
    for row in baseline.budget_lines:
        key = f"{row.budget_kind}:{row.item_key}"
        labels.setdefault(key, row)
    return labels


def _line_budget_name(line: Any, labels: dict[str, DailyCostBaselineBudgetLine]) -> str:
    budget = labels.get(line.budget_key)
    if budget:
        return budget.item_name_snapshot
    if isinstance(line, DailyCostServiceLine):
        return _label(line.service_code_snapshot, line.service_name_snapshot)
    if isinstance(line, DailyCostConsumableLine):
        return _label(line.item_code_snapshot, line.item_name_snapshot)
    if isinstance(line, DailyCostOtherExpenseLine):
        # No allowance to match: the AFE total is reduced by this amount instead.
        return f"Other expenses — {line.expense_type_label}"
    return _label(line.tangible_code_snapshot, line.tangible_name_snapshot)


def _daily_line_common(line: Any, labels: dict[str, DailyCostBaselineBudgetLine]) -> dict[str, Any]:
    return {
        "id": line.id,
        "unplanned_section_id": getattr(line, "unplanned_section_id", None),
        "activity_id": line.activity_id,
        "activity_code": line.activity_code_snapshot,
        "activity_name": line.activity_name_snapshot,
        "hole_section_id": line.hole_section_id,
        "section_code": line.section_code_snapshot,
        "section_name": line.section_name_snapshot,
        "phase_id": line.phase_id,
        "phase_code": line.phase_code_snapshot,
        "phase_name": line.phase_name_snapshot,
        "sub_activity_id": line.sub_activity_id,
        "sub_activity_code": line.sub_activity_code_snapshot,
        "sub_activity_name": line.sub_activity_name_snapshot,
        "sub_activity_party": line.sub_activity_party_snapshot,
        "sub_activity_remarks": line.sub_activity.description if line.sub_activity else "",
        "classification": line.classification,
        "vendor_id": line.vendor_id,
        "vendor_code": line.vendor_code_snapshot,
        "vendor_name": line.vendor_name_snapshot,
        "party_name": line.party_name,
        "quantity": Decimal(line.quantity),
        "quantity_unit": line.quantity_unit,
        "captured_rate": Decimal(line.captured_rate),
        "override_rate": Decimal(line.override_rate) if line.override_rate is not None else None,
        "effective_rate": Decimal(line.override_rate) if line.override_rate is not None else Decimal(line.captured_rate),
        "currency": line.currency,
        "exchange_rate": Decimal(line.exchange_rate),
        "amount": Decimal(line.amount),
        "standard_amount": Decimal(line.standard_amount),
        "usd_exchange_rate": Decimal(line.usd_exchange_rate),
        "usd_amount": Decimal(line.usd_amount),
        "actual_depth": Decimal(line.actual_depth) if line.actual_depth is not None else None,
        "actual_depth_entered": Decimal(line.actual_depth_input) if line.actual_depth_input is not None else None,
        "actual_depth_unit": normalize_depth_unit(line.actual_depth_unit),
        "depth_seq": int(line.depth_entry_seq or 0),
        "rate_source": line.rate_source,
        "rate_revision_number": line.rate_revision_number,
        "rate_effective_date": line.rate_effective_date,
        "baseline_budget_line_id": line.baseline_budget_line_id,
        "budget_key": line.budget_key,
        "budget_name": _line_budget_name(line, labels),
        "override_reason": line.override_reason,
        "remarks": line.remarks,
        "worksheet_id": getattr(line, "worksheet_id", None),
        "section_instance_id": getattr(line, "section_instance_id", None),
        "supplemental_rate_snapshot_id": getattr(line, "supplemental_rate_snapshot_id", None),
    }


def _line_out(line: Any, labels: dict[str, DailyCostBaselineBudgetLine]) -> Any:
    """Map one line onto its API output shape.

    Saved rows and transient preview rows are instances of the same models, so the
    sheet and the unsaved preview are described by exactly the same fields.
    """
    common = _daily_line_common(line, labels)
    if isinstance(line, DailyCostServiceLine):
        component_rows = list(line.rate_items or [])
        if not component_rows:
            # Older rows predate component persistence; expose their scalar rate
            # as one component without rewriting the historical ledger row.
            component_rows = [None]
        rate_items = []
        for item in component_rows:
            if item is None:
                rate_items.append(DailyCostServiceRateItemOut(
                    baseline_service_rate_id=line.baseline_service_rate_id,
                    charge_category=line.charge_category, charging_basis=line.charging_basis,
                    quantity=line.quantity, quantity_unit=line.quantity_unit,
                    captured_rate=line.captured_rate, override_rate=line.override_rate,
                    currency=line.currency, exchange_rate=line.exchange_rate, amount=line.amount,
                    standard_amount=line.standard_amount, usd_exchange_rate=line.usd_exchange_rate,
                    usd_amount=line.usd_amount, rate_source=line.rate_source, budget_key=line.budget_key,
                    budget_name=_line_budget_name(line, labels), override_reason=line.override_reason,
                ))
            else:
                rate_items.append(DailyCostServiceRateItemOut(
                    baseline_service_rate_id=item.baseline_service_rate_id,
                    charge_category=item.charge_category, charging_basis=item.charging_basis,
                    quantity=item.quantity, quantity_unit=item.quantity_unit,
                    captured_rate=item.captured_rate, override_rate=item.override_rate,
                    currency=item.currency, exchange_rate=item.exchange_rate, amount=item.amount,
                    standard_amount=item.standard_amount, usd_exchange_rate=item.usd_exchange_rate,
                    usd_amount=item.usd_amount, rate_source=item.rate_source, budget_key=item.budget_key,
                    budget_name=labels.get(item.budget_key).item_name_snapshot if labels.get(item.budget_key) else _label(line.service_code_snapshot, line.service_name_snapshot),
                    override_reason=item.override_reason,
                ))
        return DailyCostServiceLineOut(
            **common, cost_items=[{"description": item.description, "amount": item.amount} for item in line.cost_items],
            rate_items=rate_items, service_id=line.service_id, service_code=line.service_code_snapshot,
            service_name=line.service_name_snapshot, service_group=line.service_group_snapshot,
            charging_basis=line.charging_basis, charge_category=line.charge_category,
            baseline_service_rate_id=line.baseline_service_rate_id,
        )
    if isinstance(line, DailyCostConsumableLine):
        return DailyCostConsumableLineOut(
            **common, category=line.category, item_kind=line.item_kind, item_id=line.item_id,
            item_code=line.item_code_snapshot, item_name=line.item_name_snapshot, uom=line.uom,
            catalogue_rate_snapshot_id=line.catalogue_rate_snapshot_id,
        )
    if isinstance(line, DailyCostOtherExpenseLine):
        return DailyCostOtherExpenseLineOut(
            **common, expense_type=line.expense_type, expense_type_label=line.expense_type_label,
            expense_description=line.expense_description,
        )
    return DailyCostTangibleLineOut(
        **common, tangible_id=line.tangible_id, tangible_code=line.tangible_code_snapshot,
        tangible_name=line.tangible_name_snapshot, uom=line.uom,
        catalogue_rate_snapshot_id=line.catalogue_rate_snapshot_id,
    )


def _line_outputs(entry: DailyCostEntry) -> tuple[
    list[DailyCostServiceLineOut], list[DailyCostConsumableLineOut],
    list[DailyCostTangibleLineOut], list[DailyCostOtherExpenseLineOut],
]:
    labels = _budget_label_map(entry.baseline)
    return (
        [_line_out(row, labels) for row in entry.service_lines],
        [_line_out(row, labels) for row in entry.consumable_lines],
        [_line_out(row, labels) for row in entry.tangible_lines],
        [_line_out(row, labels) for row in entry.other_expense_lines],
    )


def resolve_actual_depths(
    db: Session,
    organization_id: str,
    *,
    well_ids: Sequence[str] | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    exclude_entry_id: str | None = None,
    preview_entry: tuple[str, date, str, Sequence[Any]] | None = None,
) -> tuple[
    dict[tuple[str, date, str | None], DailyCostSectionDepthOut],
    dict[tuple[str, date], DailyCostSectionDepthOut],
    dict[tuple[str, str | None], DailyCostSectionDepthOut],
]:
    """Resolve standardized meter actual depths from the daily cost register.

    Rule:
      * Every entered depth is stored standardized in metres (``feet × 0.3048``, the exact international foot).
      * For a selected date, selected well, and selected section, actual depth
        always takes the **last depth value entered** ordered by ``depth_entry_seq``
        (with ``sort_order`` / ``id`` tie-breaking).
      * Across multiple dates on a well/section, the latest date's last-entered
        depth governs cumulative section progress.
    """
    branches = []
    for group_idx, (model, _group) in enumerate(LINE_MODELS):
        stmt = (
            select(
                DailyCostEntry.well_id.label("well_id"),
                DailyCostEntry.cost_date.label("cost_date"),
                DailyCostEntry.daily_cost_code.label("daily_cost_code"),
                model.hole_section_id.label("hole_section_id"),
                model.section_code_snapshot.label("section_code"),
                model.section_name_snapshot.label("section_name"),
                model.actual_depth.label("actual_depth"),
                model.actual_depth_input.label("actual_depth_input"),
                model.actual_depth_unit.label("actual_depth_unit"),
                model.depth_entry_seq.label("depth_entry_seq"),
                literal(group_idx).label("group_idx"),
                model.sort_order.label("sort_order"),
                model.id.label("line_id"),
            )
            .join(DailyCostEntry, model.entry_id == DailyCostEntry.id)
            .where(
                model.organization_id == organization_id,
                DailyCostEntry.organization_id == organization_id,
                DailyCostEntry.is_deleted.is_(False),
                model.actual_depth.is_not(None),
            )
        )
        if well_ids is not None:
            if not well_ids:
                return {}, {}, {}
            stmt = stmt.where(DailyCostEntry.well_id.in_(list(well_ids)))
        if date_from is not None:
            stmt = stmt.where(DailyCostEntry.cost_date >= date_from)
        if date_to is not None:
            stmt = stmt.where(DailyCostEntry.cost_date <= date_to)
        if exclude_entry_id is not None:
            stmt = stmt.where(DailyCostEntry.id != exclude_entry_id)
        branches.append(stmt)

    combined = union_all(*branches).subquery()
    ordered_rows: list[tuple[str, date, str, str | None, str, str, Decimal, Decimal | None, str, int, int, int, str]] = [
        (
            str(r.well_id),
            r.cost_date,
            str(r.daily_cost_code or ""),
            str(r.hole_section_id) if r.hole_section_id else None,
            str(r.section_code or ""),
            str(r.section_name or ""),
            Decimal(r.actual_depth),
            Decimal(r.actual_depth_input) if r.actual_depth_input is not None else None,
            normalize_depth_unit(r.actual_depth_unit),
            int(r.depth_entry_seq or 0),
            int(r.group_idx or 0),
            int(r.sort_order or 0),
            str(r.line_id or ""),
        )
        for r in db.execute(select(combined)).all()
    ]

    if preview_entry is not None:
        p_well_id, p_cost_date, p_code, p_lines = preview_entry
        for idx, p_line in enumerate(p_lines):
            if getattr(p_line, "actual_depth", None) is not None:
                ordered_rows.append(
                    (
                        p_well_id,
                        p_cost_date,
                        p_code,
                        p_line.hole_section_id,
                        p_line.section_code_snapshot or "",
                        p_line.section_name_snapshot or "",
                        Decimal(p_line.actual_depth),
                        Decimal(p_line.actual_depth_input) if p_line.actual_depth_input is not None else None,
                        normalize_depth_unit(p_line.actual_depth_unit),
                        int(p_line.depth_entry_seq or 0),
                        99,
                        idx,
                        str(p_line.id or ""),
                    )
                )

    ordered_rows.sort(key=lambda item: (item[0], item[1], item[9], item[10], item[11], item[12]))

    by_well_date_section: dict[tuple[str, date, str | None], DailyCostSectionDepthOut] = {}
    by_well_date: dict[tuple[str, date], DailyCostSectionDepthOut] = {}
    by_well_section: dict[tuple[str, str | None], DailyCostSectionDepthOut] = {}
    for (
        w_id,
        c_date,
        dc_code,
        sec_id,
        sec_code,
        sec_name,
        act_depth,
        ent_depth,
        ent_unit,
        _seq,
        _gidx,
        _sord,
        _lid,
    ) in ordered_rows:
        out = DailyCostSectionDepthOut(
            hole_section_id=sec_id,
            section_code=sec_code,
            section_name=sec_name,
            actual_depth=_money(act_depth),
            depth_unit="m",
            entered_depth=_money(ent_depth) if ent_depth is not None else None,
            entered_unit=ent_unit,
            daily_cost_code=dc_code,
        )
        by_well_date_section[(w_id, c_date, sec_id)] = out
        by_well_date[(w_id, c_date)] = out
        by_well_section[(w_id, sec_id)] = out
    return by_well_date_section, by_well_date, by_well_section


def _recon_fact_to_union_row(fact: Any) -> dict[str, Any]:
    return {
        "cost_group": fact.cost_group,
        "item_code": fact.item_code or "",
        "item_name": fact.item_name or "",
        "cost_date": fact.cost_date,
        "entry_status": "submitted" if fact.status == "finalized" else "draft",
        "section_code": fact.section_code or "",
        "section_name": fact.section_name or "",
        "phase_code": fact.phase_code or "",
        "phase_name": fact.phase_name or "",
        "activity_code": fact.activity_code or "",
        "activity_name": fact.activity_name or "",
        "sub_activity_code": fact.sub_activity_code or "",
        "sub_activity_name": fact.sub_activity_name or "",
        "sub_activity_party": fact.party_name or fact.vendor_name or "",
        "vendor_code": fact.vendor_code or "",
        "vendor_name": fact.vendor_name or "",
        "party_name": fact.party_name or fact.vendor_name or "",
        "classification": fact.classification or "Planned",
        "service_group": fact.service_group or "",
        "rate_source": "cost_reconciliation",
        "currency": fact.standard_currency,
        "exchange_rate": Decimal("1.000"),
        "budget_key": fact.budget_key,
        "quantity": Decimal("0.000"),
        "amount": fact.delta_standard,
        "standard_amount": fact.delta_standard,
    }


def _entry_out(
    entry: DailyCostEntry,
    *,
    day_depth: DailyCostSectionDepthOut | None = None,
    section_depths: list[DailyCostSectionDepthOut] | None = None,
    cumulative_cost: Decimal | None = None,
    cumulative_raw_cost: Decimal | None = None,
    reconciliation_adjustment: Decimal = Decimal("0"),
    reconciliation_adjustment_usd: Decimal = Decimal("0"),
    has_cost_reconciliation: bool = False,
    has_any_reconciliation: bool = False,
) -> DailyCostEntryOut:
    raw_total = Decimal(entry.total_cost)
    raw_total_usd = Decimal(entry.total_cost_usd)
    adj_std = _money(reconciliation_adjustment)
    adj_usd = _money(reconciliation_adjustment_usd)
    cum_val = _money(cumulative_cost if cumulative_cost is not None else Decimal("0"))
    cum_raw = _money(cumulative_raw_cost if cumulative_raw_cost is not None else cum_val)
    return DailyCostEntryOut(
        id=entry.id,
        unplanned_services_total=entry.unplanned_services_total or Decimal("0"),
        unplanned_consumables_total=entry.unplanned_consumables_total or Decimal("0"),
        daily_cost_code=entry.daily_cost_code,
        rig_id=entry.rig_id,
        rig_code=entry.rig_code_snapshot,
        rig_name=entry.rig_name_snapshot,
        well_id=entry.well_id,
        well_code=entry.well_code_snapshot,
        well_name=entry.well_name_snapshot,
        afe_id=entry.afe_id,
        afe_code=entry.afe_code_snapshot,
        afe_name=entry.afe_name_snapshot,
        afe_status=entry.afe_status_at_create,
        cost_date=entry.cost_date,
        standard_currency=entry.standard_currency,
        remarks=entry.remarks,
        lead_lag_kind=entry.lead_lag_kind or "",
        lead_lag_days=Decimal(entry.lead_lag_days) if entry.lead_lag_days is not None else None,
        status=entry.status,
        submitted_at=entry.submitted_at,
        submitted_by=entry.submitted_by,
        status_remarks=entry.status_remarks,
        services_count=len(entry.service_lines),
        consumables_count=len(entry.consumable_lines),
        tangibles_count=len(entry.tangible_lines),
        other_expenses_count=len(entry.other_expense_lines),
        services_total=Decimal(entry.services_total),
        consumables_total=Decimal(entry.consumables_total),
        tangibles_total=Decimal(entry.tangibles_total),
        other_expenses_total=Decimal(entry.other_expenses_total),
        total_cost=raw_total,
        upa_total=Decimal(entry.upa_total),
        npt_total=Decimal(entry.npt_total),
        usd_exchange_rate=Decimal(entry.usd_exchange_rate),
        services_total_usd=Decimal(entry.services_total_usd),
        consumables_total_usd=Decimal(entry.consumables_total_usd),
        tangibles_total_usd=Decimal(entry.tangibles_total_usd),
        other_expenses_total_usd=Decimal(entry.other_expenses_total_usd),
        total_cost_usd=raw_total_usd,
        upa_total_usd=Decimal(entry.upa_total_usd),
        npt_total_usd=Decimal(entry.npt_total_usd),
        actual_depth=day_depth.actual_depth if day_depth is not None else None,
        depth_unit="m",
        path_id=getattr(entry, "path_id", None),
        section_depths=section_depths or [],
        rate_baseline_locked_at=entry.rate_baseline.locked_at,
        budget_baseline_locked_at=entry.baseline.locked_at,
        warning_count=entry.warning_count,
        # Filled by the register listing, which knows the running well/AFE total
        # through each sheet date. A single-sheet response leaves it unknown.
        cumulative_cost=cum_val,
        cumulative_raw_cost=cum_raw,
        reconciliation_adjustment=adj_std,
        reconciliation_adjustment_usd=adj_usd,
        reconciled_total_cost=_money(raw_total + adj_std),
        reconciled_total_cost_usd=_money(raw_total_usd + adj_usd),
        has_cost_reconciliation=has_cost_reconciliation or (adj_std != 0),
        has_any_reconciliation=has_any_reconciliation or has_cost_reconciliation or (adj_std != 0) or (cum_val != cum_raw),
        is_deleted=entry.is_deleted,
        deleted_at=entry.deleted_at,
        created_by=entry.created_by,
        updated_by=entry.updated_by,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


def _club_scoped_service_rows(lines: list[DailyCostBudgetComparison]) -> list[DailyCostBudgetComparison]:
    """Print one service row per (section, phase) however many allowances it owns.

    A Day Rate service configured once for the whole well is priced on several
    sections, so it owns one locked allowance per section and phase. The report
    prints that service once for each section, phase, activity and sub-activity,
    with the scope totals clubbed. Rows carry no scope keep their own key, and
    the section and phase are part of the club key, so a service used twice in
    the same scope is summed rather than printed twice.
    """

    clubbed: dict[tuple[str, str, str, str], DailyCostBudgetComparison] = {}
    order: list[tuple[str, str, str, str]] = []
    result: list[DailyCostBudgetComparison] = []
    for row in lines:
        # Only locked allowances are clubbed: an unbudgeted actual has no scope
        # of its own and keeps the key that names it.
        if row.cost_group != "Services" or not row.is_planned:
            result.append(row)
            continue
        key = (row.item_code, row.hole_section_id or "", row.phase_id or "", row.service_group or "")
        current = clubbed.get(key)
        if current is None:
            clubbed[key] = row.model_copy(deep=True)
            order.append(key)
            continue
        current.planned = _money(Decimal(current.planned) + Decimal(row.planned))
        current.actual_to_date = _money(Decimal(current.actual_to_date) + Decimal(row.actual_to_date))
        current.actual_prior = _money(Decimal(current.actual_prior) + Decimal(row.actual_prior))
        current.actual_today = _money(Decimal(current.actual_today) + Decimal(row.actual_today))
        current.actual_planned = _money(Decimal(current.actual_planned) + Decimal(row.actual_planned))
        current.actual_upa = _money(Decimal(current.actual_upa) + Decimal(row.actual_upa))
        current.actual_npt = _money(Decimal(current.actual_npt) + Decimal(row.actual_npt))
        current.balance = _money(Decimal(current.balance) + Decimal(row.balance))
        current.is_planned = current.is_planned or row.is_planned
        if current.is_cost_reconciled or row.is_cost_reconciled:
            cur_raw = (
                Decimal(current.raw_actual_to_date)
                if current.raw_actual_to_date is not None
                else Decimal(current.actual_to_date) - Decimal(row.actual_to_date)
            )
            row_raw = Decimal(row.raw_actual_to_date) if row.raw_actual_to_date is not None else Decimal(row.actual_to_date)
            current.raw_actual_to_date = _money(cur_raw + row_raw)
            cur_raw_t = (
                Decimal(current.raw_actual_today)
                if current.raw_actual_today is not None
                else Decimal(current.actual_today) - Decimal(row.actual_today)
            )
            row_raw_t = Decimal(row.raw_actual_today) if row.raw_actual_today is not None else Decimal(row.actual_today)
            current.raw_actual_today = _money(cur_raw_t + row_raw_t)
            current.is_cost_reconciled = True
            current.cost_reconciliation_adjustment = _money(
                Decimal(current.cost_reconciliation_adjustment) + Decimal(row.cost_reconciliation_adjustment)
            )
            modes = {m for m in (current.cost_reconciliation_mode, row.cost_reconciliation_mode) if m}
            current.cost_reconciliation_mode = next(iter(modes)) if len(modes) == 1 else "mixed"
        current.club_count += 1
    for key in order:
        row = clubbed[key]
        if row.club_count:
            row.budget_key = f"{row.budget_key}~club"
            row.item_name = f"{row.item_name} · {_scope_text(row.section_label, row.phase_label)}"
        result.append(row)
    return result


def _scope_text(section_label: str, phase_label: str) -> str:
    """``Surface · Drilling`` for a clubbed scope row, using printed labels."""

    parts = [_label_name(section_label), _label_name(phase_label)]
    return " · ".join(part for part in parts if part) or "Whole well"


def _label_name(value: str) -> str:
    parts = [part.strip() for part in (value or "").split(" · ") if part.strip()]
    return parts[1] if len(parts) > 1 else (parts[0] if parts else "")


def _service_report_groups(
    db: Session,
    organization_id: str,
    lines: Iterable[DailyCostBaselineBudgetLine],
    service_rates: Iterable[DailyCostBaselineServiceRate] = (),
) -> dict[str, str]:
    """Reporting group printed for each locked service allowance, keyed by budget key.

    The Daily Cost report lists a service under the reporting group configured for
    it in Master Data, exactly as the AFE estimate print does, so a group assigned
    (or corrected) after the AFE was locked—or after the AFE estimate was saved
    again with fresh line IDs—still places the service under the right heading
    instead of leaving it in the default or unclassified bucket. The group
    snapshotted with the locked allowance stays the fallback for a service that no
    longer resolves to a Master Data row.

    Only Services allowances need this: consumables, drill bits and tangibles have
    no reporting group.
    """
    service_lines = [line for line in lines if line.cost_group == "Services"]
    if not service_lines:
        return {}
    source_ids = {line.source_afe_line_id for line in service_lines if line.source_afe_line_id}
    rate_service_by_source = {
        rate.source_afe_line_id: rate.service_id
        for rate in service_rates
        if rate.source_afe_line_id and rate.service_id
    }
    codes = {
        line.item_code_snapshot.strip().upper()
        for line in service_lines
        if line.item_code_snapshot and line.item_code_snapshot.strip()
    }
    names = {
        line.item_name_snapshot.strip().lower()
        for line in service_lines
        if line.item_name_snapshot and line.item_name_snapshot.strip()
    }
    live_by_line: dict[str, str] = {}
    if source_ids:
        live_by_line = {
            str(row[0]): str(row[1] or "")
            for row in db.execute(
                select(AfeServiceLine.id, Service.service_group)
                .join(Service, Service.id == AfeServiceLine.service_id)
                .where(
                    AfeServiceLine.organization_id == organization_id,
                    AfeServiceLine.id.in_(source_ids),
                )
            ).all()
        }
    live_by_service_id: dict[str, str] = {}
    rate_service_ids = set(rate_service_by_source.values())
    if rate_service_ids:
        live_by_service_id = {
            str(row[0]): str(row[1] or "")
            for row in db.execute(
                select(Service.id, Service.service_group).where(
                    Service.organization_id == organization_id,
                    Service.id.in_(rate_service_ids),
                )
            ).all()
        }
    live_by_code: dict[str, str] = {}
    live_by_name: dict[str, str] = {}
    if codes or names:
        match_clauses = []
        if codes:
            match_clauses.append(func.upper(Service.service_code).in_(codes))
        if names:
            match_clauses.append(func.lower(Service.service_name).in_(names))
        for svc_code, svc_name, svc_group in db.execute(
            select(Service.service_code, Service.service_name, Service.service_group)
            .where(
                Service.organization_id == organization_id,
                or_(*match_clauses),
            )
            .order_by(Service.is_deleted.asc())
        ).all():
            resolved = str(svc_group or "")
            if not resolved:
                continue
            if svc_code:
                live_by_code.setdefault(str(svc_code).strip().upper(), resolved)
            if svc_name:
                live_by_name.setdefault(str(svc_name).strip().lower(), resolved)
    groups: dict[str, str] = {}
    for line in service_lines:
        rate_service_id = rate_service_by_source.get(line.source_afe_line_id, "")
        code_key = (line.item_code_snapshot or "").strip().upper()
        name_key = (line.item_name_snapshot or "").strip().lower()
        group = (
            live_by_line.get(line.source_afe_line_id, "")
            or live_by_service_id.get(rate_service_id, "")
            or live_by_code.get(code_key, "")
            or live_by_name.get(name_key, "")
            or line.service_group
        )
        if group:
            groups[f"{line.budget_kind}:{line.item_key}"] = group
    return groups


def _live_unplanned_service_groups(
    db: Session, organization_id: str, budget_keys: Iterable[str],
) -> dict[str, str]:
    """Live Master Data service groups for unbudgeted ``unplanned:service:<id>`` keys."""
    prefix = "unplanned:service:"
    service_ids = {
        key[len(prefix):]
        for key in budget_keys
        if key.startswith(prefix) and key[len(prefix):]
    }
    if not service_ids:
        return {}
    return {
        f"{prefix}{row[0]}": str(row[1] or "")
        for row in db.execute(
            select(Service.id, Service.service_group).where(
                Service.organization_id == organization_id,
                Service.id.in_(service_ids),
            )
        ).all()
        if row[1]
    }


@dataclass
class _ResolvedMudReconciliation:
    available: bool
    currency: str
    reconciliation: Any
    actual_mud_chemicals: Decimal
    reconciled_mud_cost: Decimal
    unreconciled_actual_cost: Decimal
    comparison_mud_cost: Decimal
    adjustment: Decimal
    adjustment_usd: Decimal
    reconciled_section_keys: set[tuple[str, str]]
    day_reconciled_cost: dict[date, Decimal]
    day_covered_raw_cost: dict[date, Decimal]
    day_adjustment: dict[date, Decimal]
    day_adjustment_usd: dict[date, Decimal]
    afe_reconciled_mud: dict[str, Decimal]
    afe_day_reconciled_mud: dict[tuple[str, date], Decimal]
    afe_covered_raw_mud: dict[str, Decimal]
    afe_adjustment: dict[str, Decimal]
    factor_mud_rows: list[dict[str, Any]]
    warnings: list[DailyCostWarnings]
    # Mud Chemicals recorded on unplanned sections. Already inside actual_mud_chemicals
    # (and so inside comparison_mud_cost); reported so it is visible, never reconciled.
    unplanned_mud_actual: Decimal = Decimal("0.00")


def _resolve_well_mud_reconciliation(
    db: Session,
    organization_id: str,
    well: Well,
    *,
    currency: str,
    date_from: date | None = None,
    date_to: date | None = None,
    include_draft: bool = True,
    scope: str | None = None,
    skip_if_no_mud_entries: bool = False,
) -> _ResolvedMudReconciliation:
    """Resolve section-scoped mud reconciliation and allocate across days & AFEs."""
    effective_to = date_to or date.today()
    normalized_scope = scope.lower() if scope and scope.lower() in ("drilling", "completion") else None
    empty = _ResolvedMudReconciliation(
        available=False,
        currency=currency,
        reconciliation=None,
        actual_mud_chemicals=Decimal("0.00"),
        reconciled_mud_cost=Decimal("0.00"),
        unreconciled_actual_cost=Decimal("0.00"),
        comparison_mud_cost=Decimal("0.00"),
        adjustment=Decimal("0.00"),
        adjustment_usd=Decimal("0.00"),
        reconciled_section_keys=set(),
        day_reconciled_cost={},
        day_covered_raw_cost={},
        day_adjustment={},
        day_adjustment_usd={},
        afe_reconciled_mud={},
        afe_day_reconciled_mud={},
        afe_covered_raw_mud={},
        afe_adjustment={},
        factor_mud_rows=[],
        warnings=[],
    )
    if skip_if_no_mud_entries:
        mud_exists_stmt = select(MudCostEntry.id).where(
            MudCostEntry.organization_id == organization_id,
            MudCostEntry.well_id == well.id,
            MudCostEntry.is_deleted.is_(False),
            MudCostEntry.entry_date <= effective_to,
        )
        if normalized_scope is not None:
            mud_exists_stmt = mud_exists_stmt.where(MudCostEntry.section_scope == normalized_scope)
        if db.scalar(mud_exists_stmt.limit(1)) is None:
            return empty

    raw_stmt = (
        select(
            DailyCostEntry.afe_id,
            Afe.configuration_scope,
            DailyCostEntry.cost_date,
            DailyCostEntry.usd_exchange_rate,
            DailyCostConsumableLine.hole_section_id,
            DailyCostConsumableLine.standard_amount,
            DailyCostConsumableLine.usd_amount,
            DailyCostConsumableLine.phase_code_snapshot,
            DailyCostConsumableLine.phase_name_snapshot,
            DailyCostConsumableLine.activity_code_snapshot,
            DailyCostConsumableLine.activity_name_snapshot,
            DailyCostConsumableLine.sub_activity_code_snapshot,
            DailyCostConsumableLine.sub_activity_name_snapshot,
            DailyCostConsumableLine.sub_activity_party_snapshot,
            DailyCostConsumableLine.vendor_code_snapshot,
            DailyCostConsumableLine.vendor_name_snapshot,
            DailyCostConsumableLine.party_name,
            DailyCostConsumableLine.unplanned_section_id,
        )
        .join(DailyCostEntry, DailyCostEntry.id == DailyCostConsumableLine.entry_id)
        .outerjoin(Afe, Afe.id == DailyCostEntry.afe_id)
        .where(
            DailyCostConsumableLine.organization_id == organization_id,
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.well_id == well.id,
            DailyCostEntry.is_deleted.is_(False),
            DailyCostConsumableLine.category == "Mud Chemicals",
            DailyCostEntry.standard_currency == currency,
            DailyCostEntry.cost_date <= effective_to,
        )
    )
    if date_from is not None:
        raw_stmt = raw_stmt.where(DailyCostEntry.cost_date >= date_from)
    if normalized_scope is not None:
        raw_stmt = raw_stmt.where(Afe.configuration_scope == normalized_scope)
    if not include_draft:
        raw_stmt = raw_stmt.where(DailyCostEntry.status == "submitted")

    raw_rows = db.execute(raw_stmt).all()
    actual_mud_chemicals = _money(sum((Decimal(r[5] or 0) for r in raw_rows), Decimal("0")))
    unplanned_mud_actual = _money(sum((Decimal(r[5] or 0) for r in raw_rows if r[17]), Decimal("0")))
    empty.actual_mud_chemicals = actual_mud_chemicals
    empty.comparison_mud_cost = actual_mud_chemicals
    empty.unplanned_mud_actual = unplanned_mud_actual

    warnings: list[DailyCostWarnings] = []
    try:
        reconciliation = mud_cost_service.reconcile_well(
            db,
            organization_id,
            well,
            date_from=date_from,
            date_to=effective_to,
            include_draft=include_draft,
            scope=normalized_scope,
        )
    except HTTPException as error:
        warnings.append(DailyCostWarnings(
            code="mud-reconciliation-unavailable",
            severity="warning",
            message=f"Mud cost reconciliation is unavailable: {error.detail}",
        ))
        empty.warnings = warnings
        return empty

    empty.reconciliation = reconciliation
    if reconciliation is None or reconciliation.currency != currency:
        empty.warnings = warnings
        return empty

    reconciled_sections = [row for row in reconciliation.sections if row.reconciled_cost is not None]
    if not reconciled_sections:
        empty.unreconciled_actual_cost = actual_mud_chemicals
        empty.warnings = warnings
        return empty

    reconciled_section_keys: set[tuple[str, str]] = {
        (str(row.section_scope), str(row.hole_section_id))
        for row in reconciled_sections
        if row.hole_section_id
    }
    section_id_to_key: dict[tuple[str, str], tuple[str, str]] = {
        (str(row.section_scope), str(row.section_id)): (str(row.section_scope), str(row.hole_section_id))
        for row in reconciled_sections
        if row.hole_section_id
    }

    covered_actual = sum((Decimal(row.actual_cost) for row in reconciled_sections), Decimal("0"))
    reconciled_mud_cost = _money(
        sum((Decimal(row.reconciled_cost) for row in reconciled_sections if row.reconciled_cost is not None), Decimal("0"))
    )
    unreconciled_actual = _money(max(actual_mud_chemicals - covered_actual, Decimal("0")))
    comparison_mud_cost = _money(reconciled_mud_cost + unreconciled_actual)
    adjustment = _money(comparison_mud_cost - actual_mud_chemicals)

    # FX lookup per date and fallback for the well so non-USD standard currencies
    # convert mud reconciliation adjustments into USD consistently.
    entry_fx_stmt = (
        select(
            DailyCostEntry.afe_id,
            Afe.configuration_scope,
            DailyCostEntry.cost_date,
            DailyCostEntry.usd_exchange_rate,
        )
        .outerjoin(Afe, Afe.id == DailyCostEntry.afe_id)
        .where(
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.well_id == well.id,
            DailyCostEntry.is_deleted.is_(False),
            DailyCostEntry.cost_date <= effective_to,
        )
    )
    if normalized_scope is not None:
        entry_fx_stmt = entry_fx_stmt.where(Afe.configuration_scope == normalized_scope)
    if not include_draft:
        entry_fx_stmt = entry_fx_stmt.where(DailyCostEntry.status == "submitted")
    entry_fx_rows = db.execute(entry_fx_stmt.order_by(DailyCostEntry.cost_date, DailyCostEntry.id)).all()

    fx_by_day: dict[date, Decimal] = {}
    afes_by_scope: dict[str, list[str]] = defaultdict(list)
    afe_by_scope_day: dict[tuple[str, date], str] = {}
    default_fx = Decimal("1") if currency.upper() == "USD" else Decimal("1")
    for afe_id, afe_scope, cost_date, usd_fx in entry_fx_rows:
        sc = str(afe_scope or "drilling").lower()
        aid = str(afe_id)
        if aid not in afes_by_scope[sc]:
            afes_by_scope[sc].append(aid)
        afe_by_scope_day[(sc, cost_date)] = aid
        rate_val = Decimal("1") if currency.upper() == "USD" else Decimal(usd_fx or 1)
        fx_by_day[cost_date] = rate_val
        default_fx = rate_val

    day_covered_raw_cost: dict[date, Decimal] = defaultdict(lambda: Decimal("0"))
    day_covered_raw_usd: dict[date, Decimal] = defaultdict(lambda: Decimal("0"))
    afe_covered_raw_mud: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    sec_afe_raw: dict[tuple[str, str], dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: Decimal("0")))
    sec_attr_weights: dict[tuple[str, str], dict[tuple[str, ...], Decimal]] = defaultdict(
        lambda: defaultdict(lambda: Decimal("0"))
    )

    for (
        afe_id, afe_scope, cost_date, _usd_fx, hole_sec_id, std_amt, usd_amt,
        ph_code, ph_name, act_code, act_name, sub_code, sub_name, sub_party, v_code, v_name, p_name,
        unplanned_sec_id,
    ) in raw_rows:
        # Unplanned-section mud is never reconciled into a planned section, even one
        # that shares its hole section (Phase C; plan §3.3).
        if not hole_sec_id or unplanned_sec_id:
            continue
        sec_key = (str(afe_scope or "drilling").lower(), str(hole_sec_id))
        if sec_key not in reconciled_section_keys:
            continue
        amt = Decimal(std_amt or 0)
        u_amt = Decimal(usd_amt or 0)
        day_covered_raw_cost[cost_date] += amt
        day_covered_raw_usd[cost_date] += u_amt
        afe_covered_raw_mud[str(afe_id)] += amt
        sec_afe_raw[sec_key][str(afe_id)] += amt
        attr_tuple = (
            str(ph_code or ""), str(ph_name or ""),
            str(act_code or ""), str(act_name or ""),
            str(sub_code or ""), str(sub_name or ""), str(sub_party or ""),
            str(v_code or ""), str(v_name or ""), str(p_name or ""),
        )
        sec_attr_weights[sec_key][attr_tuple] += max(amt, Decimal("0.001"))

    day_reconciled_cost: dict[date, Decimal] = defaultdict(lambda: Decimal("0"))
    sec_day_reconciled: dict[tuple[str, str], dict[date, Decimal]] = defaultdict(
        lambda: defaultdict(lambda: Decimal("0"))
    )
    for row in reconciliation.rows:
        sec_key = section_id_to_key.get((str(row.section_scope), str(row.section_id)))
        if sec_key is None or sec_key not in reconciled_section_keys:
            continue
        val = row.window_reconciled_cost if row.window_reconciled_cost is not None else row.reconciled_cost
        if val is None:
            continue
        dec_val = _money(Decimal(val))
        day_reconciled_cost[row.cost_date] = _money(day_reconciled_cost[row.cost_date] + dec_val)
        sec_day_reconciled[sec_key][row.cost_date] = _money(sec_day_reconciled[sec_key][row.cost_date] + dec_val)

    all_mud_days = sorted(set(day_reconciled_cost) | set(day_covered_raw_cost))
    day_adjustment: dict[date, Decimal] = {}
    day_adjustment_usd: dict[date, Decimal] = {}
    for d in all_mud_days:
        rec_d = _money(day_reconciled_cost.get(d, Decimal("0")))
        raw_d = _money(day_covered_raw_cost.get(d, Decimal("0")))
        delta_d = _money(rec_d - raw_d)
        day_adjustment[d] = delta_d
        fx_d = fx_by_day.get(d, default_fx)
        rec_usd_d = _money(rec_d * fx_d)
        raw_usd_d = _money(day_covered_raw_usd.get(d, Decimal("0")))
        day_adjustment_usd[d] = _money(rec_usd_d - raw_usd_d)

    adjustment_usd = _money(sum(day_adjustment_usd.values(), Decimal("0")))

    # Allocate reconciled mud across AFEs within the same scope.
    afe_reconciled_mud: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    afe_day_reconciled_mud: dict[tuple[str, date], Decimal] = defaultdict(lambda: Decimal("0"))
    for sec in reconciled_sections:
        if not sec.hole_section_id or sec.reconciled_cost is None:
            continue
        sec_key = (str(sec.section_scope), str(sec.hole_section_id))
        sec_total = _money(Decimal(sec.reconciled_cost))
        scope_afes = afes_by_scope.get(str(sec.section_scope), [])
        raw_for_sec = sec_afe_raw.get(sec_key, {})
        total_raw_sec = sum(raw_for_sec.values(), Decimal("0"))
        if len(scope_afes) <= 1:
            target_afe = scope_afes[0] if scope_afes else next(iter(raw_for_sec), "")
            if target_afe:
                afe_reconciled_mud[target_afe] = _money(afe_reconciled_mud[target_afe] + sec_total)
                for d, d_val in sec_day_reconciled.get(sec_key, {}).items():
                    afe_day_reconciled_mud[(target_afe, d)] = _money(
                        afe_day_reconciled_mud[(target_afe, d)] + d_val
                    )
        elif total_raw_sec > 0:
            ordered_afes = [a for a in scope_afes if raw_for_sec.get(a, Decimal("0")) > 0] or scope_afes
            allocated_sec = Decimal("0")
            for idx, aid in enumerate(ordered_afes):
                if idx == len(ordered_afes) - 1:
                    share_amt = _money(sec_total - allocated_sec)
                else:
                    share_amt = _money(sec_total * raw_for_sec[aid] / total_raw_sec)
                    allocated_sec += share_amt
                afe_reconciled_mud[aid] = _money(afe_reconciled_mud[aid] + share_amt)
            for d, d_val in sec_day_reconciled.get(sec_key, {}).items():
                alloc_d = Decimal("0")
                for idx, aid in enumerate(ordered_afes):
                    if idx == len(ordered_afes) - 1:
                        s_d = _money(d_val - alloc_d)
                    else:
                        s_d = _money(d_val * raw_for_sec[aid] / total_raw_sec)
                        alloc_d += s_d
                    afe_day_reconciled_mud[(aid, d)] = _money(afe_day_reconciled_mud[(aid, d)] + s_d)
        else:
            for d, d_val in sec_day_reconciled.get(sec_key, {}).items():
                aid = afe_by_scope_day.get((str(sec.section_scope), d), scope_afes[-1])
                afe_day_reconciled_mud[(aid, d)] = _money(afe_day_reconciled_mud[(aid, d)] + d_val)
                afe_reconciled_mud[aid] = _money(afe_reconciled_mud[aid] + d_val)

    all_afes = set(afe_reconciled_mud) | set(afe_covered_raw_mud)
    afe_adjustment = {
        aid: _money(afe_reconciled_mud.get(aid, Decimal("0")) - afe_covered_raw_mud.get(aid, Decimal("0")))
        for aid in all_afes
    }

    factor_mud_rows: list[dict[str, Any]] = []
    for sec in reconciled_sections:
        if sec.reconciled_cost is None or Decimal(sec.reconciled_cost) <= 0:
            continue
        sec_key = (str(sec.section_scope), str(sec.hole_section_id))
        attr_candidates = sec_attr_weights.get(sec_key, {})
        if attr_candidates:
            best_attr = max(attr_candidates.items(), key=lambda kv: kv[1])[0]
        else:
            best_attr = ("",) * 10
        factor_mud_rows.append({
            "cost_group": "Consumables",
            "item_code": "MUD-RECON",
            "item_name": "Mud Chemicals (Reconciled)",
            "cost_date": sec.last_date or effective_to,
            "entry_status": "submitted",
            "section_code": str(sec.section_code or ""),
            "section_name": str(sec.section_name or ""),
            "phase_code": best_attr[0],
            "phase_name": best_attr[1],
            "activity_code": best_attr[2],
            "activity_name": best_attr[3],
            "sub_activity_code": best_attr[4],
            "sub_activity_name": best_attr[5],
            "sub_activity_party": best_attr[6],
            "vendor_code": best_attr[7],
            "vendor_name": best_attr[8],
            "party_name": best_attr[9],
            "classification": "Planned",
            "service_group": "",
            "rate_source": "mud_reconciled",
            "currency": currency,
            "exchange_rate": Decimal("1"),
            "budget_key": "consumable_category:Mud Chemicals",
            "quantity": Decimal(sec.consumption_losses or 0),
            "amount": _money(Decimal(sec.reconciled_cost)),
            "standard_amount": _money(Decimal(sec.reconciled_cost)),
        })

    return _ResolvedMudReconciliation(
        available=True,
        currency=currency,
        reconciliation=reconciliation,
        actual_mud_chemicals=actual_mud_chemicals,
        reconciled_mud_cost=reconciled_mud_cost,
        unreconciled_actual_cost=unreconciled_actual,
        comparison_mud_cost=comparison_mud_cost,
        adjustment=adjustment,
        adjustment_usd=adjustment_usd,
        reconciled_section_keys=reconciled_section_keys,
        day_reconciled_cost=dict(day_reconciled_cost),
        day_covered_raw_cost={k: _money(v) for k, v in day_covered_raw_cost.items()},
        day_adjustment=day_adjustment,
        day_adjustment_usd=day_adjustment_usd,
        afe_reconciled_mud=dict(afe_reconciled_mud),
        afe_day_reconciled_mud=dict(afe_day_reconciled_mud),
        afe_covered_raw_mud={k: _money(v) for k, v in afe_covered_raw_mud.items()},
        afe_adjustment=afe_adjustment,
        factor_mud_rows=factor_mud_rows,
        warnings=warnings,
        unplanned_mud_actual=unplanned_mud_actual,
    )


def _tangible_lump_sum_rows(lines: list[DailyCostBudgetComparison]) -> list[DailyCostBudgetComparison]:
    """Present the Tangibles group as a lump-sum comparison with item details.

    Tangibles are whole-well items: a tangible recorded on a day is not "fully
    consumed" on that day, and the actual items do not have to match the AFE
    estimate line for line. The group is therefore compared on its total —
    AFE tangibles total vs recorded tangibles total — with the per-item rows
    retained beneath it as informational details.
    """
    first_index = next((index for index, row in enumerate(lines) if row.cost_group == "Tangibles"), None)
    if first_index is None:
        return lines
    detail = [row for row in lines if row.cost_group == "Tangibles"]
    for row in detail:
        row.is_group_detail = True
        row.note = TANGIBLE_DETAIL_NOTE
    total = DailyCostBudgetComparison(
        budget_key=TANGIBLE_LUMP_SUM_BUDGET_KEY,
        cost_group="Tangibles",
        budget_kind="tangible",
        item_code="TANGIBLES-TOTAL",
        item_name="Tangibles (lump sum)",
        planned=_money(sum((Decimal(row.planned) for row in detail), Decimal("0"))),
        actual_to_date=_money(sum((Decimal(row.actual_to_date) for row in detail), Decimal("0"))),
        actual_prior=_money(sum((Decimal(row.actual_prior) for row in detail), Decimal("0"))),
        actual_today=_money(sum((Decimal(row.actual_today) for row in detail), Decimal("0"))),
        sort_order=-1,
        balance=_money(sum((Decimal(row.planned) - Decimal(row.actual_to_date) for row in detail), Decimal("0"))),
        is_planned=False,
        actual_planned=_money(sum((Decimal(row.actual_planned) for row in detail), Decimal("0"))),
        actual_upa=_money(sum((Decimal(row.actual_upa) for row in detail), Decimal("0"))),
        actual_npt=_money(sum((Decimal(row.actual_npt) for row in detail), Decimal("0"))),
        is_group_total=True,
        note=TANGIBLE_LUMP_SUM_NOTE,
    )
    return [*lines[:first_index], total, *lines[first_index:]]


def _tangible_lump_sum_warning(lines: list[DailyCostBudgetComparison]) -> DailyCostWarnings | None:
    """Info-level note when the recorded tangible mix differs from the AFE mix.

    The difference is never an error: tangibles are compared by lump sum, so the
    finding only explains why the per-item rows do not line up with the estimate.
    """
    detail = [row for row in lines if row.cost_group == "Tangibles" and not row.is_group_total]
    if not detail:
        return None
    unbudgeted = [row for row in detail if not row.is_planned and Decimal(row.actual_to_date) > 0]
    unspent = [row for row in detail if row.is_planned and Decimal(row.actual_to_date) <= 0]
    if not unbudgeted and not unspent:
        return None
    parts: list[str] = []
    if unbudgeted:
        parts.append(f"{len(unbudgeted)} tangible(s) recorded with no AFE line")
    if unspent:
        parts.append(f"{len(unspent)} AFE tangible line(s) with no actual to date")
    return DailyCostWarnings(
        code="tangible-lump-sum",
        severity="info",
        message=(
            "Tangibles are whole-well items compared by lump sum (AFE total vs actual total): "
            + " · ".join(parts)
            + ". Per-item differences are informational — the actual item may differ from the AFE estimate."
        ),
    )


def _comparison(db: Session, entry: DailyCostEntry, effective_on: date | None = None) -> DailyCostComparison:
    """The locked AFE plan against every actual recorded through the sheet date.

    Other-expense lines have no budget line to reconcile to, so they are summed as
    their own group and charged against the AFE total: the returned ``balance`` is
    the planned amount less the tracked actuals less those unexpected charges.
    """
    as_of = effective_on or entry.cost_date
    # This is a dated allowance comparison, not authority to open a new path.
    # The original plan and ledger remain locked; a later SOW must not appear
    # on a cost date before the financial decision took effect in WAT.
    adjusted_total: Decimal | None = None
    adjustment = afe_service._effective_sow_map(
        db, entry.organization_id, [entry.afe_id], cutoff=afe_service._funding_cutoff(as_of),
    ).get(entry.afe_id)
    if (adjustment is not None and adjustment.well_id == entry.well_id
            and adjustment.configuration_scope == entry.afe.configuration_scope
            and adjustment.standard_currency == entry.standard_currency):
        adjusted_total = _money(Decimal(adjustment.adjusted_total))
    allowances = _report_allowances(db, entry.baseline, adjustment if adjusted_total is not None else None)
    group_names = ALL_COST_GROUPS
    planned_by_group: dict[str, Decimal] = {key: Decimal("0") for key in group_names}
    planned_by_key: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    budget_meta: dict[tuple[str, str], DailyCostBaselineBudgetLine] = {}
    planned_keys: set[tuple[str, str]] = set()
    for row in allowances:
        key = (row.cost_group, f"{row.budget_kind}:{row.item_key}")
        planned_amount = Decimal(row.planned_amount)
        planned_by_group[row.cost_group] += planned_amount
        planned_by_key[key] += planned_amount
        budget_meta.setdefault(key, row)
        planned_keys.add(key)
    # Service groups to print with the plan, resolved from the configured
    # reporting group so the report groups services like the AFE estimate.
    report_groups = _service_report_groups(
        db, entry.organization_id, allowances, entry.baseline.service_rates
    )

    entries = list(
        db.scalars(
            select(DailyCostEntry.id).where(
                DailyCostEntry.organization_id == entry.organization_id,
                DailyCostEntry.baseline_id == entry.baseline_id,
                DailyCostEntry.is_deleted.is_(False),
                DailyCostEntry.cost_date <= as_of,
            )
        ).all()
    )
    entry_dates = {
        entry_id: cost_date
        for entry_id, cost_date in db.execute(
            select(DailyCostEntry.id, DailyCostEntry.cost_date).where(DailyCostEntry.id.in_(entries))
        ).all()
    }
    afe_obj = entry.afe or db.get(Afe, entry.afe_id)
    entry_scope = str(getattr(afe_obj, "configuration_scope", None) or "drilling").lower()
    well_obj = entry.well or db.get(Well, entry.well_id)
    mud_resolved = (
        _resolve_well_mud_reconciliation(
            db,
            entry.organization_id,
            well_obj,
            currency=entry.standard_currency,
            date_to=as_of,
            include_draft=True,
            scope=entry_scope,
            skip_if_no_mud_entries=True,
        )
        if well_obj is not None
        else None
    )
    reconciled_hole_ids = {
        hole_id
        for (sc, hole_id) in (mud_resolved.reconciled_section_keys if mud_resolved and mud_resolved.available else set())
        if sc == entry_scope
    }

    actual_by_group: dict[str, Decimal] = {key: Decimal("0") for key in group_names}
    # The same actuals cut by whether they were recorded on the report date or
    # before it, so a cost report can print "up to last day", "cost on this
    # day" and the cumulative total as separate columns.
    actual_by_group_today: dict[str, Decimal] = {key: Decimal("0") for key in group_names}
    actual_by_key_today: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    actual_by_key: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    # The same actuals cut by the activity classification of each line, so the
    # service-wise report can print planned / UPA / NPT actuals per budget line.
    actual_by_class: dict[tuple[str, str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    actual_by_group_class: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    unplanned_meta: dict[tuple[str, str], tuple[str, str, str]] = {}
    actual_all: list[tuple[str, Any]] = []
    raw_mud_for_afe = Decimal("0")
    covered_raw_mud_for_afe = Decimal("0")
    if entries:
        for model, group in LINE_MODELS:
            rows = db.scalars(
                select(model)
                .join(DailyCostEntry, model.entry_id == DailyCostEntry.id)
                .where(
                    model.organization_id == entry.organization_id,
                    model.entry_id.in_(entries),
                    DailyCostEntry.is_deleted.is_(False),
                    DailyCostEntry.cost_date <= as_of,
                )
            ).all()
            for row in rows:
                amount = Decimal(row.standard_amount)
                on_report_date = entry_dates.get(row.entry_id) == as_of
                if isinstance(row, DailyCostConsumableLine) and row.category == "Mud Chemicals":
                    raw_mud_for_afe += amount
                    # Unplanned-section mud is never covered by a planned section's reconciliation.
                    if row.hole_section_id and not row.unplanned_section_id and str(row.hole_section_id) in reconciled_hole_ids:
                        covered_raw_mud_for_afe += amount
                        continue
                actual_by_group[group] += amount
                actual_by_group_class[(group, row.classification)] += amount
                actual_all.append((group, row))
                if on_report_date:
                    actual_by_group_today[group] += amount
                components = list(row.rate_items or []) if isinstance(row, DailyCostServiceLine) else []
                if components:
                    for component in components:
                        component_amount = Decimal(component.standard_amount)
                        key = component.budget_key
                        actual_by_key[(group, key)] += component_amount
                        actual_by_class[(group, key, row.classification)] += component_amount
                        if on_report_date:
                            actual_by_key_today[(group, key)] += component_amount
                        if (group, key) not in planned_keys:
                            unplanned_meta[(group, key)] = (
                                row.service_code_snapshot,
                                _label(row.service_code_snapshot, row.service_name_snapshot),
                                row.service_group_snapshot,
                            )
                else:
                    key = row.budget_key
                    actual_by_key[(group, key)] += amount
                    actual_by_class[(group, key, row.classification)] += amount
                    if on_report_date:
                        actual_by_key_today[(group, key)] += amount
                    if (group, key) not in planned_keys:
                        line_group = ""
                        if isinstance(row, DailyCostServiceLine):
                            code, name = row.service_code_snapshot, row.service_name_snapshot
                            kind, line_group = "service", row.service_group_snapshot
                        elif isinstance(row, DailyCostConsumableLine):
                            code, name = row.item_code_snapshot, row.item_name_snapshot
                            kind = "consumable"
                        elif isinstance(row, DailyCostOtherExpenseLine):
                            code, name = row.expense_type, row.expense_type_label
                            kind = "other_expense"
                        else:
                            code, name = row.tangible_code_snapshot, row.tangible_name_snapshot
                            kind = "tangible"
                        unplanned_meta[(group, key)] = (code, name or kind, line_group)

    mud_reconciled_key: tuple[str, str] | None = None
    reconciled_mud_for_afe = Decimal("0.00")
    if mud_resolved is not None and mud_resolved.available:
        if entry.afe_id in mud_resolved.afe_reconciled_mud or len(mud_resolved.afe_reconciled_mud) > 1:
            reconciled_mud_for_afe = _money(mud_resolved.afe_reconciled_mud.get(entry.afe_id, Decimal("0")))
            reconciled_mud_today_for_afe = _money(
                mud_resolved.afe_day_reconciled_mud.get((entry.afe_id, as_of), Decimal("0"))
            )
        else:
            reconciled_mud_for_afe = _money(mud_resolved.reconciled_mud_cost)
            reconciled_mud_today_for_afe = _money(mud_resolved.day_reconciled_cost.get(as_of, Decimal("0")))
        planned_mud_pair = ("Consumables", "consumable_category:Mud Chemicals")
        # Reconciled mud lands on the planned Mud Chemicals row when one exists. Otherwise it gets its own
        # synthetic row, so it never merges with the unplanned Mud Chemicals row, which is shown separately.
        mud_reconciled_key = (
            planned_mud_pair
            if planned_mud_pair in planned_keys
            else ("Consumables", "mud_reconciliation:consumable_category:Mud Chemicals")
        )
        if mud_reconciled_key not in planned_keys:
            unplanned_meta[mud_reconciled_key] = ("BULK-MUD-CHEMICALS", "Mud Chemicals", "")
        unplanned_mud_key = ("Consumables", "unplanned:consumable_category:Mud Chemicals")
        if unplanned_mud_key in unplanned_meta:
            code_u, name_u, group_u = unplanned_meta[unplanned_mud_key]
            unplanned_meta[unplanned_mud_key] = (code_u, f"{name_u} (unplanned)", group_u)
        actual_by_group["Consumables"] += reconciled_mud_for_afe
        actual_by_group_class[("Consumables", "Planned")] += reconciled_mud_for_afe
        actual_by_group_today["Consumables"] += reconciled_mud_today_for_afe
        actual_by_key[mud_reconciled_key] += reconciled_mud_for_afe
        actual_by_class[(mud_reconciled_key[0], mud_reconciled_key[1], "Planned")] += reconciled_mud_for_afe
        actual_by_key_today[mud_reconciled_key] += reconciled_mud_today_for_afe

    # ---- Services & Consumables Cost Reconciliation (overlay) --------
    cost_recon = cost_reconciliation_service.resolve_well_cost_reconciliation(
        db,
        entry.organization_id,
        entry.well_id,
        afe_id=entry.afe_id,
        date_to=as_of,
        include_draft=True,
    )
    cost_recon_adj_by_key: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    cost_recon_modes_by_key: dict[tuple[str, str], set[str]] = defaultdict(set)
    cost_recon_raw_by_key: dict[tuple[str, str], Decimal] = {}
    cost_recon_raw_today_by_key: dict[tuple[str, str], Decimal] = {}
    cost_recon_upa_delta = Decimal("0")
    cost_recon_npt_delta = Decimal("0")
    for fact in cost_recon.facts:
        pair = (fact.cost_group, fact.budget_key)
        if (fact.item_kind == "mud_section" and mud_reconciled_key and not fact.unplanned_section_id
                and (fact.scope, fact.hole_section_id) in mud_resolved.reconciled_section_keys):
            pair = mud_reconciled_key
        if pair not in cost_recon_raw_by_key:
            cost_recon_raw_by_key[pair] = _money(actual_by_key[pair])
            cost_recon_raw_today_by_key[pair] = _money(actual_by_key_today[pair])
        d_std = Decimal(fact.delta_standard)
        actual_by_group[fact.cost_group] += d_std
        cls_name = fact.classification or "Planned"
        actual_by_group_class[(fact.cost_group, cls_name)] += d_std
        actual_by_key[pair] += d_std
        actual_by_class[(pair[0], pair[1], cls_name)] += d_std
        if fact.cost_date == as_of:
            actual_by_group_today[fact.cost_group] += d_std
            actual_by_key_today[pair] += d_std
        if cls_name == "UPA":
            cost_recon_upa_delta += d_std
        elif cls_name == "NPT":
            cost_recon_npt_delta += d_std
        cost_recon_adj_by_key[pair] += d_std
        cost_recon_modes_by_key[pair].add(fact.mode)
        if pair not in planned_keys and pair not in unplanned_meta:
            unplanned_meta[pair] = (
                fact.item_code or "",
                fact.item_name or "Reconciled invoice item",
                fact.service_group or "",
            )

    comparison_lines: list[DailyCostBudgetComparison] = []
    section_labels, phase_labels = _scope_labels(entry.baseline)
    keys = set(planned_keys) | set(actual_by_key)
    if mud_reconciled_key is not None:
        keys.add(mud_reconciled_key)
    unplanned_live_groups = _live_unplanned_service_groups(
        db, entry.organization_id, (key for _, key in unplanned_meta)
    )
    for group, key in sorted(keys, key=lambda item: (group_names.index(item[0]), item[1])):
        metadata = budget_meta.get((group, key))
        actual = _money(actual_by_key[(group, key)])
        planned = _money(planned_by_key[(group, key)])
        if metadata:
            code, name = metadata.item_code_snapshot, metadata.item_name_snapshot
            kind = metadata.budget_kind
            service_group = report_groups.get(key, metadata.service_group)
        else:
            code, name, fallback_group = unplanned_meta.get(
                (group, key), ("", "Unbudgeted actual", "")
            )
            service_group = unplanned_live_groups.get(key, fallback_group)
            kind = "consumable_category" if key.endswith("consumable_category:Mud Chemicals") else key.split(":", 1)[0]
        is_mud_row = mud_reconciled_key == (group, key)
        is_cr_row = (group, key) in cost_recon_adj_by_key
        cr_modes = cost_recon_modes_by_key.get((group, key), set())
        cr_mode_str = next(iter(cr_modes)) if len(cr_modes) == 1 else ("mixed" if cr_modes else "")
        comparison_lines.append(
            DailyCostBudgetComparison(
                budget_key=key,
                cost_group=group,
                budget_kind=kind,
                item_code=code,
                item_name=name,
                service_group=service_group,
                planned=planned,
                actual_to_date=actual,
                actual_prior=_money(actual - _money(actual_by_key_today[(group, key)])),
                actual_today=_money(actual_by_key_today[(group, key)]),
                sort_order=metadata.sort_order if metadata else 9999,
                balance=_money(planned - actual),
                is_planned=(group, key) in planned_keys,
                actual_planned=_money(actual_by_class[(group, key, "Planned")]),
                actual_upa=_money(actual_by_class[(group, key, "UPA")]),
                actual_npt=_money(actual_by_class[(group, key, "NPT")]),
                hole_section_id=metadata.section_id if metadata else None,
                section_label=section_labels.get(metadata.section_id or "", "") if metadata else "",
                phase_id=metadata.phase_id if metadata else None,
                phase_label=phase_labels.get((metadata.section_id or "", metadata.phase_id or ""), "") if metadata else "",
                is_mud_reconciled=is_mud_row,
                raw_actual_to_date=(
                    _money(raw_mud_for_afe)
                    if is_mud_row
                    else (cost_recon_raw_by_key[(group, key)] if is_cr_row else None)
                ),
                is_cost_reconciled=is_cr_row,
                cost_reconciliation_mode=cr_mode_str,
                cost_reconciliation_adjustment=_money(cost_recon_adj_by_key[(group, key)]) if is_cr_row else Decimal("0"),
                raw_actual_today=cost_recon_raw_today_by_key[(group, key)] if is_cr_row else None,
            )
        )

    comparison_lines = _club_scoped_service_rows(comparison_lines)
    # Tangibles print as one lump-sum row (AFE total vs actual total) with the
    # per-item rows kept as informational details.
    comparison_lines = _tangible_lump_sum_rows(comparison_lines)

    groups = [
        DailyCostComparisonGroup(
            cost_group=group,
            planned=_money(planned_by_group[group]),
            actual_to_date=_money(actual_by_group[group]),
            actual_prior=_money(actual_by_group[group] - actual_by_group_today[group]),
            actual_today=_money(actual_by_group_today[group]),
            balance=_money(planned_by_group[group] - actual_by_group[group]),
            actual_planned=_money(actual_by_group_class[(group, "Planned")]),
            actual_upa=_money(actual_by_group_class[(group, "UPA")]),
            actual_npt=_money(actual_by_group_class[(group, "NPT")]),
        )
        for group in group_names
    ]
    tracked_actual_to_date = _money(sum(actual_by_group[group] for group in TRACKED_COST_GROUPS))
    other_expenses_to_date = actual_by_group["Other Expenses"]
    planned_total = _money(entry.baseline.total_amount)
    actual_to_date = _money(tracked_actual_to_date + other_expenses_to_date)
    cost_recon_total_delta = _money(cost_recon.total_delta_standard)
    raw_actual_to_date = _money(
        actual_to_date - reconciled_mud_for_afe + covered_raw_mud_for_afe - cost_recon_total_delta
    )
    comparison_mud_for_afe = _money(raw_mud_for_afe - covered_raw_mud_for_afe + reconciled_mud_for_afe)
    # ---- LIH Cost Register ---------------------------------------------------
    # The register is manual and lives outside the daily cost groups. Its cost is
    # added to the actual cost and deducted from the AFE amount explicitly, so
    # the balance is (AFE total − LIH) − daily actuals.
    lih_to_date = lih_cost_service.lih_total_for_afe(
        db, entry.organization_id, entry.afe_id, through_date=as_of, currency=entry.standard_currency,
    )
    actual_including_lih = _money(actual_to_date + lih_to_date)
    upa = _money(
        sum((Decimal(row.standard_amount) for _, row in actual_all if row.classification == "UPA"), Decimal("0"))
        + cost_recon_upa_delta
    )
    npt = _money(
        sum((Decimal(row.standard_amount) for _, row in actual_all if row.classification == "NPT"), Decimal("0"))
        + cost_recon_npt_delta
    )
    effective_budget = adjusted_total if adjusted_total is not None else planned_total
    afe_available = _money(effective_budget - lih_to_date)
    return DailyCostComparison(
        effective_on=as_of,
        currency=entry.standard_currency,
        planned_total=planned_total,
        actual_to_date=actual_to_date,
        tracked_actual_to_date=tracked_actual_to_date,
        other_expenses_to_date=_money(other_expenses_to_date),
        lih_cost_to_date=lih_to_date,
        actual_including_lih=actual_including_lih,
        afe_available=afe_available,
        balance=_money(afe_available - actual_to_date),
        over_budget=actual_including_lih > effective_budget,
        includes_draft_entries=True,
        upa_to_date=upa,
        npt_to_date=npt,
        groups=groups,
        budget_lines=comparison_lines,
        adjusted_planned_total=adjusted_total,
        adjusted_balance=(
            _money(adjusted_total - lih_to_date - actual_to_date) if adjusted_total is not None else None
        ),
        has_adjustment=adjusted_total is not None,
        has_mud_reconciliation=mud_reconciled_key is not None,
        raw_actual_to_date=raw_actual_to_date,
        actual_mud_chemicals=_money(raw_mud_for_afe),
        reconciled_mud_cost=reconciled_mud_for_afe,
        comparison_mud_cost=comparison_mud_for_afe,
        mud_cost_adjustment=_money(comparison_mud_for_afe - raw_mud_for_afe),
        has_cost_reconciliation=bool(cost_recon.summaries),
        has_any_reconciliation=bool(mud_reconciled_key is not None or cost_recon.summaries),
        service_reconciliation_adjustment=_money(cost_recon.services_delta_standard),
        consumable_reconciliation_adjustment=_money(cost_recon.consumables_delta_standard),
        cost_reconciliation_adjustment=cost_recon_total_delta,
        total_reconciliation_adjustment=_money((comparison_mud_for_afe - raw_mud_for_afe) + cost_recon_total_delta),
        reconciled_actual_to_date=actual_to_date,
        reconciled_items_count=len(cost_recon.summaries),
    )


def _other_expense_label(lines: Sequence[Any]) -> str:
    """A short, de-duplicated description of the recorded expense types."""
    seen: list[str] = []
    for row in lines:
        label = getattr(row, "expense_type_label", "")
        if label and label not in seen:
            seen.append(label)
    if not seen:
        return "unbudgeted charges"
    text = ", ".join(seen[:3])
    return text + (f" and {len(seen) - 3} more" if len(seen) > 3 else "")


def _warnings(entry: DailyCostEntry, comparison: DailyCostComparison) -> list[DailyCostWarnings]:
    warnings: list[DailyCostWarnings] = []
    if comparison.has_cost_reconciliation and comparison.cost_reconciliation_adjustment != 0:
        sign = "+" if comparison.cost_reconciliation_adjustment > 0 else ""
        warnings.append(
            DailyCostWarnings(
                code="cost-reconciled",
                severity="info",
                message=(
                    f"Services & Consumables reconciliation applied ({comparison.reconciled_items_count} item(s)): "
                    f"{sign}{entry.standard_currency} {comparison.cost_reconciliation_adjustment:,.3f}. "
                    f"Submitted daily sheet lines remain unchanged; cumulative comparison uses reconciled cost "
                    f"({entry.standard_currency} {comparison.actual_to_date:,.3f})."
                ),
            )
        )
    if entry.other_expense_lines:
        warnings.append(
            DailyCostWarnings(
                code="other-expenses-deducted", severity="warning",
                message=(
                    f"Other expenses recorded on this sheet ({_other_expense_label(entry.other_expense_lines)}): "
                    f"{entry.standard_currency} {entry.other_expenses_total:,.3f}. These have no AFE allowance and are "
                    f"deducted from the AFE total, leaving {entry.standard_currency} {comparison.balance:,.3f}."
                ),
            )
        )
    elif comparison.other_expenses_to_date:
        warnings.append(
            DailyCostWarnings(
                code="other-expenses-deducted", severity="info",
                message=(
                    f"Other expenses of {entry.standard_currency} {comparison.other_expenses_to_date:,.3f} recorded "
                    "on earlier sheets of this AFE are deducted from the AFE total."
                ),
            )
        )
    if comparison.lih_cost_to_date:
        warnings.append(
            DailyCostWarnings(
                code="lih-cost-deducted", severity="warning",
                message=(
                    f"LIH Cost Register: {entry.standard_currency} {comparison.lih_cost_to_date:,.3f} filed against "
                    f"this AFE is added to the actual cost and deducted from the AFE total. AFE available after "
                    f"LIH: {entry.standard_currency} {comparison.afe_available:,.3f}; actual cost including LIH: "
                    f"{entry.standard_currency} {comparison.actual_including_lih:,.3f}."
                ),
            )
        )
    if comparison.over_budget:
        warnings.append(
            DailyCostWarnings(
                code="afe-over-budget", severity="warning",
                message=f"Actual cost to {comparison.effective_on.isoformat()} (including LIH) is over the AFE budget by {entry.standard_currency} {abs(comparison.balance):,.3f}.",
            )
        )
    if entry.upa_total:
        warnings.append(
            DailyCostWarnings(code="upa-recorded", severity="info", message=f"UPA charges recorded: {entry.standard_currency} {entry.upa_total:,.3f}.")
        )
    if entry.npt_total:
        warnings.append(
            DailyCostWarnings(code="npt-recorded", severity="warning", message=f"NPT charges recorded: {entry.standard_currency} {entry.npt_total:,.3f}.")
        )
    overrides = sum(
        1 for row in [*entry.service_lines, *entry.consumable_lines, *entry.tangible_lines, *entry.other_expense_lines]
        if row.override_rate is not None
    )
    if overrides:
        warnings.append(
            DailyCostWarnings(code="rate-overrides", severity="info", message=f"{overrides} daily rate override(s) are recorded with a reason.")
        )
    return warnings


def get_day(
    db: Session, organization_id: str, entry_id: str, *, progress_cache: dict | None = None,
) -> DailyCostDayOut:
    entry = _get_entry(db, organization_id=organization_id, entry_id=entry_id, deleted=False)
    services, consumables, tangibles, other_expenses = _line_outputs(entry)
    comparison = _comparison(db, entry)
    by_section, by_day, _ = resolve_actual_depths(
        db,
        organization_id,
        well_ids=[entry.well_id],
        date_from=entry.cost_date,
        date_to=entry.cost_date,
    )
    sec_depths = [
        val for (w_id, c_date, _sec), val in by_section.items()
        if w_id == entry.well_id and c_date == entry.cost_date
    ]
    day_recon = cost_reconciliation_service.resolve_well_cost_reconciliation(
        db,
        organization_id,
        entry.well_id,
        afe_id=entry.afe_id,
        date_from=entry.cost_date,
        date_to=entry.cost_date,
        include_draft=True,
    )
    worksheets = _Worksheets(db, entry)
    worksheet_rows, unassigned_amount, unassigned_count = _worksheet_summary(worksheets, _entry_lines(entry), worksheets.allocation_rules(None))
    return DailyCostDayOut(
        entry=_entry_out(
            entry,
            day_depth=by_day.get((entry.well_id, entry.cost_date)),
            section_depths=sec_depths,
            cumulative_cost=comparison.actual_to_date,
            cumulative_raw_cost=(
                comparison.raw_actual_to_date
                if comparison.raw_actual_to_date is not None
                else comparison.actual_to_date
            ),
            reconciliation_adjustment=day_recon.total_delta_standard,
            reconciliation_adjustment_usd=day_recon.total_delta_usd,
            has_cost_reconciliation=bool(day_recon.facts) or comparison.has_cost_reconciliation,
            has_any_reconciliation=comparison.has_any_reconciliation,
        ),
        services=services,
        consumables=consumables,
        tangibles=tangibles,
        other_expenses=other_expenses,
        comparison=comparison,
        warnings=_warnings(entry, comparison),
        worksheets=worksheet_rows,
        worksheet_paths=worksheets.options(),
        can_open_common_worksheet=entry.status == "draft" and worksheets.can_open_common(),
        unassigned_amount=unassigned_amount,
        unassigned_line_count=unassigned_count,
        progress=_entry_progress_row(db, entry, progress_cache),
    )


def update_entry_date(
    db: Session,
    organization_id: str,
    entry_id: str,
    data: DailyCostDateUpdate,
    user: User,
    request: Request | None,
) -> DailyCostDayOut:
    """Correct a draft sheet's operating date without re-entering its costs.

    The sheet keeps its identity, cost lines, locked AFE budget and rate
    snapshots. Only the operating date moves, so cumulative totals, depth
    sequencing and reports are recalculated against the new date. Submitted
    sheets remain read-only until the authorized reopen workflow is used.
    """
    try:
        with _WRITE_LOCK:
            entry = _get_entry(db, entry_id, organization_id, deleted=False, lock=True, lock_well=True)
            _require_scope_not_signed_off(db, entry, "changing a sheet's date")
            if entry.status != "draft":
                raise HTTPException(
                    status_code=409,
                    detail="Only a Draft daily cost sheet can change date. Reopen a submitted sheet with the authorized workflow first.",
                )
            if entry.cost_date != data.cost_date:
                _reject_taken_day(
                    db, organization_id, entry.well, entry.afe, data.cost_date,
                    exclude_id=entry.id,
                    well_code=entry.well_code_snapshot, afe_code=entry.afe_code_snapshot,
                )
                previous_date = entry.cost_date
                previous_code = entry.daily_cost_code
                if any(ln.item_kind == "mud_chemical" and ln.rate_effective_date
                       and ln.rate_effective_date > data.cost_date for ln in entry.consumable_lines):
                    raise HTTPException(status_code=422, detail="Review mud prices before moving the sheet before their effective date.")
                entry.cost_date = data.cost_date
                context = _Worksheets(db, entry)
                _validate_dated_posting(context)
                if any(line.rate_effective_date and line.rate_effective_date > data.cost_date for line in _entry_lines(entry)):
                    raise HTTPException(status_code=409, detail="A stored rate is not effective on the new date. Reprice the affected line before moving this sheet.")
                # The code embeds the operating date. Leaving the old code behind
                # is what made the register claim the vacated date was still
                # taken: the next sheet created for that day derived the same
                # code and hit the workspace-wide code constraint. Re-derive it
                # so the sheet's identity states the day it now covers.
                moved_code = _moved_sheet_code(db, entry, _sheet_code_for(entry))
                entry.daily_cost_code = moved_code
                entry.updated_by = _actor_name(user)
                entry.updated_at = _now()
                _audit(
                    db, user=user, action="update", entity_type="daily_cost", entity_id=entry.id,
                    label=moved_code,
                    summary=(
                        f"Corrected daily cost sheet date for {entry.well_code_snapshot} under AFE {entry.afe_code_snapshot}: "
                        f"{previous_date.isoformat()} → {data.cost_date.isoformat()}; "
                        + (f"sheet code {previous_code} → {moved_code}; " if previous_code != moved_code else "")
                        + "cost lines, locked rates and AFE budget retained"
                    ),
                    request=request,
                )
                _commit(db)
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_http_error(error, operation="changing a daily cost sheet date") from error
    except Exception as error:  # noqa: BLE001 - keep the correction workflow from leaking an opaque 500
        db.rollback()
        log.exception("Unexpected Daily Cost date change failure for entry %s", entry_id)
        raise HTTPException(
            status_code=503,
            detail="The daily cost sheet date could not be changed right now. Refresh the sheet and retry; if it continues, contact the administrator.",
        ) from error
    return _created_day_or_503(db, organization_id, entry.id)


def save_day(
    db: Session,
    organization_id: str,
    entry_id: str,
    payload: DailyCostSaveIn,
    user: User,
    request: Request | None,
    *,
    action: str = "update",
) -> DailyCostDayOut:
    try:
        with _WRITE_LOCK:
            entry = _get_entry(db, entry_id, organization_id, deleted=False, lock=True, lock_well=True)
            _require_scope_not_signed_off(db, entry, "editing a daily cost sheet")
            if entry.status != "draft":
                raise HTTPException(status_code=409, detail="Submitted daily cost sheets are read-only. Reopen the sheet with the authorized workflow first.")
            _require_current_daily_cost(entry, payload)
            worksheets = _Worksheets(db, entry, persist=True)
            service_rows, consumable_rows, tangible_rows, other_rows, extra_rates, entry_usd_fx = _normalize_payload(
                db, entry, payload, worksheets, append=action == "import",
            )
            rules = worksheets.allocation_rules(payload.common_allocations)
            if payload.common_allocations is not None:
                _save_allocation_rules(worksheets, rules, user, request)
            if action != "import":
                entry.remarks = payload.remarks
                entry.lead_lag_kind = payload.lead_lag_kind
                entry.lead_lag_days = _rate(payload.lead_lag_days) if payload.lead_lag_days is not None else None
            other_before = Decimal(entry.other_expenses_total)
            _upsert_lines(
                db, entry, service_rows, consumable_rows, tangible_rows, other_rows,
                extra_rates=extra_rates, entry_usd_fx=entry_usd_fx,
                user=user, request=request,
            )
            line_buckets = {line.worksheet_id for line in _entry_lines(entry)}
            if line_buckets != {None}:
                entry.path_id = worksheets.rows[next(iter(line_buckets))].path_id if len(line_buckets) == 1 else None
            entry.warning_count = (
                int(bool(entry.upa_total)) + int(bool(entry.npt_total)) + int(bool(entry.other_expenses_total))
            )
            _audit(
                db,
                user=user,
                action=action,
                entity_type="daily_cost",
                entity_id=entry.id,
                label=entry.daily_cost_code,
                summary=(
                    f"{'Imported' if action == 'import' else 'Saved'} daily costs for {entry.well_code_snapshot} on {entry.cost_date.isoformat()}: "
                    f"{len(service_rows)} service, {len(consumable_rows)} consumable, {len(tangible_rows)} tangible "
                    f"and {len(other_rows)} other-expense line(s); "
                    f"{entry.standard_currency} {entry.total_cost:,.3f}"
                ),
                request=request,
            )
            if entry.other_expenses_total != other_before:
                # An unexpected charge changes what the AFE can still be spent on,
                # so it is worth its own audit entry next to the save itself.
                _audit(
                    db,
                    user=user,
                    action="other_expense",
                    entity_type="daily_cost",
                    entity_id=entry.id,
                    label=entry.daily_cost_code,
                    summary=(
                        f"Other expenses for {entry.daily_cost_code} changed from "
                        f"{entry.standard_currency} {other_before:,.3f} to {entry.standard_currency} "
                        f"{entry.other_expenses_total:,.3f} ({_other_expense_label(entry.other_expense_lines)}); "
                        f"deducted from AFE {entry.afe_code_snapshot}"
                    ),
                    request=request,
                )
            _commit(db)
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_http_error(error, operation="saving a daily cost sheet") from error
    except (DecimalException, ValidationError, ValueError, TypeError, KeyError, AttributeError) as error:
        db.rollback()
        log.exception("Daily cost save rejected data for entry %s", entry_id)
        raise HTTPException(
            status_code=422,
            detail="The daily cost lines contain a value that cannot be saved. Review the highlighted line data and retry.",
        ) from error
    except Exception as error:  # noqa: BLE001 - protect the editing workflow from opaque 500s
        db.rollback()
        log.exception("Unexpected Daily Cost save failure for entry %s", entry_id)
        raise HTTPException(
            status_code=503,
            detail="The daily cost sheet could not be saved right now. Refresh the sheet and retry; if it continues, contact the administrator.",
        ) from error
    return _created_day_or_503(db, organization_id, entry.id)


def preview_day(
    db: Session,
    organization_id: str,
    entry_id: str,
    payload: DailyCostSaveIn,
) -> DailyCostPreviewOut:
    try:
        entry = _get_entry(db, entry_id, organization_id, deleted=False)
        if entry.status != "draft":
            raise HTTPException(status_code=409, detail="Submitted daily cost sheets cannot be previewed for editing")
        _require_current_daily_cost(entry, payload)
        context = _Worksheets(db, entry)
        services_in, consumables_in, tangibles_in, other_in, _extra_rates, _entry_usd_fx = _normalize_payload(db, entry, payload, context)
        rules = context.allocation_rules(payload.common_allocations)
        labels = _budget_label_map(entry.baseline)

        def output(model: type[Any], group: list[dict[str, Any]]) -> list[Any]:
            rows: list[Any] = []
            for fields in group:
                clean = _line_fields_for(model, fields)
                row = model(**clean)
                # Transient request lines use their stored name snapshots. No lookup
                # can alter the rate or label from the immutable baseline.
                rows.append(row)
            return rows

        service_rows = output(DailyCostServiceLine, services_in)
        consumable_rows = output(DailyCostConsumableLine, consumables_in)
        tangible_rows = output(DailyCostTangibleLine, tangibles_in)
        other_rows = output(DailyCostOtherExpenseLine, other_in)
        temp = type("PreviewEntry", (), {})()
        temp.baseline = entry.baseline
        temp.service_lines = service_rows
        temp.consumable_lines = consumable_rows
        temp.tangible_lines = tangible_rows
        temp.other_expense_lines = other_rows
        temp.standard_currency = entry.standard_currency
        # Mirror the stored output mapping without attaching preview rows to the session.
        services_out = [_line_out(row, labels) for row in service_rows]
        consumables_out = [_line_out(row, labels) for row in consumable_rows]
        tangibles_out = [_line_out(row, labels) for row in tangible_rows]
        other_out = [_line_out(row, labels) for row in other_rows]
        all_rows = [*service_rows, *consumable_rows, *tangible_rows, *other_rows]
        service_total = _sum_group(service_rows)
        consumable_total = _sum_group(consumable_rows)
        tangible_total = _sum_group(tangible_rows)
        other_total = _sum_group(other_rows)
        upa_total = _sum_classification(all_rows, "UPA")
        npt_total = _sum_classification(all_rows, "NPT")
        warnings: list[DailyCostWarnings] = []
        total = _money(service_total + consumable_total + tangible_total + other_total)
        total_usd = _money(
            _sum_group_usd(service_rows)
            + _sum_group_usd(consumable_rows)
            + _sum_group_usd(tangible_rows)
            + _sum_group_usd(other_rows)
        )
        by_section, by_day, _ = resolve_actual_depths(
            db,
            organization_id,
            well_ids=[entry.well_id],
            date_from=entry.cost_date,
            date_to=entry.cost_date,
            exclude_entry_id=entry.id,
            preview_entry=(entry.well_id, entry.cost_date, entry.daily_cost_code, all_rows),
        )
        preview_section_depths = [
            val for (w_id, c_date, _sec), val in by_section.items()
            if w_id == entry.well_id and c_date == entry.cost_date
        ]
        preview_day_depth = by_day.get((entry.well_id, entry.cost_date))
        if other_total:
            warnings.append(DailyCostWarnings(
                code="other-expenses-preview", severity="warning",
                message=(
                    f"Other expenses in this preview: {entry.standard_currency} {other_total:,.3f} "
                    f"({_other_expense_label(other_rows)}). They have no AFE allowance and reduce the AFE amount."
                ),
            ))
        if total > entry.baseline.total_amount:
            warnings.append(DailyCostWarnings(code="daily-over-budget", severity="warning", message="This day's actual costs alone exceed the full AFE budget."))
        if upa_total:
            warnings.append(DailyCostWarnings(code="upa-preview", severity="info", message=f"UPA charges in this preview: {entry.standard_currency} {upa_total:,.3f}."))
        if npt_total:
            warnings.append(DailyCostWarnings(code="npt-preview", severity="warning", message=f"NPT charges in this preview: {entry.standard_currency} {npt_total:,.3f}."))
        override_count = sum(1 for row in all_rows if row.override_rate is not None)
        if override_count:
            warnings.append(DailyCostWarnings(code="override-preview", severity="info", message=f"{override_count} daily rate override(s) are priced and will be auditable."))
        # Advice only: values that look mistyped next to the other sheets of this
        # AFE. The call never raises and never changes a priced figure above.
        checks = entry_checks.checks_for_preview(
            db, entry, service_rows, consumable_rows, tangible_rows, other_rows,
            total=total, entry_usd_fx=_entry_usd_fx,
        )
        worksheet_rows, unassigned_amount, unassigned_count = _worksheet_summary(context, all_rows, rules)
        return DailyCostPreviewOut(
            worksheets=worksheet_rows,
            unassigned_amount=unassigned_amount,
            unassigned_line_count=unassigned_count,
            services=services_out,
            consumables=consumables_out,
            tangibles=tangibles_out,
            other_expenses=other_out,
            services_total=service_total,
            consumables_total=consumable_total,
            tangibles_total=tangible_total,
            other_expenses_total=other_total,
            total_cost=total,
            upa_total=upa_total,
            npt_total=npt_total,
            total_cost_usd=total_usd,
            actual_depth=preview_day_depth.actual_depth if preview_day_depth is not None else None,
            depth_unit="m",
            section_depths=preview_section_depths,
            warnings=warnings,
            entry_checks=checks,
        )
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_http_error(error, operation="previewing a daily cost sheet") from error
    except (DecimalException, ValidationError, ValueError, TypeError, KeyError, AttributeError) as error:
        db.rollback()
        log.exception("Daily cost preview rejected data for entry %s", entry_id)
        raise HTTPException(
            status_code=422,
            detail="The daily cost lines contain a value that cannot be previewed. Review the highlighted line data and retry.",
        ) from error
    except Exception as error:  # noqa: BLE001 - protect the editing workflow from opaque 500s
        db.rollback()
        log.exception("Unexpected Daily Cost preview failure for entry %s", entry_id)
        raise HTTPException(
            status_code=503,
            detail="The daily cost preview could not be calculated right now. Refresh the sheet and retry; if it continues, contact the administrator.",
        ) from error


# ---------------------------------------------------------------------------
# Register, status transitions, soft delete/restore and overview
# ---------------------------------------------------------------------------


def _cumulative_cost_index(
    db: Session,
    organization_id: str,
    *,
    raw_out: dict[tuple[str, str, date], Decimal] | None = None,
    day_deltas_out: dict[tuple[str, str, date], tuple[Decimal, Decimal]] | None = None,
) -> dict[tuple[str, str, date], Decimal]:
    """Running total cost per well + AFE through each cost date (active sheets)."""
    totals = db.execute(
        select(
            DailyCostEntry.well_id, DailyCostEntry.afe_id, DailyCostEntry.cost_date,
            func.sum(DailyCostEntry.total_cost),
        )
        .where(
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.is_deleted.is_(False),
        )
        .group_by(DailyCostEntry.well_id, DailyCostEntry.afe_id, DailyCostEntry.cost_date)
        .order_by(DailyCostEntry.well_id, DailyCostEntry.afe_id, DailyCostEntry.cost_date)
    ).all()
    running: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    index: dict[tuple[str, str, date], Decimal] = {}
    max_date_by_well: dict[str, date] = {}
    afes_by_well: dict[str, set[str]] = defaultdict(set)
    dates_by_well_afe: dict[tuple[str, str], list[date]] = defaultdict(list)
    for well_id, afe_id, cost_date, total in totals:
        w_id, a_id = str(well_id), str(afe_id)
        key = (w_id, a_id)
        running[key] += Decimal(total or 0)
        index[(w_id, a_id, cost_date)] = _money(running[key])
        if w_id not in max_date_by_well or cost_date > max_date_by_well[w_id]:
            max_date_by_well[w_id] = cost_date
        afes_by_well[w_id].add(a_id)
        dates_by_well_afe[key].append(cost_date)

    if raw_out is not None:
        raw_out.update(index)

    if not max_date_by_well:
        return index

    mud_well_ids = set(
        str(row_id)
        for row_id in db.scalars(
            select(MudCostEntry.well_id)
            .where(
                MudCostEntry.organization_id == organization_id,
                MudCostEntry.well_id.in_(list(max_date_by_well.keys())),
                MudCostEntry.is_deleted.is_(False),
            )
            .distinct()
        ).all()
    )
    if not mud_well_ids:
        return index

    wells_by_id = {
        row.id: row
        for row in db.scalars(
            select(Well).where(Well.organization_id == organization_id, Well.id.in_(list(mud_well_ids)))
        ).all()
    }
    afe_meta = {
        row.id: (str(row.configuration_scope or "drilling").lower(), str(row.standard_currency))
        for row in db.scalars(
            select(Afe).where(
                Afe.organization_id == organization_id,
                Afe.id.in_([aid for wid in mud_well_ids for aid in afes_by_well[wid]]),
            )
        ).all()
    }
    first_mud_date_rows = db.execute(
        select(
            MudCostEntry.well_id,
            MudCostEntry.section_scope,
            MudCostEntry.section_id,
            func.min(MudCostEntry.entry_date),
        )
        .where(
            MudCostEntry.organization_id == organization_id,
            MudCostEntry.well_id.in_(list(mud_well_ids)),
            MudCostEntry.is_deleted.is_(False),
        )
        .group_by(MudCostEntry.well_id, MudCostEntry.section_scope, MudCostEntry.section_id)
    ).all()
    first_mud_date: dict[tuple[str, str, str], date] = {
        (str(w), str(sc).lower(), str(sid)): min_d
        for w, sc, sid, min_d in first_mud_date_rows
        if min_d is not None
    }

    for w_id in mud_well_ids:
        well_obj = wells_by_id.get(w_id)
        if well_obj is None:
            continue
        scope_to_afes: dict[str, list[str]] = defaultdict(list)
        for a_id in sorted(afes_by_well[w_id]):
            sc, _cur = afe_meta.get(a_id, ("drilling", ""))
            scope_to_afes[sc].append(a_id)
        for sc, scope_afes in scope_to_afes.items():
            if len(scope_afes) == 1:
                a_id = scope_afes[0]
                _, afe_cur = afe_meta.get(a_id, (sc, ""))
                try:
                    recon = mud_cost_service.reconcile_well(
                        db,
                        organization_id,
                        well_obj,
                        date_to=max_date_by_well[w_id],
                        include_draft=True,
                        scope=sc,
                    )
                except HTTPException:
                    continue
                if recon.currency != afe_cur or not recon.rows:
                    continue
                rows_by_sec: dict[str, list[Any]] = defaultdict(list)
                for r in recon.rows:
                    rows_by_sec[str(r.section_id)].append(r)
                for sec_rows in rows_by_sec.values():
                    sec_rows.sort(key=lambda item: item.cost_date)
                for d in dates_by_well_afe[(w_id, a_id)]:
                    adj_d = Decimal("0")
                    for sec_id, sec_rows in rows_by_sec.items():
                        min_entry_d = first_mud_date.get((w_id, sc, sec_id))
                        if min_entry_d is not None and d < min_entry_d:
                            continue
                        latest_r = None
                        for r in sec_rows:
                            if r.cost_date <= d:
                                latest_r = r
                            else:
                                break
                        if latest_r is not None and latest_r.cumulative_reconciled_cost is not None:
                            adj_d += Decimal(latest_r.cumulative_reconciled_cost) - Decimal(latest_r.cumulative_actual_cost)
                    if adj_d != 0:
                        index[(w_id, a_id, d)] = _money(index[(w_id, a_id, d)] + adj_d)
            else:
                for a_id in scope_afes:
                    _, afe_cur = afe_meta.get(a_id, (sc, ""))
                    for d in dates_by_well_afe[(w_id, a_id)]:
                        resolved = _resolve_well_mud_reconciliation(
                            db,
                            organization_id,
                            well_obj,
                            currency=afe_cur,
                            date_to=d,
                            include_draft=True,
                            scope=sc,
                            skip_if_no_mud_entries=True,
                        )
                        if resolved.available:
                            adj_d = resolved.afe_adjustment.get(a_id, Decimal("0"))
                            if adj_d != 0:
                                index[(w_id, a_id, d)] = _money(index[(w_id, a_id, d)] + adj_d)

    cost_recon = cost_reconciliation_service.resolve_portfolio_cost_reconciliation(
        db,
        organization_id,
        well_ids=list(max_date_by_well.keys()),
        include_draft=True,
    )
    if cost_recon.facts:
        facts_by_wa: dict[tuple[str, str], list[tuple[date, Decimal, Decimal]]] = defaultdict(list)
        for fact in cost_recon.facts:
            key_wa = (str(fact.well_id), str(fact.afe_id))
            d_std = Decimal(fact.delta_standard)
            d_usd = Decimal(fact.delta_usd)
            facts_by_wa[key_wa].append((fact.cost_date, d_std, d_usd))
            if day_deltas_out is not None:
                prev_s, prev_u = day_deltas_out.get((key_wa[0], key_wa[1], fact.cost_date), (Decimal("0"), Decimal("0")))
                day_deltas_out[(key_wa[0], key_wa[1], fact.cost_date)] = (_money(prev_s + d_std), _money(prev_u + d_usd))
        for key_wa, dates_list in dates_by_well_afe.items():
            f_list = facts_by_wa.get(key_wa)
            if not f_list:
                continue
            f_list.sort(key=lambda item: item[0])
            f_idx = 0
            running_adj = Decimal("0")
            for d in sorted(dates_list):
                while f_idx < len(f_list) and f_list[f_idx][0] <= d:
                    running_adj += f_list[f_idx][1]
                    f_idx += 1
                if running_adj != 0:
                    index[(key_wa[0], key_wa[1], d)] = _money(index[(key_wa[0], key_wa[1], d)] + running_adj)
    return index


def list_entries(
    db: Session,
    organization_id: str,
    *,
    deleted: bool = False,
    well_id: str = "",
    afe_id: str = "",
    status: str = "",
    date_from: date | None = None,
    date_to: date | None = None,
    path_id: str = "",
) -> list[DailyCostEntryOut]:
    """Daily register, optionally narrowed to one well, path, AFE, status or date range."""
    rows = db.scalars(
        select(DailyCostEntry)
        .options(
            joinedload(DailyCostEntry.rig), joinedload(DailyCostEntry.well), joinedload(DailyCostEntry.afe),
            joinedload(DailyCostEntry.rate_baseline), joinedload(DailyCostEntry.baseline),
            selectinload(DailyCostEntry.service_lines), selectinload(DailyCostEntry.consumable_lines),
            selectinload(DailyCostEntry.tangible_lines), selectinload(DailyCostEntry.other_expense_lines),
        )
        .where(DailyCostEntry.organization_id == organization_id, DailyCostEntry.is_deleted.is_(deleted))
        .order_by(DailyCostEntry.cost_date.desc(), DailyCostEntry.created_at.desc(), DailyCostEntry.id)
    ).unique().all()
    if well_id:
        rows = [row for row in rows if row.well_id == well_id]
    if path_id and rows:
        # This filters headers, not their values. A multi-path sheet is listed
        # once, even when several of its lines use the same worksheet.
        path_worksheets = dict(db.execute(select(DailyCostPathWorksheet.entry_id, DailyCostPathWorksheet.id).where(
            DailyCostPathWorksheet.organization_id == organization_id,
            DailyCostPathWorksheet.path_id == path_id,
        )).all())
        allocated_entries = set(db.scalars(select(DailyCostCommonAllocation.entry_id).join(
            DailyCostPathWorksheet, and_(DailyCostPathWorksheet.id == DailyCostCommonAllocation.worksheet_id,
                                       DailyCostPathWorksheet.entry_id == DailyCostCommonAllocation.entry_id),
        ).where(DailyCostCommonAllocation.organization_id == organization_id,
                DailyCostPathWorksheet.organization_id == organization_id, DailyCostPathWorksheet.path_id == path_id)))
        rows = [row for row in rows if row.path_id == path_id or row.id in allocated_entries or any(
            line.worksheet_id and line.worksheet_id == path_worksheets.get(row.id) for line in _entry_lines(row)
        )]
    if afe_id:
        rows = [row for row in rows if row.afe_id == afe_id]
    if status:
        rows = [row for row in rows if row.status == status]
    if date_from is not None:
        rows = [row for row in rows if row.cost_date >= date_from]
    if date_to is not None:
        rows = [row for row in rows if row.cost_date <= date_to]
    if not rows:
        return []
    distinct_wells = list({row.well_id for row in rows})
    by_section, by_day, _ = resolve_actual_depths(
        db,
        organization_id,
        well_ids=distinct_wells,
        date_from=date_from,
        date_to=date_to,
    )
    sections_for_key: dict[tuple[str, date], list[DailyCostSectionDepthOut]] = defaultdict(list)
    for (w_id, c_date, _sec), val in by_section.items():
        sections_for_key[(w_id, c_date)].append(val)
    raw_cumulative: dict[tuple[str, str, date], Decimal] = {}
    day_recon_deltas: dict[tuple[str, str, date], tuple[Decimal, Decimal]] = {}
    cumulative = _cumulative_cost_index(
        db, organization_id, raw_out=raw_cumulative, day_deltas_out=day_recon_deltas,
    )
    return [
        _entry_out(
            row,
            day_depth=by_day.get((row.well_id, row.cost_date)),
            section_depths=sections_for_key.get((row.well_id, row.cost_date), []),
            # The day's own cost stays on the row; this is the running total of
            # the same well + AFE through that date, shown beside it.
            cumulative_cost=cumulative.get(
                (row.well_id, row.afe_id, row.cost_date), Decimal(row.total_cost)
            ),
            cumulative_raw_cost=raw_cumulative.get(
                (row.well_id, row.afe_id, row.cost_date), Decimal(row.total_cost)
            ),
            reconciliation_adjustment=day_recon_deltas.get(
                (row.well_id, row.afe_id, row.cost_date), (Decimal("0"), Decimal("0"))
            )[0],
            reconciliation_adjustment_usd=day_recon_deltas.get(
                (row.well_id, row.afe_id, row.cost_date), (Decimal("0"), Decimal("0"))
            )[1],
            has_cost_reconciliation=(row.well_id, row.afe_id, row.cost_date) in day_recon_deltas,
        )
        for row in rows
    ]


# A rig with no new daily sheet for this many days has no costs in progress: its
# wells are not being costed any more, so the register stops listing it.
RIG_INACTIVITY_DAYS = 5


def latest_entry_per_rig(
    db: Session,
    organization_id: str,
    *,
    as_of: date | None = None,
    inactivity_days: int = RIG_INACTIVITY_DAYS,
) -> DailyCostRigLatestOut:
    """Exactly one saved daily sheet per rig: the most recent active one.

    The daily cost register is rig-scoped and only ever needs the last sheet of
    each rig — that is the sheet the user continues from. Older sheets of the
    same rig become history. A rig whose newest sheet is ``inactivity_days`` or
    more days old is in progress no more and is returned in ``inactive_rigs``
    rather than in the register, so the page can say why it disappeared.

    Only non-deleted sheets count. Deleted sheets never hide a rig that still
    has live costs, and a rig whose every sheet is deleted has nothing to show.
    """
    report_date = as_of or datetime.now(timezone.utc).date()
    cutoff = report_date - timedelta(days=max(inactivity_days, 1) - 1)
    candidates = db.scalars(
        select(DailyCostEntry)
        .options(
            joinedload(DailyCostEntry.rig), joinedload(DailyCostEntry.well), joinedload(DailyCostEntry.afe),
            joinedload(DailyCostEntry.rate_baseline), joinedload(DailyCostEntry.baseline),
            selectinload(DailyCostEntry.service_lines), selectinload(DailyCostEntry.consumable_lines),
            selectinload(DailyCostEntry.tangible_lines), selectinload(DailyCostEntry.other_expense_lines),
        )
        .where(
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.is_deleted.is_(False),
            # Anything older than the cutoff can never be a rig's newest sheet, so
            # it never has to be read at all. A sheet dated ahead of the report
            # date is still a saved record and still shows, so nothing a user
            # saved can disappear from the register.
            DailyCostEntry.cost_date >= cutoff,
        )
        .order_by(DailyCostEntry.cost_date.desc(), DailyCostEntry.created_at.desc(), DailyCostEntry.id)
    ).unique().all()

    newest: dict[str, DailyCostEntry] = {}
    for entry in candidates:
        # Ordered newest first, so the first row seen for a rig is its latest.
        newest.setdefault(entry.rig_id, entry)

    # A rig with a newer sheet outside the cutoff window is not inactive; read the
    # small set of rigs that have no recent sheet so their age is exact.
    missing = [rig_id for rig_id in _active_rig_ids(db, organization_id) if rig_id not in newest]
    if missing:
        older = db.scalars(
            select(DailyCostEntry)
            .options(
                joinedload(DailyCostEntry.rig), joinedload(DailyCostEntry.well), joinedload(DailyCostEntry.afe),
                joinedload(DailyCostEntry.rate_baseline), joinedload(DailyCostEntry.baseline),
                selectinload(DailyCostEntry.service_lines), selectinload(DailyCostEntry.consumable_lines),
                selectinload(DailyCostEntry.tangible_lines), selectinload(DailyCostEntry.other_expense_lines),
            )
            .where(
                DailyCostEntry.organization_id == organization_id,
                DailyCostEntry.is_deleted.is_(False),
                DailyCostEntry.rig_id.in_(missing),
            )
            .order_by(DailyCostEntry.cost_date.desc(), DailyCostEntry.created_at.desc(), DailyCostEntry.id)
        ).unique().all()
        for entry in older:
            newest.setdefault(entry.rig_id, entry)

    if not newest:
        return DailyCostRigLatestOut(as_of_date=report_date, inactivity_days=inactivity_days, rigs=[], inactive_rigs=[])

    well_ids = sorted({entry.well_id for entry in newest.values()})
    by_section, by_day, _ = resolve_actual_depths(db, organization_id, well_ids=well_ids)
    sections_for_key: dict[tuple[str, date], list[DailyCostSectionDepthOut]] = defaultdict(list)
    for (well_id, cost_date, _section_id), value in by_section.items():
        sections_for_key[(well_id, cost_date)].append(value)
    raw_cumulative: dict[tuple[str, str, date], Decimal] = {}
    day_recon_deltas: dict[tuple[str, str, date], tuple[Decimal, Decimal]] = {}
    cumulative = _cumulative_cost_index(
        db, organization_id, raw_out=raw_cumulative, day_deltas_out=day_recon_deltas,
    )

    rows: list[DailyCostRigLatest] = []
    inactive: list[DailyCostRigLatest] = []
    for entry in sorted(
        newest.values(),
        key=lambda row: (row.rig_code_snapshot, row.cost_date, row.daily_cost_code),
    ):
        age = (report_date - entry.cost_date).days
        delta_pair = day_recon_deltas.get(
            (entry.well_id, entry.afe_id, entry.cost_date), (Decimal("0"), Decimal("0"))
        )
        row = DailyCostRigLatest(
            rig_id=entry.rig_id,
            rig_code=entry.rig_code_snapshot,
            rig_name=entry.rig_name_snapshot,
            entry=_entry_out(
                entry,
                day_depth=by_day.get((entry.well_id, entry.cost_date)),
                section_depths=sections_for_key.get((entry.well_id, entry.cost_date), []),
                cumulative_cost=cumulative.get(
                    (entry.well_id, entry.afe_id, entry.cost_date), Decimal(entry.total_cost)
                ),
                cumulative_raw_cost=raw_cumulative.get(
                    (entry.well_id, entry.afe_id, entry.cost_date), Decimal(entry.total_cost)
                ),
                reconciliation_adjustment=delta_pair[0],
                reconciliation_adjustment_usd=delta_pair[1],
                has_cost_reconciliation=(entry.well_id, entry.afe_id, entry.cost_date) in day_recon_deltas,
            ),
            age_days=age,
        )
        (rows if age < inactivity_days else inactive).append(row)
    rows.sort(key=lambda item: (item.age_days, item.rig_code))
    inactive.sort(key=lambda item: (item.age_days, item.rig_code))
    return DailyCostRigLatestOut(
        as_of_date=report_date, inactivity_days=inactivity_days, rigs=rows, inactive_rigs=inactive,
    )


def _active_rig_ids(db: Session, organization_id: str) -> list[str]:
    return list(db.scalars(
        select(Rig.id).where(Rig.organization_id == organization_id, Rig.is_deleted.is_(False))
    ).all())


def submit_entry(
    db: Session,
    organization_id: str,
    entry_id: str,
    data: DailyCostStatusIn,
    user: User,
    request: Request | None,
) -> DailyCostDayOut:
    with _WRITE_LOCK:
        entry = _get_entry(db, entry_id, organization_id, deleted=False, lock=True, lock_well=True)
        if entry.status != "draft":
            raise HTTPException(status_code=409, detail="Only a Draft daily cost sheet can be submitted")
        _require_scope_allowed(db, entry, "submitting a daily cost sheet", "submit_existing")
        # An amendment can carry forward a previously signed charge unchanged.
        # New/changed charges are validated on save, and a new date is checked separately.
        worksheets = _Worksheets(db, entry)
        if entry.submitted_at is None:
            _validate_dated_posting(worksheets)
        # One transition timestamp keeps the response and persisted rows identical
        # even when the ORM batches worksheet updates with per-row onupdate defaults.
        submitted_at = _now()
        for worksheet in worksheets.rows.values():
            worksheet.status = "submitted"
            worksheet.updated_at = submitted_at
        entry.status = "submitted"
        entry.submitted_at = submitted_at
        entry.submitted_by = _actor_name(user)
        entry.status_remarks = data.remarks
        entry.updated_by = _actor_name(user)
        entry.updated_at = submitted_at
        _audit(
            db, user=user, action="submit", entity_type="daily_cost", entity_id=entry.id,
            label=entry.daily_cost_code,
            summary=f"Submitted daily cost sheet {entry.daily_cost_code} ({entry.standard_currency} {entry.total_cost:,.3f})" + (f": {data.remarks}" if data.remarks else ""),
            request=request,
        )
        _commit(db)
    return _created_day_or_503(db, organization_id, entry.id)


def reopen_entry(
    db: Session,
    organization_id: str,
    entry_id: str,
    data: DailyCostReopenIn,
    user: User,
    request: Request | None,
) -> DailyCostDayOut:
    with _WRITE_LOCK:
        entry = _get_entry(db, entry_id, organization_id, deleted=False, lock=True)
        _require_scope_not_signed_off(db, entry, "reopening a daily cost sheet")
        if entry.status != "submitted":
            raise HTTPException(status_code=409, detail="Only a Submitted daily cost sheet can be reopened")
        # Late reopens (older than the amendment threshold) are amendments:
        # they need the dedicated amendment right and are logged separately
        # from the ordinary audit trail. Recent reopens keep working exactly
        # as before for anyone with the reopen right.
        days_old = (date.today() - entry.cost_date).days
        from app.services.sow_adjustment import AMENDMENT_THRESHOLD_DAYS

        amendment_threshold = AMENDMENT_THRESHOLD_DAYS
        if days_old > amendment_threshold and not _has_permission(db, user, "daily-cost:amend"):
            raise HTTPException(
                status_code=403,
                detail=(
                    f"This sheet is {days_old} days old. Reopening a sheet older than "
                    f"{amendment_threshold} days needs the daily-cost amendment right."
                ),
            )
        reopened_at = _now()
        if any(line.item_kind == "mud_chemical" for line in entry.consumable_lines):
            from app.models.cost_reconciliation import CostReconciliation, MudSettlementSource
            db.execute(select(Afe.id).where(Afe.id == entry.afe_id, Afe.organization_id == entry.organization_id).with_for_update())
            if db.scalar(select(MudSettlementSource.line_id)
                         .join(CostReconciliation, CostReconciliation.id == MudSettlementSource.reconciliation_id)
                         .where(CostReconciliation.organization_id == entry.organization_id,
                                CostReconciliation.is_deleted.is_(False),
                                MudSettlementSource.line_id.in_([ln.id for ln in entry.consumable_lines])).limit(1)):
                raise HTTPException(status_code=409, detail="Remove the mud agreement before reopening its source sheet.")
        entry.status = "draft"
        for worksheet in _Worksheets(db, entry).rows.values():
            worksheet.status = "draft"
            worksheet.updated_at = reopened_at
        entry.status_remarks = data.remarks
        entry.updated_by = _actor_name(user)
        entry.updated_at = reopened_at
        _audit(
            db, user=user, action="reopen", entity_type="daily_cost", entity_id=entry.id,
            label=entry.daily_cost_code,
            summary=f"Reopened submitted daily cost sheet {entry.daily_cost_code} as Draft: {data.remarks}",
            request=request,
        )
        from app.services.sow_adjustment import record_amendment

        try:
            record_amendment(db, entry=entry, user=user, reason=data.remarks)
        except SQLAlchemyError as error:
            db.rollback()
            raise _database_http_error(error, operation="recording the daily cost amendment") from error
        _commit(db)
    return _created_day_or_503(db, organization_id, entry.id)


def _has_permission(db: Session, user: User, permission: str) -> bool:
    """True when the user is an owner or holds the named permission key.

    Mirrors api.deps.require: owners bypass, everyone else needs the key on
    one of their roles. The roles are already loaded on the request user.
    """
    roles = list(user.roles or ())
    if any(role.is_owner for role in roles):
        return True
    return permission in {item.key for role in roles for item in (role.permissions or ())}


def soft_delete_entry(
    db: Session,
    organization_id: str,
    entry_id: str,
    user: User,
    request: Request | None,
) -> DailyCostEntryOut:
    with _WRITE_LOCK:
        entry = _get_entry(db, entry_id, organization_id, deleted=False, lock=True)
        _require_scope_not_signed_off(db, entry, "deleting a daily cost sheet")
        if entry.status != "draft":
            raise HTTPException(status_code=409, detail="Reopen a submitted daily sheet before moving it to Deleted Entries")
        entry.is_deleted = True
        entry.deleted_at = _now()
        entry.updated_by = _actor_name(user)
        entry.updated_at = _now()
        _audit(
            db, user=user, action="soft_delete", entity_type="daily_cost", entity_id=entry.id,
            label=entry.daily_cost_code, summary=f"Moved daily cost sheet {entry.daily_cost_code} to Deleted Entries",
            request=request,
        )
        _commit(db)
    return _entry_out(_get_entry(db, entry_id, organization_id, deleted=True))


def _selected_entries(db: Session, organization_id: str, ids: Sequence[str], *, deleted: bool) -> list[DailyCostEntry]:
    unique = list(dict.fromkeys(ids))
    rows = list(db.scalars(
        select(DailyCostEntry)
        .options(joinedload(DailyCostEntry.rate_baseline), joinedload(DailyCostEntry.baseline),
                 selectinload(DailyCostEntry.service_lines), selectinload(DailyCostEntry.consumable_lines),
                 selectinload(DailyCostEntry.tangible_lines), selectinload(DailyCostEntry.other_expense_lines))
        .where(DailyCostEntry.organization_id == organization_id, DailyCostEntry.id.in_(unique), DailyCostEntry.is_deleted.is_(deleted))
    ).unique().all())
    if len(rows) != len(unique):
        raise HTTPException(status_code=404, detail="One or more selected daily cost sheets were not found in this workspace")
    return rows


def bulk_soft_delete(
    db: Session, organization_id: str, data: DailyCostIDs, user: User, request: Request | None,
) -> int:
    with _WRITE_LOCK:
        rows = _selected_entries(db, organization_id, data.ids, deleted=False)
        for row in rows:
            _require_scope_not_signed_off(db, row, "deleting daily cost sheets")
        if any(row.status != "draft" for row in rows):
            raise HTTPException(status_code=409, detail="Submitted sheets must be reopened before they can be deleted")
        timestamp = _now()
        for row in rows:
            row.is_deleted = True
            row.deleted_at = timestamp
            row.updated_at = timestamp
            row.updated_by = _actor_name(user)
            _audit(db, user=user, action="soft_delete", entity_type="daily_cost", entity_id=row.id,
                   label=row.daily_cost_code, summary=f"Moved daily cost sheet {row.daily_cost_code} to Deleted Entries", request=request)
        _commit(db)
    return len(rows)


def restore_entry(
    db: Session, organization_id: str, entry_id: str, user: User, request: Request | None,
) -> DailyCostEntryOut:
    with _WRITE_LOCK:
        entry = _get_entry(db, entry_id, organization_id, deleted=True, lock=True)
        _require_scope_not_signed_off(db, entry, "restoring a daily cost sheet")
        duplicate = db.scalar(select(DailyCostEntry.id).where(
            DailyCostEntry.organization_id == organization_id, DailyCostEntry.well_id == entry.well_id,
            DailyCostEntry.afe_id == entry.afe_id, DailyCostEntry.cost_date == entry.cost_date,
            DailyCostEntry.is_deleted.is_(False), DailyCostEntry.id != entry.id,
        ))
        if duplicate:
            raise HTTPException(status_code=409, detail="Another active daily sheet already uses this well, AFE and date")
        entry.is_deleted = False
        entry.deleted_at = None
        entry.updated_at = _now()
        entry.updated_by = _actor_name(user)
        _audit(db, user=user, action="restore", entity_type="daily_cost", entity_id=entry.id,
               label=entry.daily_cost_code, summary=f"Restored daily cost sheet {entry.daily_cost_code}", request=request)
        _commit(db)
    return _entry_out(_get_entry(db, entry_id, organization_id, deleted=False))


def bulk_restore(
    db: Session, organization_id: str, data: DailyCostIDs, user: User, request: Request | None,
) -> int:
    with _WRITE_LOCK:
        rows = _selected_entries(db, organization_id, data.ids, deleted=True)
        for row in rows:
            _require_scope_not_signed_off(db, row, "restoring daily cost sheets")
            duplicate = db.scalar(select(DailyCostEntry.id).where(
                DailyCostEntry.organization_id == organization_id, DailyCostEntry.well_id == row.well_id,
                DailyCostEntry.afe_id == row.afe_id, DailyCostEntry.cost_date == row.cost_date,
                DailyCostEntry.is_deleted.is_(False),
            ))
            if duplicate:
                raise HTTPException(status_code=409, detail=f"A daily sheet already exists for {row.well_code_snapshot}, {row.afe_code_snapshot} and {row.cost_date}")
        timestamp = _now()
        for row in rows:
            row.is_deleted = False
            row.deleted_at = None
            row.updated_at = timestamp
            row.updated_by = _actor_name(user)
            _audit(db, user=user, action="restore", entity_type="daily_cost", entity_id=row.id,
                   label=row.daily_cost_code, summary=f"Restored daily cost sheet {row.daily_cost_code}", request=request)
        _commit(db)
    return len(rows)


def permanently_delete(
    db: Session, organization_id: str, ids: Sequence[str], user: User, request: Request | None,
) -> int:
    with _WRITE_LOCK:
        rows = _selected_entries(db, organization_id, ids, deleted=True)
        for row in rows:
            _audit(db, user=user, action="permanent_delete", entity_type="daily_cost", entity_id=row.id,
                   label=row.daily_cost_code, summary=f"Permanently deleted daily cost sheet {row.daily_cost_code}; immutable AFE and well-rate baselines are retained", request=request)
            db.delete(row)
        _commit(db)
    return len(rows)


def _has_audit_access(user: User) -> bool:
    return any(role.is_owner for role in user.roles) or any(
        permission.key == "audit:read" for role in user.roles for permission in role.permissions
    )


def overview(db: Session, organization_id: str, user: User) -> DailyCostOverview:
    active = list(db.scalars(
        select(DailyCostEntry).where(DailyCostEntry.organization_id == organization_id, DailyCostEntry.is_deleted.is_(False))
    ).all())
    deleted_count = int(db.scalar(select(func.count(DailyCostEntry.id)).where(
        DailyCostEntry.organization_id == organization_id, DailyCostEntry.is_deleted.is_(True)
    )) or 0)
    baseline_ids = sorted({row.baseline_id for row in active})
    baselines = list(db.scalars(select(DailyCostBaseline).where(
        DailyCostBaseline.organization_id == organization_id, DailyCostBaseline.id.in_(baseline_ids)
    )).all()) if baseline_ids else []
    planned: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    actual: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    group_planned: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    group_actual: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    planned_by_baseline = {row.id: Decimal(row.total_amount) for row in baselines}
    for baseline in baselines:
        currency = baseline.standard_currency
        planned[currency] += Decimal(baseline.total_amount)
        group_planned[(currency, "Services")] += Decimal(baseline.services_total)
        group_planned[(currency, "Consumables")] += Decimal(baseline.consumables_total)
        group_planned[(currency, "Tangibles")] += Decimal(baseline.tangibles_total)
        # Other expenses are never budgeted in an AFE: planned stays at zero so the
        # group balance is the amount taken off the AFE total.
    actual_by_baseline: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    baseline_by_afe: dict[str, str] = {row.afe_id: row.id for row in baselines}
    for row in active:
        currency = row.standard_currency
        amount = Decimal(row.total_cost)
        actual[currency] += amount
        actual_by_baseline[row.baseline_id] += amount
        group_actual[(currency, "Services")] += Decimal(row.services_total)
        group_actual[(currency, "Consumables")] += Decimal(row.consumables_total)
        group_actual[(currency, "Tangibles")] += Decimal(row.tangibles_total)
        group_actual[(currency, "Other Expenses")] += Decimal(row.other_expenses_total)

    raw_actual_by_currency: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    mud_adj_by_currency: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    cost_recon_adj_by_currency: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for k_cur, v_amt in actual.items():
        raw_actual_by_currency[k_cur] = v_amt

    today = date.today()
    start = today - timedelta(days=29)
    trend_mud_deltas: dict[tuple[date, str], Decimal] = defaultdict(lambda: Decimal("0"))
    trend_upa_deltas: dict[tuple[date, str], Decimal] = defaultdict(lambda: Decimal("0"))
    trend_npt_deltas: dict[tuple[date, str], Decimal] = defaultdict(lambda: Decimal("0"))
    tracked_well_ids = sorted({row.well_id for row in active})
    if tracked_well_ids:
        mud_wells = list(
            db.scalars(
                select(Well).where(
                    Well.organization_id == organization_id,
                    Well.id.in_(tracked_well_ids),
                    select(MudCostEntry.id)
                    .where(
                        MudCostEntry.organization_id == organization_id,
                        MudCostEntry.well_id == Well.id,
                        MudCostEntry.is_deleted.is_(False),
                    )
                    .exists(),
                )
            ).all()
        )
        max_date_by_well: dict[str, date] = {}
        currency_by_well: dict[str, str] = {}
        for row in active:
            if row.well_id not in max_date_by_well or row.cost_date > max_date_by_well[row.well_id]:
                max_date_by_well[row.well_id] = row.cost_date
            currency_by_well.setdefault(row.well_id, row.standard_currency)
        for well_obj in mud_wells:
            w_cur = currency_by_well.get(well_obj.id)
            w_to = max_date_by_well.get(well_obj.id)
            if not w_cur or w_to is None:
                continue
            resolved = _resolve_well_mud_reconciliation(
                db,
                organization_id,
                well_obj,
                currency=w_cur,
                date_to=w_to,
                include_draft=True,
                skip_if_no_mud_entries=True,
            )
            if not resolved.available:
                continue
            actual[w_cur] += resolved.adjustment
            mud_adj_by_currency[w_cur] += resolved.adjustment
            group_actual[(w_cur, "Consumables")] += resolved.adjustment
            for aid, afe_adj in resolved.afe_adjustment.items():
                b_id = baseline_by_afe.get(aid)
                if b_id:
                    actual_by_baseline[b_id] += afe_adj
            for d, d_adj in resolved.day_adjustment.items():
                if d >= start and d_adj != 0:
                    trend_mud_deltas[(d, w_cur)] += d_adj

    # Services & Consumables cost reconciliation portfolio overlay
    ov_recon = cost_reconciliation_service.resolve_portfolio_cost_reconciliation(
        db, organization_id, include_draft=True,
    )
    for fact in ov_recon.facts:
        f_cur = fact.standard_currency
        d_std = Decimal(fact.delta_standard)
        actual[f_cur] += d_std
        cost_recon_adj_by_currency[f_cur] += d_std
        group_actual[(f_cur, fact.cost_group)] += d_std
        b_id = baseline_by_afe.get(fact.afe_id)
        if b_id:
            actual_by_baseline[b_id] += d_std
        if fact.cost_date >= start and d_std != 0:
            trend_mud_deltas[(fact.cost_date, f_cur)] += d_std
            if fact.classification == "UPA":
                trend_upa_deltas[(fact.cost_date, f_cur)] += d_std
            elif fact.classification == "NPT":
                trend_npt_deltas[(fact.cost_date, f_cur)] += d_std

    currencies = sorted(set(planned) | set(actual) | set(raw_actual_by_currency))
    planned_out = {code: _money(planned[code]) for code in currencies}
    actual_out = {code: _money(actual[code]) for code in currencies}
    raw_actual_out = {code: _money(raw_actual_by_currency[code]) for code in currencies}
    mud_adj_out = {code: _money(mud_adj_by_currency[code]) for code in currencies}
    cr_adj_out = {code: _money(cost_recon_adj_by_currency[code]) for code in currencies}
    total_adj_out = {
        code: _money(mud_adj_by_currency[code] + cost_recon_adj_by_currency[code])
        for code in currencies
    }
    remaining_out = {code: _money(planned[code] - actual[code]) for code in currencies}
    # The LIH Cost Register is reported apart: it is deducted from the AFE total,
    # not reconciled against a budget line.
    lih_out = lih_cost_service.lih_currency_totals(db, organization_id)
    lih_entries_count, lih_lines_count = db.execute(
        select(func.count(LihCostEntry.id), func.coalesce(func.sum(LihCostEntry.line_count), 0)).where(
            LihCostEntry.organization_id == organization_id, LihCostEntry.is_deleted.is_(False)
        )
    ).one()
    groups = [
        DailyCostGroupSummary(
            currency=currency, cost_group=group, planned=_money(group_planned[(currency, group)]),
            actual=_money(group_actual[(currency, group)]),
            balance=_money(group_planned[(currency, group)] - group_actual[(currency, group)]),
        )
        for currency in currencies for group in ALL_COST_GROUPS
    ]
    over_budget = sum(1 for baseline_id, amount in actual_by_baseline.items() if amount > planned_by_baseline.get(baseline_id, Decimal("0")))
    trend_rows = db.execute(
        select(
            DailyCostEntry.cost_date, DailyCostEntry.standard_currency,
            func.sum(DailyCostEntry.total_cost), func.sum(DailyCostEntry.upa_total), func.sum(DailyCostEntry.npt_total),
        ).where(
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.is_deleted.is_(False), DailyCostEntry.cost_date >= start,
        ).group_by(DailyCostEntry.cost_date, DailyCostEntry.standard_currency)
        .order_by(DailyCostEntry.cost_date, DailyCostEntry.standard_currency)
    ).all()
    trend_map: dict[tuple[date, str], tuple[Decimal, Decimal, Decimal]] = {
        (row[0], str(row[1])): (Decimal(row[2] or 0), Decimal(row[3] or 0), Decimal(row[4] or 0))
        for row in trend_rows
    }
    for key_dc, d_adj in trend_mud_deltas.items():
        cur_act, cur_upa, cur_npt = trend_map.get(key_dc, (Decimal("0"), Decimal("0"), Decimal("0")))
        trend_map[key_dc] = (
            cur_act + d_adj,
            cur_upa + trend_upa_deltas.get(key_dc, Decimal("0")),
            cur_npt + trend_npt_deltas.get(key_dc, Decimal("0")),
        )
    trend = [
        DailyCostTrendPoint(
            cost_date=d_val,
            currency=c_val,
            actual=_money(vals[0]),
            upa=_money(vals[1]),
            npt=_money(vals[2]),
        )
        for (d_val, c_val), vals in sorted(trend_map.items())
    ]
    recent = []
    if _has_audit_access(user):
        rows = db.scalars(select(AuditLog).where(
            AuditLog.organization_id == organization_id,
            AuditLog.entity_type.in_(("daily_cost", "daily_cost_line", "daily_cost_export", "cost_reconciliation")),
        ).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(8)).all()
        recent = [{
            "id": row.id, "action": row.action, "entity_type": row.entity_type,
            "entity_label": row.entity_label, "summary": row.summary, "created_at": row.created_at,
        } for row in rows]
    return DailyCostOverview(
        active_entries=len(active), deleted_entries=deleted_count,
        submitted_entries=sum(1 for row in active if row.status == "submitted"),
        draft_entries=sum(1 for row in active if row.status == "draft"),
        wells_tracked=len({row.well_id for row in active}), active_baselines=len(baselines),
        over_budget_afes=over_budget, total_planned_by_currency=planned_out,
        actual_to_date_by_currency=actual_out,
        raw_actual_to_date_by_currency=raw_actual_out,
        reconciled_to_date_by_currency=actual_out,
        mud_adjustment_by_currency=mud_adj_out,
        cost_reconciliation_adjustment_by_currency=cr_adj_out,
        total_reconciliation_adjustment_by_currency=total_adj_out,
        remaining_by_currency=remaining_out,
        lih_cost_by_currency={code: _money(value) for code, value in sorted(lih_out.items())},
        lih_entries=int(lih_entries_count or 0), lih_lines=int(lih_lines_count or 0),
        groups=groups, trend=trend, recent_activity=recent,
    )


# ---------------------------------------------------------------------------
# Whole-well cost analysis
# ---------------------------------------------------------------------------

FACTOR_LABELS = {
    "cost_group": "Cost group",
    "classification": "Planned / UPA / NPT",
    "section": "Hole section",
    "phase": "Phase",
    "activity": "Master Data activity",
    "sub_activity": "Well sub activity",
    "party": "Responsible party",
    "rate_source": "Rate source",
    "currency": "Currency (as charged)",
    "item": "Service, consumable and tangible",
}
FACTOR_COLUMNS: dict[str, tuple[str, ...]] = {
    "cost_group": ("cost_group",),
    "classification": ("classification",),
    "section": ("section_code", "section_name"),
    "phase": ("section_code", "phase_code", "phase_name"),
    "activity": ("activity_code", "activity_name"),
    "sub_activity": ("sub_activity_code", "sub_activity_name", "sub_activity_party"),
    "party": ("vendor_code", "vendor_name", "party_name"),
    "rate_source": ("rate_source",),
    "currency": ("currency", "exchange_rate"),
    "item": ("cost_group", "item_code", "item_name"),
}
RATE_SOURCE_LABELS = {
    "afe_baseline": "Locked AFE rate",
    "catalogue_baseline": "Locked catalogue rate",
    "daily_override": "Daily override (justified)",
    "manual_unplanned": "Manual rate (unplanned)",
    "mud_reconciled": "Mud Cost Reconciliation",
    OTHER_EXPENSE_RATE_SOURCE: "Other expense (entered rate)",
    "": "Unrated",
}
NO_SECTION = "Well level (no hole section)"
NO_PHASE = "Whole section"
UNASSIGNED = "Unassigned"


def _line_union(
    organization_id: str,
    well_id: str,
    *,
    date_from: date | None,
    date_to: date | None,
    include_draft: bool,
    scope: str | None = None,
    exclude_mud_sections: set[tuple[str, str]] | None = None,
    extra_mud_rows: Sequence[dict[str, Any]] | None = None,
    identify_sheet: bool = False,
) -> Any:
    """A reporting row per priced component, with legacy-line fallback."""
    parts = []
    for model, group in LINE_MODELS:
        statement = select(
            literal(group).label("cost_group"),
            _item_columns(model).label("item_code"),
            _item_columns(model, name=True).label("item_name"),
            DailyCostEntry.cost_date.label("cost_date"),
            DailyCostEntry.status.label("entry_status"),
            model.section_code_snapshot.label("section_code"),
            model.section_name_snapshot.label("section_name"),
            model.phase_code_snapshot.label("phase_code"),
            model.phase_name_snapshot.label("phase_name"),
            model.activity_code_snapshot.label("activity_code"),
            model.activity_name_snapshot.label("activity_name"),
            model.sub_activity_code_snapshot.label("sub_activity_code"),
            model.sub_activity_name_snapshot.label("sub_activity_name"),
            model.sub_activity_party_snapshot.label("sub_activity_party"),
            model.vendor_code_snapshot.label("vendor_code"),
            model.vendor_name_snapshot.label("vendor_name"),
            model.party_name.label("party_name"),
            model.classification.label("classification"),
            _service_group_column(model).label("service_group"),
            model.rate_source.label("rate_source"),
            model.currency.label("currency"),
            model.exchange_rate.label("exchange_rate"),
            model.budget_key.label("budget_key"),
            model.quantity.label("quantity"),
            model.amount.label("amount"),
            model.standard_amount.label("standard_amount"),
        ).select_from(model).join(DailyCostEntry, model.entry_id == DailyCostEntry.id).where(
            model.organization_id == organization_id,
            DailyCostEntry.well_id == well_id,
            DailyCostEntry.is_deleted.is_(False),
        )
        component_statement = None
        if model is DailyCostServiceLine:
            has_components = exists(select(1).where(DailyCostServiceRateItem.service_line_id == model.id))
            statement = statement.where(~has_components)
            component_statement = select(
                literal(group).label("cost_group"),
                model.service_code_snapshot.label("item_code"),
                (model.service_name_snapshot + literal(" · ") + DailyCostServiceRateItem.charge_category).label("item_name"),
                DailyCostEntry.cost_date.label("cost_date"),
                DailyCostEntry.status.label("entry_status"),
                model.section_code_snapshot.label("section_code"),
                model.section_name_snapshot.label("section_name"),
                model.phase_code_snapshot.label("phase_code"),
                model.phase_name_snapshot.label("phase_name"),
                model.activity_code_snapshot.label("activity_code"),
                model.activity_name_snapshot.label("activity_name"),
                model.sub_activity_code_snapshot.label("sub_activity_code"),
                model.sub_activity_name_snapshot.label("sub_activity_name"),
                model.sub_activity_party_snapshot.label("sub_activity_party"),
                model.vendor_code_snapshot.label("vendor_code"),
                model.vendor_name_snapshot.label("vendor_name"),
                model.party_name.label("party_name"),
                model.classification.label("classification"),
                model.service_group_snapshot.label("service_group"),
                DailyCostServiceRateItem.rate_source.label("rate_source"),
                DailyCostServiceRateItem.currency.label("currency"),
                DailyCostServiceRateItem.exchange_rate.label("exchange_rate"),
                DailyCostServiceRateItem.budget_key.label("budget_key"),
                DailyCostServiceRateItem.quantity.label("quantity"),
                DailyCostServiceRateItem.amount.label("amount"),
                DailyCostServiceRateItem.standard_amount.label("standard_amount"),
            ).select_from(model).join(DailyCostEntry, model.entry_id == DailyCostEntry.id).join(
                DailyCostServiceRateItem, DailyCostServiceRateItem.service_line_id == model.id
            ).where(
                model.organization_id == organization_id,
                DailyCostEntry.well_id == well_id,
                DailyCostEntry.is_deleted.is_(False),
            )
        afe_joined = False
        if scope in ("drilling", "completion"):
            statement = statement.join(Afe, DailyCostEntry.afe_id == Afe.id).where(Afe.configuration_scope == scope)
            afe_joined = True
            if component_statement is not None:
                component_statement = component_statement.join(Afe, DailyCostEntry.afe_id == Afe.id).where(Afe.configuration_scope == scope)
        if model is DailyCostConsumableLine and exclude_mud_sections:
            if not afe_joined:
                statement = statement.outerjoin(Afe, DailyCostEntry.afe_id == Afe.id)
            mud_clauses = [
                and_(
                    func.coalesce(Afe.configuration_scope, "drilling") == sec_scope,
                    DailyCostConsumableLine.hole_section_id == hole_id,
                )
                for sec_scope, hole_id in sorted(exclude_mud_sections)
            ]
            statement = statement.where(
                not_(
                    and_(
                        DailyCostConsumableLine.category == "Mud Chemicals",
                        or_(*mud_clauses),
                    )
                )
            )
        if not include_draft:
            statement = statement.where(DailyCostEntry.status == "submitted")
            if component_statement is not None:
                component_statement = component_statement.where(DailyCostEntry.status == "submitted")
        if date_from is not None:
            statement = statement.where(DailyCostEntry.cost_date >= date_from)
            if component_statement is not None:
                component_statement = component_statement.where(DailyCostEntry.cost_date >= date_from)
        if date_to is not None:
            statement = statement.where(DailyCostEntry.cost_date <= date_to)
            if component_statement is not None:
                component_statement = component_statement.where(DailyCostEntry.cost_date <= date_to)
        if identify_sheet:
            keys = (DailyCostEntry.id.label("entry_id"), model.worksheet_id.label("worksheet_id"))
            statement = statement.add_columns(*keys)
            if component_statement is not None:
                component_statement = component_statement.add_columns(*keys)
        parts.append(statement)
        if component_statement is not None:
            parts.append(component_statement)
    if extra_mud_rows:
        if identify_sheet:
            raise ValueError("Synthetic reconciliation rows are allocated separately from daily sheets")
        num_type = Numeric(28, DECIMAL_PLACES)
        for mrow in extra_mud_rows:
            parts.append(
                select(
                    literal(str(mrow["cost_group"]), type_=String).label("cost_group"),
                    literal(str(mrow["item_code"]), type_=String).label("item_code"),
                    literal(str(mrow["item_name"]), type_=String).label("item_name"),
                    literal(mrow["cost_date"], type_=Date).label("cost_date"),
                    literal(str(mrow["entry_status"]), type_=String).label("entry_status"),
                    literal(str(mrow["section_code"]), type_=String).label("section_code"),
                    literal(str(mrow["section_name"]), type_=String).label("section_name"),
                    literal(str(mrow["phase_code"]), type_=String).label("phase_code"),
                    literal(str(mrow["phase_name"]), type_=String).label("phase_name"),
                    literal(str(mrow["activity_code"]), type_=String).label("activity_code"),
                    literal(str(mrow["activity_name"]), type_=String).label("activity_name"),
                    literal(str(mrow["sub_activity_code"]), type_=String).label("sub_activity_code"),
                    literal(str(mrow["sub_activity_name"]), type_=String).label("sub_activity_name"),
                    literal(str(mrow["sub_activity_party"]), type_=String).label("sub_activity_party"),
                    literal(str(mrow["vendor_code"]), type_=String).label("vendor_code"),
                    literal(str(mrow["vendor_name"]), type_=String).label("vendor_name"),
                    literal(str(mrow["party_name"]), type_=String).label("party_name"),
                    literal(str(mrow["classification"]), type_=String).label("classification"),
                    literal(str(mrow["service_group"]), type_=String).label("service_group"),
                    literal(str(mrow["rate_source"]), type_=String).label("rate_source"),
                    literal(str(mrow["currency"]), type_=String).label("currency"),
                    literal(Decimal(mrow["exchange_rate"]), type_=num_type).label("exchange_rate"),
                    literal(str(mrow["budget_key"]), type_=String).label("budget_key"),
                    literal(Decimal(mrow["quantity"]), type_=num_type).label("quantity"),
                    literal(Decimal(mrow["amount"]), type_=num_type).label("amount"),
                    literal(Decimal(mrow["standard_amount"]), type_=num_type).label("standard_amount"),
                )
            )
    return union_all(*parts).subquery("daily_cost_lines")


def _service_group_column(model: type[Any]) -> Any:
    """Reporting group where the line stores one; blank for non-service costs."""
    return model.service_group_snapshot if model is DailyCostServiceLine else literal("")


def _item_columns(model: type[Any], name: bool = False) -> Any:
    if model is DailyCostServiceLine:
        return model.service_name_snapshot if name else model.service_code_snapshot
    if model is DailyCostConsumableLine:
        return model.item_name_snapshot if name else model.item_code_snapshot
    if model is DailyCostOtherExpenseLine:
        # The expense type is what an analyst groups an unexpected charge by.
        return model.expense_type_label if name else model.expense_type
    return model.tangible_name_snapshot if name else model.tangible_code_snapshot


def _factor_row_labels(dimension: str, values: list[str]) -> tuple[str, str, str]:
    """Return (code, name, detail) for one grouped factor row."""
    if dimension == "cost_group":
        return values[0], values[0], ""
    if dimension == "classification":
        return values[0], values[0], "Planned work" if values[0] == "Planned" else (
            "Unplanned Activity" if values[0] == "UPA" else "Non-Productive Time" if values[0] == "NPT" else "")
    if dimension == "section":
        if not values[0]:
            return UNASSIGNED, NO_SECTION, "Costs not booked to a hole section"
        return values[0], values[1] or values[0], ""
    if dimension == "phase":
        code = " · ".join(value for value in values[:2] if value)
        return code or UNASSIGNED, values[2] or NO_PHASE, values[0] or NO_SECTION
    if dimension == "activity":
        return values[0] or UNASSIGNED, values[1] or values[0] or UNASSIGNED, ""
    if dimension == "sub_activity":
        name = values[1] or values[0] or UNASSIGNED
        return values[0] or UNASSIGNED, name, values[2]
    if dimension == "party":
        name = values[1] or values[2] or UNASSIGNED
        detail = values[2] if values[2] and values[2] != name else ""
        return values[0] or values[2] or UNASSIGNED, name, detail
    if dimension == "rate_source":
        return values[0] or UNASSIGNED, RATE_SOURCE_LABELS.get(values[0], values[0] or UNASSIGNED), ""
    if dimension == "currency":
        factor = Decimal(values[1] or "1")
        return values[0] or UNASSIGNED, values[0] or UNASSIGNED, f"1 {values[0] or '?'} = {factor:,.6f} standard"
    # item
    group = values[0] or ""
    name = values[2] or values[1] or UNASSIGNED
    return values[1] or UNASSIGNED, name, group


def _factor_rows(
    db: Session,
    lines: Any,
    dimension: str,
    *,
    currency: str,
    total: Decimal,
    planned_lookup: Any = None,
    native: bool = False,
) -> list[DailyCostFactorRow]:
    """Group the ledger by one factor. Every grouping column is a stored column."""
    columns = [getattr(lines.c, name) for name in FACTOR_COLUMNS[dimension]]
    amount = lines.c.amount if native else lines.c.standard_amount
    rows = db.execute(
        select(*columns, func.sum(amount).label("total"), func.sum(lines.c.quantity).label("quantity"))
        .select_from(lines)
        .group_by(*columns)
    ).all()
    grouped = [(tuple(str(value or "") for value in row[:-2]), Decimal(row[-2] or 0), Decimal(row[-1] or 0)) for row in rows]
    grouped.sort(key=lambda row: (-row[1], row[0]))
    result: list[DailyCostFactorRow] = []
    for key, amount_value, quantity in grouped:
        code, name, detail = _factor_row_labels(dimension, list(key))
        planned = planned_lookup(list(key)) if planned_lookup else None
        result.append(DailyCostFactorRow(
            key="|".join(key), code=code, name=name, detail=detail,
            amount=_money(amount_value),
            planned=_money(planned) if planned is not None else None,
            balance=_money(planned - amount_value) if planned is not None else None,
            share=(amount_value / total * Decimal("100")).quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP) if total > 0 else Decimal("0.00"),
            quantity=quantity,
        ))
    return result


def _party_factor_rows(
    db: Session,
    organization_id: str,
    well_id: str,
    lines: Any,
    *,
    currency: str,
    total: Decimal,
    date_from: date | None,
    date_to: date | None,
    include_draft: bool,
) -> list[DailyCostFactorRow]:
    """The ledger cut by responsible party, with booking and liability separated.

    A service is always *booked* by the vendor that charges it, whatever the
    reason for the work: a provider that stood by for 24 hours is paid for 24
    hours. Responsibility is a second, different question. When a line is
    classified NPT or UPA, the responsible party recorded on the Well
    Sub-activity carries the exposure — the unplanned hours and the cost of
    them — even though the invoice still goes to the charging vendor. That is
    the 24-hour service from provider A whose 14 unplanned hours were caused by
    provider B: A is booked for 24 hours, B owns the 14-hour UPA exposure.

    ``amount`` stays the booked value so the rows reconcile with the ledger;
    ``npt_amount``/``upa_amount``/``responsible_amount`` and the day counts
    carry the attribution. Both sides are reported for every party, so a
    provider that caused the delay is never hidden behind the one that billed.
    """
    booked = db.execute(
        select(
            lines.c.vendor_code,
            lines.c.vendor_name,
            func.sum(lines.c.standard_amount),
            func.sum(lines.c.quantity),
        )
        .select_from(lines)
        .group_by(lines.c.vendor_code, lines.c.vendor_name)
    ).all()
    responsible_expr = func.coalesce(
        func.nullif(lines.c.sub_activity_party, ""),
        func.nullif(lines.c.party_name, ""),
        func.nullif(lines.c.vendor_name, ""),
        UNASSIGNED,
    )
    attribution = db.execute(
        select(
            responsible_expr.label("party"),
            lines.c.classification,
            func.sum(lines.c.standard_amount),
        )
        .select_from(lines)
        .where(lines.c.classification.in_(("NPT", "UPA")))
        .group_by(responsible_expr, lines.c.classification)
    ).all()

    # Operational days: the same deduplicated service hours / 24 the dashboard
    # uses, keyed by date, sheet, activity, sub-activity, section, phase and the
    # responsible party, so simultaneous services never double the duration.
    from app.services.operational_time import ONE_TIME_SERVICE_CATEGORIES, hours_to_days

    component_query = (
        select(
            DailyCostEntry.cost_date, DailyCostEntry.id,
            DailyCostServiceLine.classification, DailyCostServiceLine.activity_id,
            DailyCostServiceLine.sub_activity_id, DailyCostServiceLine.hole_section_id,
            DailyCostServiceLine.phase_id, DailyCostServiceRateItem.charging_basis,
            DailyCostServiceRateItem.charge_category, DailyCostServiceRateItem.quantity_unit,
            DailyCostServiceRateItem.quantity, DailyCostServiceLine.sub_activity_party_snapshot,
            DailyCostServiceLine.party_name, DailyCostServiceLine.vendor_name_snapshot,
        )
        .select_from(DailyCostServiceLine)
        .join(DailyCostEntry, DailyCostServiceLine.entry_id == DailyCostEntry.id)
        .join(DailyCostServiceRateItem, DailyCostServiceRateItem.service_line_id == DailyCostServiceLine.id)
        .where(
            DailyCostServiceLine.organization_id == organization_id,
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.well_id == well_id,
            DailyCostEntry.is_deleted.is_(False),
            DailyCostServiceLine.classification.in_(("NPT", "UPA")),
        )
    )
    legacy_query = (
        select(
            DailyCostEntry.cost_date, DailyCostEntry.id,
            DailyCostServiceLine.classification, DailyCostServiceLine.activity_id,
            DailyCostServiceLine.sub_activity_id, DailyCostServiceLine.hole_section_id,
            DailyCostServiceLine.phase_id, DailyCostServiceLine.charging_basis,
            DailyCostServiceLine.charge_category, DailyCostServiceLine.quantity_unit,
            DailyCostServiceLine.quantity, DailyCostServiceLine.sub_activity_party_snapshot,
            DailyCostServiceLine.party_name, DailyCostServiceLine.vendor_name_snapshot,
        )
        .select_from(DailyCostServiceLine)
        .join(DailyCostEntry, DailyCostServiceLine.entry_id == DailyCostEntry.id)
        .where(
            DailyCostServiceLine.organization_id == organization_id,
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.well_id == well_id,
            DailyCostEntry.is_deleted.is_(False),
            DailyCostServiceLine.classification.in_(("NPT", "UPA")),
            ~exists(select(1).where(DailyCostServiceRateItem.service_line_id == DailyCostServiceLine.id)),
        )
    )
    if not include_draft:
        component_query = component_query.where(DailyCostEntry.status == "submitted")
        legacy_query = legacy_query.where(DailyCostEntry.status == "submitted")
    if date_from is not None:
        component_query = component_query.where(DailyCostEntry.cost_date >= date_from)
        legacy_query = legacy_query.where(DailyCostEntry.cost_date >= date_from)
    if date_to is not None:
        component_query = component_query.where(DailyCostEntry.cost_date <= date_to)
        legacy_query = legacy_query.where(DailyCostEntry.cost_date <= date_to)
    day_rows = db.execute(union_all(component_query, legacy_query)).all()
    allocation_hours: dict[tuple[Any, ...], Decimal] = {}
    for (
        cost_date, entry_key, classification, activity, sub_activity, section, phase,
        charging_basis, charge_category, quantity_unit, quantity, sub_party, party, vendor,
    ) in day_rows:
        if (
            charging_basis != "Day Rate"
            or charge_category in ONE_TIME_SERVICE_CATEGORIES
            or quantity_unit != "hours"
        ):
            continue
        owner = str(sub_party or party or vendor or UNASSIGNED)
        allocation = (
            cost_date, entry_key, str(classification), activity or "", sub_activity or "",
            section or "", phase or "", owner,
        )
        hours = Decimal(str(quantity or 0))
        allocation_hours[allocation] = max(allocation_hours.get(allocation, Decimal("0")), hours)
    party_hours: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    for allocation, hours in allocation_hours.items():
        party_hours[(allocation[-1], allocation[2])] += hours

    rows: dict[str, dict[str, Any]] = {}

    def party_row(name: str) -> dict[str, Any]:
        key = name or UNASSIGNED
        if key not in rows:
            rows[key] = {
                "code": "", "booked": Decimal("0"), "quantity": Decimal("0"),
                "npt": Decimal("0"), "upa": Decimal("0"),
                "npt_days": Decimal("0"), "upa_days": Decimal("0"),
            }
        return rows[key]

    for vendor_code, vendor_name, amount, quantity in booked:
        label = str(vendor_name or "")
        row = party_row(label)
        if not row["code"]:
            row["code"] = str(vendor_code or "")
        row["booked"] += Decimal(amount or 0)
        row["quantity"] += Decimal(quantity or 0)
    for party, classification, amount in attribution:
        row = party_row(str(party or UNASSIGNED))
        if str(classification) == "NPT":
            row["npt"] += Decimal(amount or 0)
        else:
            row["upa"] += Decimal(amount or 0)
    for (party, classification), hours in party_hours.items():
        row = party_row(party)
        if classification == "NPT":
            row["npt_days"] += hours_to_days(hours)
        else:
            row["upa_days"] += hours_to_days(hours)

    result: list[DailyCostFactorRow] = []
    for name, value in sorted(rows.items(), key=lambda item: (-item[1]["booked"], item[0])):
        exposure = value["npt"] + value["upa"]
        if value["booked"] and exposure:
            role = "Books the cost and carries the NPT/UPA exposure"
        elif exposure:
            role = "Responsible party for NPT/UPA — not billed by this party"
        elif value["booked"]:
            role = "Service provider / vendor that books the cost"
        else:
            role = "No vendor or responsible party recorded"
        result.append(DailyCostFactorRow(
            key=name,
            code=value["code"] or ("" if value["booked"] else "UNASSIGNED"),
            name=name,
            detail=role,
            amount=_money(value["booked"]),
            planned=None,
            balance=None,
            share=(
                (value["booked"] / total * Decimal("100")).quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)
                if total > 0 else Decimal("0.00")
            ),
            quantity=value["quantity"],
            booked_amount=_money(value["booked"]),
            responsible_amount=_money(exposure),
            npt_amount=_money(value["npt"]),
            upa_amount=_money(value["upa"]),
            npt_days=value["npt_days"].quantize(PROGRESS_DAY_QUANT, rounding=ROUND_HALF_UP),
            upa_days=value["upa_days"].quantize(PROGRESS_DAY_QUANT, rounding=ROUND_HALF_UP),
        ))
    return result


def well_cost_report(
    db: Session, organization_id: str, well_id: str, *,
    date_from: date | None = None, date_to: date | None = None, include_draft: bool = True,
    scope: str | None = None,
) -> list[DailyCostDayOut]:
    """Return every persisted section, including empty sheets, in date order."""
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="The start date must not be after the end date")
    if scope is not None and scope not in ("drilling", "completion"):
        raise HTTPException(status_code=422, detail="Scope must be 'drilling' or 'completion'")
    well = db.scalar(select(Well).where(
        Well.id == well_id, Well.organization_id == organization_id, Well.is_deleted.is_(False),
    ))
    if well is None:
        raise HTTPException(status_code=404, detail="Well not found in this workspace")
    query = select(DailyCostEntry.id).where(
        DailyCostEntry.organization_id == organization_id, DailyCostEntry.well_id == well_id,
        DailyCostEntry.is_deleted.is_(False), DailyCostEntry.cost_date <= (date_to or wat_today()),
    )
    if scope in ("drilling", "completion"):
        query = query.join(Afe, DailyCostEntry.afe_id == Afe.id).where(Afe.configuration_scope == scope)
    if date_from:
        query = query.where(DailyCostEntry.cost_date >= date_from)
    if not include_draft:
        query = query.where(DailyCostEntry.status == "submitted")
    entry_ids = db.scalars(query.order_by(DailyCostEntry.cost_date, DailyCostEntry.afe_id, DailyCostEntry.id)).all()
    # One shared cache: the whole register reads the same milestones and plan days.
    progress_cache: dict = {}
    return [get_day(db, organization_id, entry_id, progress_cache=progress_cache) for entry_id in entry_ids]


def _effective_sow_map(db: Session, organization_id: str, afe_ids: list[str], *,
                       as_of: date | None = None) -> dict[str, Any]:
    """Fail closed on lookup failure. A failed query cannot certify an original budget."""
    from app.models.sow_adjustment import AfeSowAdjustment

    if not afe_ids:
        return {}
    stmt = select(AfeSowAdjustment).where(
        AfeSowAdjustment.organization_id == organization_id,
        AfeSowAdjustment.afe_id.in_(afe_ids),
        AfeSowAdjustment.status == "approved",
    )
    if as_of is not None:
        stmt = stmt.where(AfeSowAdjustment.approved_at <= afe_service._funding_cutoff(as_of))
    effective = {}
    for row in db.scalars(stmt.order_by(AfeSowAdjustment.revision_number.desc())):
        effective.setdefault(row.afe_id, row)
    return effective


def _effective_plan_map_for_well(db: Session, organization_id: str, well_id: str, *,
                                  as_of: date | None = None) -> dict[str, Any]:
    """Use the same reporting cutoff as SOW funding. A failed lookup cannot certify a baseline."""
    from app.models.sow_adjustment import WellPlanAdjustment

    stmt = select(WellPlanAdjustment).where(
        WellPlanAdjustment.organization_id == organization_id,
        WellPlanAdjustment.well_id == well_id,
        WellPlanAdjustment.status == "approved",
    )
    if as_of is not None:
        stmt = stmt.where(WellPlanAdjustment.approved_at <= afe_service._funding_cutoff(as_of))
    rows = db.scalars(stmt.order_by(WellPlanAdjustment.revision_number.desc()))
    effective: dict[str, Any] = {}
    for row in rows:
        effective.setdefault(row.configuration_scope, row)
    return effective


# ---------------------------------------------------------------------------
# Well progress milestones: Well Spud Date & Time → Progress Completed Date & Time
# ---------------------------------------------------------------------------
# The daily cost register counts actual days from the spud instant — not from
# the first recorded sheet — to the end of the report date, in fractional days
# (spudded 19/10 10:00 hrs, the 19/10 report counts 0.583 days). Once the
# Progress Completed Date & Time is entered it is the final instant of that
# whole progress (drilling operations completion for a drilling well,
# completion operations completion for a completion well): the count stops and
# the difference against the planned days is frozen.

PROGRESS_SCOPES: tuple[str, ...] = ("drilling", "completion")
PROGRESS_SCOPE_LABELS = {"drilling": "Drilling", "completion": "Completion"}
PROGRESS_COMPLETED_LABELS = {
    "drilling": "Drilling operations completion date & time",
    "completion": "Completion operations completion date & time",
}
PROGRESS_DAY_QUANT = Decimal("0.001")
PROGRESS_DATE_FORMAT = "%Y-%m-%d %H:%M"
_SECONDS_PER_DAY = Decimal(86400)


def _fractional_days(delta: timedelta) -> Decimal:
    """Elapsed days at three decimals, half up: 14 hours → 0.583 days."""
    return (Decimal(delta.total_seconds()) / _SECONDS_PER_DAY).quantize(
        PROGRESS_DAY_QUANT, rounding=ROUND_HALF_UP
    )


def _progress_datetime_text(value: datetime | None) -> str:
    return value.strftime(PROGRESS_DATE_FORMAT) if value else "—"


def _progress_wat_naive(value: datetime) -> datetime:
    """Normalize an incoming instant to the progress columns' naive WAT convention.

    The browser sends timezone-aware ISO timestamps (UTC); progress columns and
    report-date boundaries intentionally store/compare site-entered WAT wall
    time without a timezone. Naive API values are already in that convention.
    """
    from app.core.time import WAT

    if value.tzinfo is None or value.utcoffset() is None:
        return value
    return value.astimezone(WAT).replace(tzinfo=None)


def _progress_now() -> datetime:
    """Naive WAT (UTC+1:00) now, comparable with stored progress milestones."""
    from app.core.time import wat_now

    return wat_now().replace(tzinfo=None)


def _reject_future_milestone(value: datetime, label: str) -> None:
    value = _progress_wat_naive(value)
    if value > _progress_now() + timedelta(days=1):
        raise HTTPException(
            status_code=422,
            detail=f"The {label} cannot be in the future. Enter the date & time the operation actually happened.",
        )


def _progress_planned_days(
    db: Session, organization_id: str, well: Well, scope: str, cache: dict | None = None, *, as_of: date | None = None,
) -> Decimal:
    """Planned days of one scope: an approved plan adjustment replaces the configured phase days."""
    if cache is not None and ("planned", well.id, scope, as_of) in cache:
        return cache[("planned", well.id, scope, as_of)]
    plan_map = (cache or {}).get(("plan_map", well.id, as_of))
    if plan_map is None:
        plan_map = _effective_plan_map_for_well(db, organization_id, well.id, as_of=as_of)
        if cache is not None:
            cache[("plan_map", well.id, as_of)] = plan_map
    adjustment = plan_map.get(scope)
    if adjustment is not None:
        days = _rate(Decimal(adjustment.planned_days_after))
    else:
        sections = well.sections_for_scope(scope)
        if as_of is not None and scope == "drilling":
            from app.services.sow_adjustment import original_drilling_grids

            original = original_drilling_grids(db, organization_id, [well.id], afe_service._funding_cutoff(as_of))
            sections = original.get(well.id, sections)
        days = _rate(sum((Decimal(p.days) for s in sections for p in s.phases), Decimal("0")))
    if cache is not None:
        cache[("planned", well.id, scope, as_of)] = days
    return days


def _well_progress_row(
    db: Session, organization_id: str, well: Well, scope: str, *, as_of: date | None, cache: dict | None = None,
) -> DailyCostWellProgress:
    """One scope's milestones counted to its last cost sheet (or exact completion)."""
    spud: datetime | None = getattr(well, f"{scope}_spud_at")
    completed: datetime | None = getattr(well, f"{scope}_progress_completed_at")
    milestone_label: str = getattr(well, f"{scope}_milestone_label", "") or ""
    planned_days = _progress_planned_days(db, organization_id, well, scope, cache, as_of=as_of)
    actual_days: Decimal | None = None
    days_variance: Decimal | None = None
    # An open scope counts through the last sheet, a closed one to its exact completion.
    end = completed
    if spud is not None and end is None and as_of is not None:
        end = datetime.combine(as_of + timedelta(days=1), dt_time.min)
    if spud is not None and end is not None:
        actual_days = _fractional_days(end - spud) if end > spud else Decimal("0.000")
        days_variance = (actual_days - planned_days).quantize(PROGRESS_DAY_QUANT, rounding=ROUND_HALF_UP)
    return DailyCostWellProgress(
        scope=scope,  # type: ignore[arg-type]
        scope_label=PROGRESS_SCOPE_LABELS[scope],
        progress_label=PROGRESS_COMPLETED_LABELS[scope],
        spud_at=spud,
        progress_completed_at=completed,
        milestone_label=milestone_label,
        is_completed=completed is not None,
        planned_days=planned_days,
        actual_days=actual_days,
        days_variance=days_variance,
        as_of_date=as_of,
        basis="spud" if actual_days is not None else "",
    )


def _entry_progress_row(db: Session, entry: DailyCostEntry, cache: dict | None = None) -> DailyCostWellProgress | None:
    """The sheet's progress row: its AFE scope, counted to the sheet's cost date."""
    well = entry.well
    if well is None:
        return None
    scope = entry.afe.configuration_scope if entry.afe else "drilling"
    return _well_progress_row(db, entry.organization_id, well, scope, as_of=entry.cost_date, cache=cache)


def _latest_cost_dates_by_scope(
    db: Session, organization_id: str, well_id: str,
) -> dict[str, date]:
    """Latest active daily-sheet date for each AFE configuration scope."""
    return {
        str(scope or "drilling"): last_date
        for scope, last_date in db.execute(
            select(Afe.configuration_scope, func.max(DailyCostEntry.cost_date))
            .join(Afe, Afe.id == DailyCostEntry.afe_id)
            .where(
                DailyCostEntry.organization_id == organization_id,
                DailyCostEntry.well_id == well_id,
                DailyCostEntry.is_deleted.is_(False),
                Afe.organization_id == organization_id,
            )
            .group_by(Afe.configuration_scope)
        ).all()
        if last_date is not None
    }


PROGRESS_DAY_BASIS_SPUD = "spud"
PROGRESS_DAY_BASIS_COST_DATES = "cost_dates"


def _scope_window_end(
    spud: datetime | None,
    completed: datetime | None,
    last_cost_date: date | None,
    date_to: date | None,
) -> tuple[datetime | None, str | None]:
    """End instant of one scope's progress and the basis the count rests on.

    A recorded Progress Completed Date & Time freezes the count at that instant;
    otherwise the end is the end of the latest daily-cost date in the window.
    Without a spud instant the only honest duration left is the number of
    recorded cost dates, which the caller reports as ``cost_dates`` so a page
    can say so instead of quietly presenting a sheet count as elapsed days.
    """
    if completed is not None and (date_to is None or completed.date() <= date_to):
        return completed, PROGRESS_DAY_BASIS_SPUD
    if last_cost_date is not None:
        return datetime.combine(last_cost_date + timedelta(days=1), dt_time.min), (
            PROGRESS_DAY_BASIS_SPUD if spud is not None else PROGRESS_DAY_BASIS_COST_DATES
        )
    return None, None


def progress_days_for_wells(
    db: Session,
    organization_id: str,
    wells: Sequence[Well],
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    include_draft: bool = True,
    afe_id: str = "",
) -> dict[str, dict[str, Any]]:
    """Exact fractional actual days per well and configuration scope.

    Actual days are elapsed time from the Well Spud Date & Time to the end of
    the last cost date in the window (or the Progress Completed Date & Time),
    at three decimals — the same basis the NPT/UPA day counts use. The number
    of daily sheets is deliberately *not* the duration: fourteen sheets can
    cover 13.4 days when the spud happened part-way through the first day.

    Wells without a spud instant fall back to their recorded cost dates and
    report ``basis = "cost_dates"``; callers must label that fallback rather
    than claim elapsed precision it does not have.
    """
    result: dict[str, dict[str, Any]] = {}
    if not wells:
        return result
    well_ids = [well.id for well in wells]
    query = (
        select(
            DailyCostEntry.well_id,
            Afe.configuration_scope,
            func.max(DailyCostEntry.cost_date),
            func.count(func.distinct(DailyCostEntry.cost_date)),
        )
        .join(Afe, Afe.id == DailyCostEntry.afe_id)
        .where(
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.well_id.in_(well_ids),
            DailyCostEntry.is_deleted.is_(False),
            Afe.organization_id == organization_id,
        )
        .group_by(DailyCostEntry.well_id, Afe.configuration_scope)
    )
    if afe_id:
        query = query.where(DailyCostEntry.afe_id == afe_id)
    if not include_draft:
        query = query.where(DailyCostEntry.status == "submitted")
    if date_from is not None:
        query = query.where(DailyCostEntry.cost_date >= date_from)
    if date_to is not None:
        query = query.where(DailyCostEntry.cost_date <= date_to)
    last_dates: dict[tuple[str, str], date] = {}
    recorded_days: dict[tuple[str, str], int] = {}
    for well_key, scope, last_date, days in db.execute(query).all():
        key = (str(well_key), str(scope or "drilling"))
        if last_date is not None:
            last_dates[key] = last_date
        recorded_days[key] = int(days or 0)

    for well in wells:
        scopes: dict[str, dict[str, Any]] = {}
        total = Decimal("0.000")
        counted = 0
        bases: set[str] = set()
        for scope in PROGRESS_SCOPES:
            key = (well.id, scope)
            spud: datetime | None = getattr(well, f"{scope}_spud_at")
            completed: datetime | None = getattr(well, f"{scope}_progress_completed_at")
            last_date = last_dates.get(key)
            recorded = recorded_days.get(key, 0)
            end, basis = _scope_window_end(spud, completed, last_date, date_to)
            days: Decimal | None = None
            if basis == PROGRESS_DAY_BASIS_SPUD and end is not None and spud is not None:
                days = _fractional_days(end - spud) if end > spud else Decimal("0.000")
            elif basis == PROGRESS_DAY_BASIS_COST_DATES:
                days = Decimal(recorded).quantize(PROGRESS_DAY_QUANT, rounding=ROUND_HALF_UP)
            if days is not None:
                total += days
                counted += 1
                bases.add(str(basis))
            scopes[scope] = {
                "actual_days": days,
                "basis": basis,
                "spud_at": spud,
                "completed_at": completed,
                "as_of_date": last_date,
                "recorded_days": recorded,
            }
        overall_basis = None
        if bases:
            overall_basis = bases.pop() if len(bases) == 1 else "mixed"
        result[well.id] = {
            "scopes": scopes,
            "actual_days": total if counted else None,
            "basis": overall_basis,
            "recorded_days": sum(row["recorded_days"] for row in scopes.values()),
        }
    return result


def _afe_actual_days(
    first: date | None,
    last: date | None,
    progress: dict[str, Any] | None,
) -> tuple[Decimal | None, str | None]:
    """One AFE's exact share of elapsed time, clipped to its own cost dates.

    An AFE may cover only part of a scope, so its days run from the later of the
    spud instant and its first cost date to the earlier of the scope's end and
    the end of its last cost date. Without a spud instant the span stays a
    recorded-date count and is labelled as such.
    """
    if first is None or last is None:
        return None, None
    spud = (progress or {}).get("spud_at")
    completed = (progress or {}).get("completed_at")
    if spud is None:
        return (
            Decimal((last - first).days + 1).quantize(PROGRESS_DAY_QUANT, rounding=ROUND_HALF_UP),
            PROGRESS_DAY_BASIS_COST_DATES,
        )
    start = max(spud, datetime.combine(first, dt_time.min))
    scope_progress = progress or {}
    if scope_progress.get("basis") == PROGRESS_DAY_BASIS_SPUD:
        scope_end, _ = _scope_window_end(spud, completed, scope_progress.get("as_of_date"), None)
    else:
        scope_end = None
    end = min(
        datetime.combine(last + timedelta(days=1), dt_time.min),
        scope_end if scope_end is not None else datetime.max,
    )
    if end <= start:
        return Decimal("0.000"), PROGRESS_DAY_BASIS_SPUD
    return _fractional_days(end - start), PROGRESS_DAY_BASIS_SPUD


def _progress_report_for_well(
    db: Session, organization_id: str, well: Well, *, as_of: date | None = None, cache: dict | None = None,
) -> DailyCostWellProgressReport:
    cache = cache if cache is not None else {}
    as_of_by_scope = ({scope: as_of for scope in PROGRESS_SCOPES}
                      if as_of is not None else _latest_cost_dates_by_scope(db, organization_id, well.id))
    return DailyCostWellProgressReport(
        well_id=well.id, well_code=well.well_code, well_name=well.well_name,
        scopes=[
            _well_progress_row(db, organization_id, well, scope, as_of=as_of_by_scope.get(scope), cache=cache)
            for scope in PROGRESS_SCOPES
        ],
    )


def progress_overview(
    db: Session,
    organization_id: str,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    include_draft: bool = True,
) -> list[DailyCostWellProgressReport]:
    """Exact progress days for every well that carries daily cost.

    Whole-register pages (well-wise comparisons, analysis tools) need the same
    elapsed-day figure the register shows without one request per well. The
    window narrows the count to the last included cost date, exactly as the
    single-well endpoint does.
    """
    tracked = list(db.scalars(
        select(Well)
        .where(
            Well.organization_id == organization_id,
            Well.is_deleted.is_(False),
            Well.id.in_(
                select(DailyCostEntry.well_id).where(
                    DailyCostEntry.organization_id == organization_id,
                    DailyCostEntry.is_deleted.is_(False),
                )
            ),
        )
        .order_by(Well.well_code)
    ).all())
    if not tracked:
        return []
    days = progress_days_for_wells(
        db, organization_id, tracked, date_from=date_from, date_to=date_to, include_draft=include_draft,
    )
    cache: dict = {}
    reports: list[DailyCostWellProgressReport] = []
    for well in tracked:
        state = (days.get(well.id) or {}).get("scopes") or {}
        rows: list[DailyCostWellProgress] = []
        for scope in PROGRESS_SCOPES:
            entry = state.get(scope) or {}
            planned = _progress_planned_days(db, organization_id, well, scope, cache, as_of=date_to)
            actual = entry.get("actual_days")
            rows.append(DailyCostWellProgress(
                scope=scope,  # type: ignore[arg-type]
                scope_label=PROGRESS_SCOPE_LABELS[scope],
                progress_label=PROGRESS_COMPLETED_LABELS[scope],
                spud_at=entry.get("spud_at"),
                progress_completed_at=entry.get("completed_at"),
                milestone_label=getattr(well, f"{scope}_milestone_label", "") or "",
                is_completed=entry.get("completed_at") is not None,
                planned_days=planned,
                actual_days=actual,
                days_variance=(
                    (actual - planned).quantize(PROGRESS_DAY_QUANT, rounding=ROUND_HALF_UP)
                    if actual is not None else None
                ),
                as_of_date=entry.get("as_of_date"),
                basis=str(entry.get("basis") or ""),
            ))
        reports.append(DailyCostWellProgressReport(
            well_id=well.id, well_code=well.well_code, well_name=well.well_name, scopes=rows,
        ))
    return reports


def well_progress_report(
    db: Session, organization_id: str, well_id: str, *, as_of: date | None = None,
) -> DailyCostWellProgressReport:
    """Milestones and day counts for both progresses of one well."""
    well = db.scalar(select(Well).where(
        Well.id == well_id, Well.organization_id == organization_id, Well.is_deleted.is_(False),
    ))
    if well is None:
        raise HTTPException(status_code=404, detail="Well not found in this workspace")
    return _progress_report_for_well(db, organization_id, well, as_of=as_of)


def update_well_progress(
    db: Session, organization_id: str, well_id: str, data: DailyCostWellProgressUpdate,
    user: User, request: Request | None, *, as_of: date | None = None,
    may_edit_milestone: bool | None = None,
) -> DailyCostWellProgressReport:
    """Enter or edit the register's milestones; the spud date can only be edited, never cleared.

    ``may_edit_milestone`` is the API layer's RBAC verdict for
    ``ops-report:milestone-edit`` (owner or capability). ``None`` skips the
    check (internal callers / legacy tests); ``False`` forbids editing the
    instant after first set. A label-only change never needs it.
    """
    try:
        with _WRITE_LOCK:
            well = db.scalar(select(Well).where(
                Well.id == well_id, Well.organization_id == organization_id, Well.is_deleted.is_(False),
            ))
            if well is None:
                raise HTTPException(status_code=404, detail="Well not found in this workspace")
            _lock_row_id(db, Well, Well.id == well.id, Well.organization_id == organization_id)
            db.refresh(well)
            # Package B §3.1: spud / progress milestones are locked while the
            # scope is Upcoming, Final review or Completed; recording them
            # never activates the scope (Start is a dedicated permission).
            _enforce_well_operation(well, data.scope, "amend_progress", purpose="editing spud / progress")
            attr_spud = f"{data.scope}_spud_at"
            attr_completed = f"{data.scope}_progress_completed_at"
            attr_label = f"{data.scope}_milestone_label"
            scope_label = PROGRESS_SCOPE_LABELS[data.scope]
            current_spud: datetime | None = getattr(well, attr_spud)
            current_completed: datetime | None = getattr(well, attr_completed)
            current_label: str = getattr(well, attr_label, "") or ""
            fields_set = data.model_fields_set

            new_spud = current_spud
            spud_changed = False
            if "spud_at" in fields_set:
                if data.spud_at is None:
                    raise HTTPException(
                        status_code=422,
                        detail="The Well Spud Date & Time cannot be cleared once entered. Edit it instead — "
                               "the actual days recalculate from the edited date & time.",
                    )
                new_spud = _progress_wat_naive(data.spud_at).replace(second=0, microsecond=0)
                _reject_future_milestone(new_spud, "Well Spud Date & Time")
                spud_changed = new_spud != current_spud
                if spud_changed and current_spud is not None and may_edit_milestone is False:
                    raise HTTPException(
                        status_code=403,
                        detail="Permission denied. Editing the milestone date & time after it is set needs ops-report:milestone-edit.",
                    )
            elif current_spud is None and data.progress_completed_at is not None:
                # The label can be saved before the spud date; a completion
                # instant cannot, because there would be nothing to count from.
                raise HTTPException(
                    status_code=422,
                    detail="Enter the Well Spud Date & Time first — actual days count from the spud instant, "
                           "not from the first daily cost sheet.",
                )

            new_completed = current_completed
            completed_changed = False
            if "progress_completed_at" in fields_set:
                new_completed = (
                    _progress_wat_naive(data.progress_completed_at)
                    if data.progress_completed_at is not None else None
                )
                completed_changed = new_completed != current_completed
                if new_completed is not None:
                    _reject_future_milestone(new_completed, "Progress Completed Date & Time")
            if new_spud is None and new_completed is not None:
                raise HTTPException(
                    status_code=422,
                    detail="Enter the Well Spud Date & Time before the Progress Completed Date & Time; "
                           "actual days count from the spud instant.",
                )
            if new_spud is not None and new_completed is not None and new_completed < new_spud:
                raise HTTPException(
                    status_code=422,
                    detail="The Progress Completed Date & Time cannot be before the Well Spud Date & Time.",
                )

            # The printed report wording is saved once here, so it never has to
            # be retyped for every print. Blank restores the default wording.
            new_label = current_label
            label_changed = False
            if data.milestone_label is not None:
                new_label = data.milestone_label.strip()[:80]
                label_changed = new_label != current_label
            elif spud_changed and "(date-only legacy)" in current_label.lower():
                # The timestamp has now been reviewed/corrected, so the migration
                # marker no longer describes the origin. This is part of the
                # permitted instant edit, not a separate label permission change.
                new_label = re.sub(
                    r"\s*\(date-only legacy\)", "", current_label, flags=re.IGNORECASE
                ).strip()
                label_changed = new_label != current_label

            if not spud_changed and not completed_changed and not label_changed:
                return _progress_report_for_well(db, organization_id, well, as_of=as_of)

            setattr(well, attr_spud, new_spud)
            setattr(well, attr_completed, new_completed)
            setattr(well, attr_label, new_label)
            # Package B §3.1: recording a spud never activates a scope; the
            # well-lifecycle operation policy above already denied spud edits
            # on closed/Upcoming scopes. The scope is Started deliberately in
            # Rig & Well Management with the dedicated permission.
            tracking_note = ""
            db.flush()

            label = f"{well.well_code} · {scope_label.lower()} progress"
            if spud_changed and current_spud is None:
                summary = (f"Set the Well Spud Date & Time for {well.well_code} ({scope_label.lower()}) to "
                           f"{_progress_datetime_text(new_spud)}; actual days now count from the spud instant"
                           f"{tracking_note}")
            elif spud_changed:
                summary = (f"Edited the Well Spud Date & Time for {well.well_code} ({scope_label.lower()}) from "
                           f"{_progress_datetime_text(current_spud)} to {_progress_datetime_text(new_spud)}; "
                           f"actual days recalculated from the edited date & time{tracking_note}")
            elif completed_changed and new_completed is not None:
                last_cost_date = _latest_cost_dates_by_scope(db, organization_id, well.id).get(data.scope)
                row = _well_progress_row(db, organization_id, well, data.scope, as_of=last_cost_date)
                summary = (f"Set the {PROGRESS_COMPLETED_LABELS[data.scope]} for {well.well_code} to "
                           f"{_progress_datetime_text(new_completed)}; the day count stopped at "
                           f"{row.actual_days} actual days against {row.planned_days} planned days "
                           f"(difference {row.days_variance})")
            elif completed_changed:
                summary = (f"Removed the {PROGRESS_COMPLETED_LABELS[data.scope]} for {well.well_code}; "
                           "the day count resumed from the spud instant")
            else:
                summary = (f"Set the {scope_label.lower()} milestone label printed on the daily cost report for "
                           f"{well.well_code} to \"{new_label or 'Spud date & time'}\"; the milestone date & time is unchanged")
            if label_changed and (spud_changed or completed_changed):
                summary += f"; printed milestone label is \"{new_label or 'Spud date & time'}\""
            _audit(
                db, user=user, action="update", entity_type="well_progress", entity_id=well.id,
                label=label, summary=summary, request=request,
            )
            report = _progress_report_for_well(db, organization_id, well, as_of=as_of)
            _commit(db)
            return report
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_http_error(error, operation="saving the well progress milestones") from error


def well_cost_summary(
    db: Session,
    organization_id: str,
    well_id: str,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    include_draft: bool = True,
    scope: str | None = None,
) -> DailyCostWellSummary:
    """Cost the whole well: daily run sheet, AFE positions and every captured factor."""
    from app.services import closeout_cost
    from app.models.rig_well import WellCloseout
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="The start date must not be after the end date")
    selected_scope = scope if scope in ("drilling", "completion") else None
    if scope is not None and selected_scope is None:
        raise HTTPException(status_code=422, detail="Scope must be 'drilling' or 'completion'")
    well = db.scalars(
        select(Well).options(joinedload(Well.rig))
        .where(Well.id == well_id, Well.organization_id == organization_id, Well.is_deleted.is_(False))
    ).unique().first()
    if well is None:
        raise HTTPException(status_code=404, detail="Well not found in this workspace")

    entry_stmt = (
        select(DailyCostEntry)
        .options(joinedload(DailyCostEntry.afe), joinedload(DailyCostEntry.baseline))
        .where(
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.well_id == well_id,
            DailyCostEntry.is_deleted.is_(False),
        )
        .order_by(DailyCostEntry.cost_date, DailyCostEntry.id)
    )
    if selected_scope is not None:
        entry_stmt = entry_stmt.join(Afe, DailyCostEntry.afe_id == Afe.id).where(
            Afe.configuration_scope == selected_scope
        )
    entries = list(db.scalars(entry_stmt).unique().all())
    windowed = [
        row for row in entries
        if (date_from is None or row.cost_date >= date_from) and (date_to is None or row.cost_date <= date_to)
        and (include_draft or row.status == "submitted")
    ]
    baseline_ids = {row.baseline_id for row in entries}
    baselines = list(db.scalars(
        select(DailyCostBaseline).options(
            selectinload(DailyCostBaseline.budget_lines), selectinload(DailyCostBaseline.well_sections)
        ).where(DailyCostBaseline.organization_id == organization_id, DailyCostBaseline.id.in_(baseline_ids))
    ).unique().all()) if baseline_ids else []
    currencies = {row.standard_currency for row in baselines} | {row.standard_currency for row in entries}
    if len(currencies) > 1:
        raise HTTPException(status_code=409, detail=(
            "This well has AFEs in different standard currencies. Combined totals are not valid. "
            "Open individual daily sheets or print the well costing sheet for separate AFE/currency totals."
        ))
    currency = next(iter(currencies), "")

    afe_options: list[DailyCostAfeOption] = []
    for afe in sorted({row.afe_id: row.afe for row in entries}.values(), key=lambda row: row.afe_code):
        entry_rows = [row for row in entries if row.afe_id == afe.id]
        planned_total = sum(
            (Decimal(baseline.total_amount) for baseline in baselines if baseline.afe_id == afe.id), Decimal("0")
        )
        afe_options.append(DailyCostAfeOption(
            id=afe.id, well_id=afe.well_id, afe_code=afe.afe_code, afe_name=afe.afe_name,
            afe_type=afe.afe_type, status=afe.status, configuration_scope=afe.configuration_scope,
            standard_currency=entry_rows[0].standard_currency if entry_rows else currency,
            total_cost=planned_total, estimate_saved_at=afe.estimate_saved_at,
            display_name=f"{afe.afe_code} — {afe.afe_name} · {entry_rows[0].standard_currency if entry_rows else currency} {planned_total:,.3f}",
        ))

    # ---- SOW adjustments ----------------------------------------------------
    # The locked baselines above stay the original plan. Approved adjustments
    # revise the plan alongside them; only currency-matching adjustments apply.
    sow_map = _effective_sow_map(db, organization_id, [option.id for option in afe_options], as_of=date_to)
    plan_map = _effective_plan_map_for_well(db, organization_id, well_id, as_of=date_to)
    afe_scope = {row.afe_id: (row.afe.configuration_scope if row.afe else "drilling") for row in entries}
    adjusted_by_afe: dict[str, Decimal] = {}
    for option in afe_options:
        adjustment = sow_map.get(option.id)
        if (adjustment is not None and adjustment.well_id == well_id
                and adjustment.configuration_scope == option.configuration_scope
                and adjustment.standard_currency == option.standard_currency):
            adjusted_by_afe[option.id] = _money(Decimal(adjustment.adjusted_total))

    raw_lines = _line_union(
        organization_id, well_id, date_from=date_from, date_to=date_to, include_draft=include_draft, scope=selected_scope
    )
    raw_line_count = int(db.execute(select(func.count()).select_from(raw_lines)).scalar() or 0)
    raw_totals_by_group = {
        str(row[0] or ""): Decimal(row[1] or 0)
        for row in db.execute(
            select(raw_lines.c.cost_group, func.sum(raw_lines.c.standard_amount))
            .select_from(raw_lines)
            .group_by(raw_lines.c.cost_group)
        ).all()
    }
    services = raw_totals_by_group.get("Services", Decimal("0"))
    raw_consumables = raw_totals_by_group.get("Consumables", Decimal("0"))
    consumables = raw_consumables
    tangibles = raw_totals_by_group.get("Tangibles", Decimal("0"))
    other_expenses = raw_totals_by_group.get("Other Expenses", Decimal("0"))
    raw_actual_total = _money(services + raw_consumables + tangibles + other_expenses)
    # ---- LIH Cost Register ---------------------------------------------------
    # The manual LIH register is read as its own block. Only entries recorded in
    # this well's comparison currency are added, so unlike currencies are never
    # summed; anything left out is reported as a warning.
    lih_by_currency = lih_cost_service.lih_totals_by_currency(
        db, organization_id, well_id, date_from=date_from, date_to=date_to,
    )
    lih_total, lih_lines, lih_entries = lih_cost_service.lih_totals_for_well(
        db, organization_id, well_id, date_from=date_from, date_to=date_to, currency=currency,
    )
    lih_by_afe = lih_cost_service.lih_totals_by_afe(
        db, organization_id, well_id, date_from=date_from, date_to=date_to, currency=currency,
    )
    lih_by_day = lih_cost_service.lih_totals_by_day(
        db, organization_id, well_id, date_from=date_from, date_to=date_to, currency=currency,
    )
    lih_excluded = {
        code or "Currency not specified": _money(amount)
        for code, amount in lih_by_currency.items() if code != currency and amount
    }

    # Other expenses start at zero rather than being absent, so the cost-group cut
    # shows an explicit "nothing was budgeted, this was deducted" balance.
    planned_by_group: dict[str, Decimal] = {"Other Expenses": Decimal("0")}
    for baseline in baselines:
        planned_by_group["Services"] = planned_by_group.get("Services", Decimal("0")) + Decimal(baseline.services_total)
        planned_by_group["Consumables"] = planned_by_group.get("Consumables", Decimal("0")) + Decimal(baseline.consumables_total)
        planned_by_group["Tangibles"] = planned_by_group.get("Tangibles", Decimal("0")) + Decimal(baseline.tangibles_total)
    planned_days_by_scope = closeout_cost.scope_days(baselines, afe_scope)
    planned_days = sum(planned_days_by_scope.values(), Decimal("0"))
    planned_total = _money(sum(planned_by_group.values(), Decimal("0")))

    # Revised plan: per-AFE adjusted totals replace the locked baseline totals
    # for AFEs with an approved, currency-matching adjustment.
    adjusted_planned: Decimal | None = None
    if adjusted_by_afe:
        adjusted_total = Decimal("0")
        for baseline in baselines:
            if baseline.afe_id in adjusted_by_afe:
                adjusted_total += adjusted_by_afe[baseline.afe_id]
            else:
                adjusted_total += Decimal(baseline.total_amount)
        adjusted_planned = _money(adjusted_total)

    # Revised planned days: per-scope adjusted totals replace the locked
    # baseline days for scopes with an approved plan adjustment.
    adjusted_planned_days: Decimal | None = None
    if any(scope in plan_map for scope in planned_days_by_scope):
        adjusted_days = Decimal("0")
        for scope, days in planned_days_by_scope.items():
            if scope in plan_map:
                adjusted_days += Decimal(plan_map[scope].planned_days_after)
            else:
                adjusted_days += days
        adjusted_planned_days = _rate(adjusted_days)

    # ---- mud chemicals reconciliation ---------------------------------------
    # Mud Cost Analysis reconciles each section independently. Whenever a
    # reconciled mud cost exists for a section, it replaces the raw daily Mud
    # Chemicals spend across Consumables, Total Actual, AFE Balance, % Used,
    # run-sheet days, factor breakdowns and budget reconciliation. Sections
    # that cannot be reconciled keep their recorded actual cost.
    mud_window_to = date_to or (max((row.cost_date for row in windowed), default=date.today()))
    mud_resolved: _ResolvedMudReconciliation | None = None
    mud_warnings: list[DailyCostWarnings] = []
    mud_reconciliation: DailyCostMudReconciliation | None = None
    actual_mud_chemicals = Decimal("0.00")
    reconciled_mud_cost = Decimal("0.00")
    comparison_mud_cost = Decimal("0.00")
    if entries:
        mud_resolved = _resolve_well_mud_reconciliation(
            db,
            organization_id,
            well,
            currency=currency,
            date_from=date_from,
            date_to=mud_window_to,
            include_draft=include_draft,
            scope=selected_scope,
        )
        actual_mud_chemicals = mud_resolved.actual_mud_chemicals
        reconciled_mud_cost = mud_resolved.reconciled_mud_cost
        comparison_mud_cost = mud_resolved.comparison_mud_cost
        mud_warnings.extend(mud_resolved.warnings)
        reconciliation = mud_resolved.reconciliation
        if reconciliation is not None:
            notes: list[str] = []
            if mud_resolved.available:
                notes.append("The final comparison uses the reconciled mud chemicals cost; the recorded actual remains visible.")
            if reconciliation.unconfigured_section_count:
                notes.append(
                    f"{reconciliation.unconfigured_section_count} section(s) have no mud configuration and remain at actual cost."
                )
            mud_reconciliation = DailyCostMudReconciliation(
                available=mud_resolved.available,
                currency=currency,
                actual_cost=actual_mud_chemicals,
                reconciled_cost=reconciled_mud_cost,
                unreconciled_actual_cost=mud_resolved.unreconciled_actual_cost,
                comparison_cost=comparison_mud_cost,
                adjustment=mud_resolved.adjustment,
                planned_cost=reconciliation.total_planned_cost,
                latest_cost_per_bbl=reconciliation.latest_cost_per_bbl,
                latest_cost_per_bbl_section=reconciliation.latest_cost_per_bbl_section,
                latest_cost_per_bbl_date=reconciliation.latest_cost_per_bbl_date,
                configured_section_count=reconciliation.configured_section_count,
                unconfigured_section_count=reconciliation.unconfigured_section_count,
                sections=[
                    DailyCostMudSectionReconciliation(
                        section_id=row.section_id,
                        section_label=row.section_label,
                        mud_type=row.mud_type,
                        mud_type_label=row.mud_type_label,
                        is_configured=row.is_configured,
                        is_wbm=row.is_wbm,
                        currency=row.currency,
                        base_rate=row.base_rate,
                        planned_cost=row.planned_cost,
                        actual_cost=row.actual_cost,
                        reconciled_cost=row.reconciled_cost,
                        cost_per_bbl=row.cost_per_bbl,
                        consumption_losses=row.consumption_losses,
                        adjustment=row.adjustment,
                        remarks=row.remarks,
                    )
                    for row in reconciliation.sections
                ],
                note=" ".join(notes) or (
                    "No section has both a mud type and reconcilable quantities; the comparison keeps actual mud cost."
                ),
            )
            if reconciliation.unconfigured_section_count:
                mud_warnings.append(DailyCostWarnings(
                    code="mud-sections-unconfigured", severity="info",
                    message=(
                        f"{reconciliation.unconfigured_section_count} mud section(s) have no mud type configured. "
                        "Their mud chemicals remain at the recorded actual cost in the comparison."
                    ),
                ))
            if mud_reconciliation.available and mud_reconciliation.adjustment != 0:
                mud_warnings.append(DailyCostWarnings(
                    code="mud-cost-reconciled", severity="info",
                    message=(
                        f"Mud chemicals compare at {currency} {comparison_mud_cost:,.3f} reconciled "
                        f"(recorded actual {currency} {actual_mud_chemicals:,.3f}; "
                        f"adjustment {currency} {mud_reconciliation.adjustment:,.3f})."
                    ),
                ))

    has_mud_reconciliation = bool(mud_resolved is not None and mud_resolved.available)
    # ---- Services & Consumables cost reconciliation (overlay) -------
    cost_recon = cost_reconciliation_service.resolve_well_cost_reconciliation(
        db,
        organization_id,
        well_id,
        scope=selected_scope,
        currency=currency,
        date_from=date_from,
        date_to=date_to,
        include_draft=include_draft,
    )
    has_cost_reconciliation = bool(cost_recon.summaries)
    extra_factor_rows: list[dict[str, Any]] = []
    if has_mud_reconciliation and mud_resolved is not None:
        extra_factor_rows.extend(mud_resolved.factor_mud_rows)
    if cost_recon.facts:
        extra_factor_rows.extend(_recon_fact_to_union_row(f) for f in cost_recon.facts)

    if has_mud_reconciliation and mud_resolved is not None:
        lines = _line_union(
            organization_id,
            well_id,
            date_from=date_from,
            date_to=date_to,
            include_draft=include_draft,
            scope=selected_scope,
            exclude_mud_sections=mud_resolved.reconciled_section_keys,
        )
    else:
        lines = raw_lines

    if extra_factor_rows or (has_mud_reconciliation and mud_resolved is not None):
        factor_lines = _line_union(
            organization_id,
            well_id,
            date_from=date_from,
            date_to=date_to,
            include_draft=include_draft,
            scope=selected_scope,
            exclude_mud_sections=mud_resolved.reconciled_section_keys if (has_mud_reconciliation and mud_resolved is not None) else None,
            extra_mud_rows=extra_factor_rows or None,
        )
    else:
        factor_lines = raw_lines

    # Services split by the activity classification of each daily line. The cost
    # report prints actual under Planned, UPA and NPT beside the whole group.
    classification_by_group: dict[tuple[str, str], Decimal] = {}
    for row in db.execute(
        select(factor_lines.c.cost_group, factor_lines.c.classification, func.sum(factor_lines.c.standard_amount))
        .select_from(factor_lines).group_by(factor_lines.c.cost_group, factor_lines.c.classification)
    ).all():
        classification_by_group[(str(row[0] or ""), str(row[1] or ""))] = Decimal(row[2] or 0)
    services_actual_planned = classification_by_group.get(("Services", "Planned"), Decimal("0"))
    services_actual_upa = classification_by_group.get(("Services", "UPA"), Decimal("0"))
    services_actual_npt = classification_by_group.get(("Services", "NPT"), Decimal("0"))
    upa = _money(sum((
        Decimal(row[0] or 0) for row in db.execute(
            select(func.sum(factor_lines.c.standard_amount))
            .select_from(factor_lines)
            .where(factor_lines.c.classification == "UPA")
        ).all()
    ), Decimal("0")))
    npt = _money(sum((
        Decimal(row[0] or 0) for row in db.execute(
            select(func.sum(factor_lines.c.standard_amount))
            .select_from(factor_lines)
            .where(factor_lines.c.classification == "NPT")
        ).all()
    ), Decimal("0")))

    raw_services = _money(services)
    service_recon_adj = _money(cost_recon.services_delta_standard)
    consumable_recon_adj = _money(cost_recon.consumables_delta_standard)
    cost_recon_adj = _money(cost_recon.total_delta_standard)
    mud_adj = _money(comparison_mud_cost - actual_mud_chemicals)
    total_recon_adj = _money(mud_adj + cost_recon_adj)
    has_any_reconciliation = has_mud_reconciliation or has_cost_reconciliation

    comparison_services = _money(raw_services + service_recon_adj)
    comparison_consumables = _money(
        raw_consumables - actual_mud_chemicals + comparison_mud_cost + consumable_recon_adj
    )
    comparison_actual = _money(raw_actual_total + total_recon_adj)
    if has_any_reconciliation:
        services = comparison_services
        consumables = comparison_consumables
        actual_total = comparison_actual
    else:
        actual_total = raw_actual_total

    # LIH is added to the actual cost and deducted from the AFE amount explicitly.
    raw_actual_including_lih = _money(raw_actual_total + lih_total)
    actual_including_lih = _money(actual_total + lih_total)
    comparison_actual_including_lih = _money(comparison_actual + lih_total)
    effective_budget = adjusted_planned if adjusted_planned is not None else planned_total
    comparison_balance = _money(effective_budget - comparison_actual)
    comparison_balance_including_lih = _money(effective_budget - lih_total - comparison_actual)
    comparison_used = (
        (comparison_actual / effective_budget * Decimal("100")).quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)
        if effective_budget > 0 else Decimal("0.00")
    )
    comparison_used_including_lih = (
        (comparison_actual_including_lih / effective_budget * Decimal("100")).quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)
        if effective_budget > 0 else Decimal("0.00")
    )
    comparison_adjusted_balance = (
        _money(adjusted_planned - comparison_actual) if adjusted_planned is not None else None
    )
    comparison_adjusted_balance_including_lih = (
        _money(adjusted_planned - lih_total - comparison_actual) if adjusted_planned is not None else None
    )

    # ---- daily run sheet -----------------------------------------------------
    per_day: dict[date, dict[str, Any]] = {}
    for row in db.execute(
        select(lines.c.cost_date, lines.c.cost_group, func.sum(lines.c.standard_amount))
        .select_from(lines).group_by(lines.c.cost_date, lines.c.cost_group).order_by(lines.c.cost_date)
    ).all():
        day = per_day.setdefault(row[0], {
            "Services": Decimal("0"), "Consumables": Decimal("0"), "Tangibles": Decimal("0"),
            "Other Expenses": Decimal("0"),
            "UPA": Decimal("0"), "NPT": Decimal("0"), "usd_total": Decimal("0"), "sheets": set(), "statuses": set(),
        })
        day[row[1]] = Decimal(row[2] or 0)
    for row in db.execute(
        select(lines.c.cost_date, lines.c.classification, func.sum(lines.c.standard_amount))
        .select_from(lines).where(lines.c.classification.in_(("UPA", "NPT")))
        .group_by(lines.c.cost_date, lines.c.classification)
    ).all():
        per_day[row[0]][row[1]] = Decimal(row[2] or 0)
    for entry in windowed:
        day = per_day.setdefault(entry.cost_date, {
            "Services": Decimal("0"), "Consumables": Decimal("0"), "Tangibles": Decimal("0"),
            "Other Expenses": Decimal("0"),
            "UPA": Decimal("0"), "NPT": Decimal("0"), "usd_total": Decimal("0"), "sheets": set(), "statuses": set(),
        })
        day["usd_total"] = Decimal(day.get("usd_total", Decimal("0"))) + Decimal(entry.total_cost_usd)
        day["sheets"].add(entry.id)
        day["statuses"].add(entry.status)
    if has_mud_reconciliation and mud_resolved is not None:
        for d_key, recon_day_val in mud_resolved.day_reconciled_cost.items():
            if recon_day_val == 0 and d_key not in per_day:
                continue
            day = per_day.setdefault(d_key, {
                "Services": Decimal("0"), "Consumables": Decimal("0"), "Tangibles": Decimal("0"),
                "Other Expenses": Decimal("0"),
                "UPA": Decimal("0"), "NPT": Decimal("0"), "usd_total": Decimal("0"),
                "sheets": set(), "statuses": {"submitted"},
            })
            day["Consumables"] = Decimal(day["Consumables"]) + recon_day_val
        for d_key, usd_adj_val in mud_resolved.day_adjustment_usd.items():
            if usd_adj_val == 0 and d_key not in per_day:
                continue
            day = per_day.setdefault(d_key, {
                "Services": Decimal("0"), "Consumables": Decimal("0"), "Tangibles": Decimal("0"),
                "Other Expenses": Decimal("0"),
                "UPA": Decimal("0"), "NPT": Decimal("0"), "usd_total": Decimal("0"),
                "sheets": set(), "statuses": {"submitted"},
            })
            day["usd_total"] = Decimal(day.get("usd_total", Decimal("0"))) + usd_adj_val
    raw_day_totals: dict[date, Decimal] = defaultdict(lambda: Decimal("0"))
    for entry in windowed:
        raw_day_totals[entry.cost_date] += Decimal(entry.total_cost)
    day_recon_adj_map: dict[date, Decimal] = defaultdict(lambda: Decimal("0"))
    day_lump_sum_adj_map: dict[date, Decimal] = defaultdict(lambda: Decimal("0"))
    day_lump_sum_tangibles_map: dict[date, Decimal] = defaultdict(lambda: Decimal("0"))
    if has_mud_reconciliation and mud_resolved is not None:
        for d_key, m_adj_val in mud_resolved.day_adjustment.items():
            day_recon_adj_map[d_key] += Decimal(m_adj_val)
    for fact in cost_recon.facts:
        d_std = Decimal(fact.delta_standard)
        d_usd = Decimal(fact.delta_usd)
        if d_std == 0 and d_usd == 0 and fact.cost_date not in per_day:
            continue
        day = per_day.setdefault(fact.cost_date, {
            "Services": Decimal("0"), "Consumables": Decimal("0"), "Tangibles": Decimal("0"),
            "Other Expenses": Decimal("0"),
            "UPA": Decimal("0"), "NPT": Decimal("0"), "usd_total": Decimal("0"),
            "sheets": set(), "statuses": {"submitted" if fact.status == "finalized" else "draft"},
        })
        day[fact.cost_group] = Decimal(day[fact.cost_group]) + d_std
        if fact.classification == "UPA":
            day["UPA"] = Decimal(day["UPA"]) + d_std
        elif fact.classification == "NPT":
            day["NPT"] = Decimal(day["NPT"]) + d_std
        day["usd_total"] = Decimal(day.get("usd_total", Decimal("0"))) + d_usd
        day_recon_adj_map[fact.cost_date] += d_std
        if fact.is_lump_sum:
            day_lump_sum_adj_map[fact.cost_date] += d_std
            if str(fact.cost_group or "") == "Tangibles":
                day_lump_sum_tangibles_map[fact.cost_date] += d_std
    lifetime = [r for r in entries if (include_draft or r.status == "submitted")
                and (date_to is None or r.cost_date <= date_to)]
    priced, _ = closeout_cost.priced_lines(db, organization_id, well_id, selected_scope, include_draft, date_to)
    one_time_by_entry = dict(db.execute(
        select(DailyCostOtherExpenseLine.entry_id, func.sum(DailyCostOtherExpenseLine.standard_amount))
        .where(DailyCostOtherExpenseLine.organization_id == organization_id,
               DailyCostOtherExpenseLine.entry_id.in_([r.id for r in lifetime]),
               DailyCostOtherExpenseLine.expense_type.in_(closeout_cost.ONE_TIME_TYPES))
        .group_by(DailyCostOtherExpenseLine.entry_id)
    ).all())
    day_one_time = defaultdict(Decimal)
    day_labels = defaultdict(set)
    for entry in windowed:
        day_one_time[entry.cost_date] += one_time_by_entry.get(entry.id, 0)
        day_labels[entry.cost_date].add(f"{afe_scope[entry.afe_id].title()} / {entry.afe_code_snapshot}")
    for fact in cost_recon.facts:
        if fact.is_lump_sum and fact.cost_group != "Tangibles":
            day_one_time[fact.cost_date] += fact.delta_standard
    _, summary_day_depths, _ = resolve_actual_depths(
        db,
        organization_id,
        well_ids=[well_id],
        date_from=date_from,
        date_to=date_to,
    )
    cumulative = Decimal("0")
    cumulative_usd = Decimal("0")
    cumulative_lih = Decimal("0")
    daily: list[DailyCostDailyRow] = []
    for day_date in sorted(per_day):
        values = per_day[day_date]
        total = _money(
            values["Services"] + values["Consumables"] + values["Tangibles"] + values["Other Expenses"]
        )
        day_usd = _money(Decimal(values.get("usd_total", Decimal("0"))))
        cumulative = _money(cumulative + total)
        cumulative_usd = _money(cumulative_usd + day_usd)
        day_lih = lih_by_day.get(day_date, Decimal("0.00"))
        cumulative_lih = _money(cumulative_lih + day_lih)
        statuses = values["statuses"]
        day_depth = summary_day_depths.get((well_id, day_date))
        daily.append(DailyCostDailyRow(
            cost_date=day_date,
            recurring=_money(total - values["Tangibles"] - day_one_time[day_date]),
            one_time=_money(day_one_time[day_date]), funding_labels=sorted(day_labels[day_date]),
            services=_money(values["Services"]), consumables=_money(values["Consumables"]),
            tangibles=_money(values["Tangibles"]), other_expenses=_money(values["Other Expenses"]),
            total=total,
            upa=_money(values["UPA"]), npt=_money(values["NPT"]), cumulative=cumulative,
            budget_balance=_money(effective_budget - cumulative),
            lih=day_lih,
            cumulative_including_lih=_money(cumulative + cumulative_lih),
            budget_balance_including_lih=_money(effective_budget - cumulative - cumulative_lih),
            sheets=len(values["sheets"]),
            status=("submitted" if statuses == {"submitted"} else "draft" if statuses == {"draft"} else "mixed"),
            adjusted_budget_balance=_money(adjusted_planned - cumulative) if adjusted_planned is not None else None,
            actual_depth=day_depth.actual_depth if day_depth is not None else None,
            total_usd=day_usd,
            cumulative_usd=cumulative_usd,
            raw_total=_money(raw_day_totals.get(day_date, Decimal("0"))),
            reconciliation_adjustment=_money(day_recon_adj_map.get(day_date, Decimal("0"))),
            lump_sum_adjustment=_money(day_lump_sum_adj_map.get(day_date, Decimal("0"))),
            lump_sum_reconciliation_adjustment=_money(day_lump_sum_adj_map.get(day_date, Decimal("0"))),
            lump_sum_tangibles_adjustment=_money(day_lump_sum_tangibles_map.get(day_date, Decimal("0"))),
            reconciled_total=total,
        ))

    # ---- AFE positions -------------------------------------------------------
    afe_cost_recon_map: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for fact in cost_recon.facts:
        afe_cost_recon_map[fact.afe_id] += Decimal(fact.delta_standard)
    positions: list[DailyCostAfePosition] = []
    for option in afe_options:
        entry_rows = [row for row in windowed if row.afe_id == option.id]
        planned = Decimal("0")
        for baseline in baselines:
            if baseline.afe_id == option.id:
                planned += Decimal(baseline.total_amount)
        raw_afe_actual = _money(sum((Decimal(row.total_cost) for row in entry_rows), Decimal("0")))
        afe_mud_adj = Decimal("0")
        if has_mud_reconciliation and mud_resolved is not None:
            if len(afe_options) == 1:
                afe_mud_adj = mud_resolved.adjustment
            else:
                afe_mud_adj = mud_resolved.afe_adjustment.get(option.id, Decimal("0"))
        afe_cr_adj = _money(afe_cost_recon_map.get(option.id, Decimal("0")))
        actual = _money(raw_afe_actual + afe_mud_adj + afe_cr_adj)
        # total_cost already contains the other expenses, so the balance below is the
        # AFE total net of those deductions; the split is reported alongside it.
        other_for_afe = _money(sum((Decimal(row.other_expenses_total) for row in entry_rows), Decimal("0")))
        lih_for_afe = lih_by_afe.get(option.id, Decimal("0.00"))
        days_recorded = sorted({row.cost_date for row in entry_rows})
        adjusted_for_afe = adjusted_by_afe.get(option.id)
        funded = adjusted_for_afe if adjusted_for_afe is not None else planned
        positions.append(DailyCostAfePosition(
            afe_id=option.id, afe_code=option.afe_code, afe_name=option.afe_name,
            afe_status=option.status, currency=option.standard_currency,
            planned_total=_money(planned), actual=actual,
            raw_actual=raw_afe_actual,
            reconciled_actual=actual,
            mud_cost_adjustment=_money(afe_mud_adj),
            cost_reconciliation_adjustment=afe_cr_adj,
            total_reconciliation_adjustment=_money(afe_mud_adj + afe_cr_adj),
            other_expenses=other_for_afe,
            lih_cost=lih_for_afe,
            actual_including_lih=_money(actual + lih_for_afe),
            afe_available=_money(funded - lih_for_afe),
            balance=_money(funded - actual),
            balance_including_lih=_money(funded - lih_for_afe - actual),
            over_budget=actual + lih_for_afe > funded, sheets=len(entry_rows), days_recorded=len(days_recorded),
            first_day=days_recorded[0] if days_recorded else None,
            last_day=days_recorded[-1] if days_recorded else None,
            adjusted_planned_total=adjusted_for_afe,
            adjusted_balance=(
                _money(adjusted_for_afe - lih_for_afe - actual) if adjusted_for_afe is not None else None
            ),
            has_adjustment=adjusted_for_afe is not None,
        ))

    allowances_by_afe = {
        b.afe_id: _report_allowances(db, b, sow_map[b.afe_id] if b.afe_id in adjusted_by_afe else None)
        for b in baselines
    }
    if adjusted_by_afe:
        for group in TRACKED_COST_GROUPS:
            planned_by_group[group] = sum((row.planned_amount for rows in allowances_by_afe.values()
                                           for row in rows if row.cost_group == group), Decimal(0))

    # ---- factors -------------------------------------------------------------
    section_planned: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    for baseline in baselines:
        section_labels = {
            section.hole_section_id: (section.section_code_snapshot, section.section_name_snapshot)
            for section in baseline.well_sections
        }
        for budget_line in allowances_by_afe[baseline.afe_id]:
            label = section_labels.get(budget_line.section_id or "", (None, None))
            if label[0]:
                section_planned[(label[0], label[1] or label[0])] += Decimal(budget_line.planned_amount)

    def planned_by_group_lookup(values: list[str]) -> Decimal | None:
        return planned_by_group.get(values[0])

    def planned_by_section_lookup(values: list[str]) -> Decimal | None:
        return section_planned.get((values[0], values[1] or values[0])) if values[0] else None

    factors = [
        DailyCostFactorGroup(
            dimension="cost_group", label=FACTOR_LABELS["cost_group"], currency=currency, total=effective_budget,
            rows=_factor_rows(db, factor_lines, "cost_group", currency=currency, total=actual_total,
                              planned_lookup=planned_by_group_lookup),
        ),
        DailyCostFactorGroup(
            dimension="classification", label=FACTOR_LABELS["classification"], currency=currency, total=actual_total,
            rows=_factor_rows(db, factor_lines, "classification", currency=currency, total=actual_total),
        ),
        DailyCostFactorGroup(
            dimension="section", label=FACTOR_LABELS["section"], currency=currency, total=actual_total,
            rows=_factor_rows(db, factor_lines, "section", currency=currency, total=actual_total,
                              planned_lookup=planned_by_section_lookup),
        ),
        DailyCostFactorGroup(
            dimension="phase", label=FACTOR_LABELS["phase"], currency=currency, total=actual_total,
            rows=_factor_rows(db, factor_lines, "phase", currency=currency, total=actual_total),
        ),
        DailyCostFactorGroup(
            dimension="activity", label=FACTOR_LABELS["activity"], currency=currency, total=actual_total,
            rows=_factor_rows(db, factor_lines, "activity", currency=currency, total=actual_total),
        ),
        DailyCostFactorGroup(
            dimension="sub_activity", label=FACTOR_LABELS["sub_activity"], currency=currency, total=actual_total,
            rows=_factor_rows(db, factor_lines, "sub_activity", currency=currency, total=actual_total),
        ),
        DailyCostFactorGroup(
            dimension="party", label=FACTOR_LABELS["party"], currency=currency, total=actual_total,
            rows=_party_factor_rows(
                db, organization_id, well_id, factor_lines,
                currency=currency, total=actual_total,
                date_from=date_from, date_to=date_to, include_draft=include_draft,
            ),
        ),
        DailyCostFactorGroup(
            dimension="rate_source", label=FACTOR_LABELS["rate_source"], currency=currency, total=actual_total,
            rows=_factor_rows(db, factor_lines, "rate_source", currency=currency, total=actual_total),
        ),
        DailyCostFactorGroup(
            dimension="item", label=FACTOR_LABELS["item"], currency=currency, total=actual_total,
            rows=_factor_rows(db, factor_lines, "item", currency=currency, total=actual_total),
        ),
        DailyCostFactorGroup(
            dimension="currency", label=FACTOR_LABELS["currency"], currency=currency, total=actual_total,
            rows=_factor_rows(db, factor_lines, "currency", currency=currency, total=actual_total, native=True),
        ),
    ]

    # LIH cost has no activity, section or phase, so it is only added to the
    # cost-group cut. It is shown as its own group with no AFE allowance.
    if lih_total:
        cost_group_factor = next((group for group in factors if group.dimension == "cost_group"), None)
        if cost_group_factor is not None:
            factor_base = _money(actual_total + lih_total)
            cost_group_factor.total = factor_base
            cost_group_factor.rows.append(DailyCostFactorRow(
                key="lih",
                code="LIH",
                name="LIH Cost Register",
                detail="No AFE allowance · deducted from the AFE total",
                amount=lih_total,
                planned=Decimal("0.00"),
                balance=_money(-lih_total),
                share=(
                    (lih_total / factor_base * Decimal("100")).quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)
                    if factor_base > 0 else Decimal("0.00")
                ),
                quantity=Decimal(lih_lines),
            ))
            cost_group_factor.rows.sort(key=lambda row: (-row.amount, row.code))

    # ---- budget reconciliation ----------------------------------------------
    budget_rows = db.execute(
        select(
            lines.c.budget_key, lines.c.cost_group, func.sum(lines.c.standard_amount),
            func.sum(case((lines.c.classification == "Planned", lines.c.standard_amount), else_=Decimal("0"))),
            func.sum(case((lines.c.classification == "UPA", lines.c.standard_amount), else_=Decimal("0"))),
            func.sum(case((lines.c.classification == "NPT", lines.c.standard_amount), else_=Decimal("0"))),
        )
        .select_from(lines).group_by(lines.c.budget_key, lines.c.cost_group)
    ).all()
    actual_by_key = {str(row[0] or ""): Decimal(row[2] or 0) for row in budget_rows}
    # Cost recorded on the last report day, split out of the cumulative column so
    # the printed report shows "up to last day", "this day" and the total.
    report_day = max(list(per_day.keys()), default=max((row.cost_date for row in windowed), default=None))
    today_rows = db.execute(
        select(lines.c.budget_key, func.sum(lines.c.standard_amount))
        .select_from(lines)
        .where(lines.c.cost_date == report_day)
        .group_by(lines.c.budget_key)
    ).all() if report_day is not None else []
    actual_today_by_key = {str(row[0] or ""): _money(row[1] or 0) for row in today_rows}
    class_by_key = {
        str(row[0] or ""): (
            Decimal(row[3] or 0), Decimal(row[4] or 0), Decimal(row[5] or 0),
        )
        for row in budget_rows
    }
    group_by_key = {str(row[0] or ""): str(row[1] or "Services") for row in budget_rows}
    planned_by_key: dict[str, Decimal] = {}
    meta: dict[str, DailyCostBaselineBudgetLine] = {}
    # Reporting group to print for every planned service allowance, resolved from
    # Master Data so the report groups services exactly like the AFE estimate.
    report_groups: dict[str, str] = {}
    for baseline in baselines:
        report_groups.update(
            _service_report_groups(db, organization_id, allowances_by_afe[baseline.afe_id], baseline.service_rates)
        )
        for budget_line in allowances_by_afe[baseline.afe_id]:
            key = f"{budget_line.budget_kind}:{budget_line.item_key}"
            planned_by_key[key] = planned_by_key.get(key, Decimal("0")) + Decimal(budget_line.planned_amount)
            meta.setdefault(key, budget_line)
    unplanned_codes: dict[tuple[str, str], str] = {}
    unplanned_names: dict[tuple[str, str], str] = {}
    unplanned_groups: dict[tuple[str, str], str] = {}
    for row in db.execute(
        select(
            lines.c.cost_group, lines.c.budget_key,
            # PostgreSQL rejects ungrouped projections (SQLite silently picks an
            # arbitrary row), so the representative item, activity and party labels are
            # aggregated. min() keeps the same one-label-per-budget-key shape and
            # makes the chosen label deterministic on every dialect.
            func.min(lines.c.item_code), func.min(lines.c.item_name),
            func.min(lines.c.activity_name), func.min(lines.c.party_name),
            func.min(lines.c.service_group),
        )
        .select_from(lines)
        .where(lines.c.budget_key.like("unplanned:%"))
        .group_by(lines.c.cost_group, lines.c.budget_key)
    ).all():
        group_key = (str(row[0]), str(row[1]))
        item_code = str(row[2] or "").strip()
        item_name = str(row[3] or "").strip()
        unplanned_codes[group_key] = item_code
        # Preserve the actual used item's name (especially for unbudgeted tangibles,
        # services, and consumables) instead of obscuring it behind a generic label.
        unplanned_names[group_key] = (
            item_name
            or item_code
            or f"Unbudgeted {row[0].lower()} — {row[4] or row[5] or UNASSIGNED}"
        )
        unplanned_groups[group_key] = str(row[6] or "")

    summary_mud_key: str | None = None
    if has_mud_reconciliation and mud_resolved is not None:
        summary_mud_key = (
            "consumable_category:Mud Chemicals"
            if "consumable_category:Mud Chemicals" in planned_by_key
            else "mud_reconciliation:consumable_category:Mud Chemicals"
        )
        unplanned_mud_group_key = ("Consumables", "unplanned:consumable_category:Mud Chemicals")
        if unplanned_mud_group_key in unplanned_names:
            unplanned_names[unplanned_mud_group_key] = f"{unplanned_names[unplanned_mud_group_key]} (unplanned)"
        actual_by_key[summary_mud_key] = actual_by_key.get(summary_mud_key, Decimal("0")) + reconciled_mud_cost
        today_mud_val = (
            mud_resolved.day_reconciled_cost.get(report_day, Decimal("0")) if report_day is not None else Decimal("0")
        )
        actual_today_by_key[summary_mud_key] = _money(
            actual_today_by_key.get(summary_mud_key, Decimal("0")) + today_mud_val
        )
        cur_p, cur_u, cur_n = class_by_key.get(summary_mud_key, (Decimal("0"),) * 3)
        class_by_key[summary_mud_key] = (cur_p + reconciled_mud_cost, cur_u, cur_n)
        group_by_key[summary_mud_key] = "Consumables"
        if summary_mud_key not in planned_by_key:
            unplanned_codes[("Consumables", summary_mud_key)] = "BULK-MUD-CHEMICALS"
            unplanned_names[("Consumables", summary_mud_key)] = "Mud Chemicals"

    summary_cr_adj: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    summary_cr_modes: dict[str, set[str]] = defaultdict(set)
    summary_cr_raw: dict[str, Decimal] = {}
    summary_cr_raw_today: dict[str, Decimal] = {}
    for fact in cost_recon.facts:
        f_key = fact.budget_key
        if (fact.item_kind == "mud_section" and summary_mud_key and not fact.unplanned_section_id
                and (fact.scope, fact.hole_section_id) in mud_resolved.reconciled_section_keys):
            f_key = summary_mud_key
        if f_key not in summary_cr_raw:
            summary_cr_raw[f_key] = _money(actual_by_key.get(f_key, Decimal("0")))
            summary_cr_raw_today[f_key] = _money(actual_today_by_key.get(f_key, Decimal("0")))
        d_std = Decimal(fact.delta_standard)
        actual_by_key[f_key] = actual_by_key.get(f_key, Decimal("0")) + d_std
        if report_day is not None and fact.cost_date == report_day:
            actual_today_by_key[f_key] = _money(actual_today_by_key.get(f_key, Decimal("0")) + d_std)
        cur_p, cur_u, cur_n = class_by_key.get(f_key, (Decimal("0"),) * 3)
        if fact.classification == "UPA":
            class_by_key[f_key] = (cur_p, cur_u + d_std, cur_n)
        elif fact.classification == "NPT":
            class_by_key[f_key] = (cur_p, cur_u, cur_n + d_std)
        else:
            class_by_key[f_key] = (cur_p + d_std, cur_u, cur_n)
        group_by_key.setdefault(f_key, fact.cost_group)
        if f_key not in planned_by_key:
            g_pair = (fact.cost_group, f_key)
            unplanned_codes.setdefault(g_pair, fact.item_code or "")
            unplanned_names.setdefault(g_pair, fact.item_name or f"Reconciled {fact.cost_group.lower()}")
            unplanned_groups.setdefault(g_pair, fact.service_group or "")
        summary_cr_adj[f_key] += d_std
        summary_cr_modes[f_key].add(fact.mode)

    unplanned_live_groups = _live_unplanned_service_groups(
        db, organization_id, (key for _, key in unplanned_groups)
    )
    budget_lines: list[DailyCostBudgetComparison] = []
    all_summary_keys = set(planned_by_key) | set(actual_by_key)
    if summary_mud_key is not None:
        all_summary_keys.add(summary_mud_key)
    for key in sorted(all_summary_keys, key=lambda value: -abs(actual_by_key.get(value, Decimal("0")))):
        budget_line = meta.get(key)
        if budget_line is not None:
            group = budget_line.cost_group
            code, name, kind = budget_line.item_code_snapshot, budget_line.item_name_snapshot, budget_line.budget_kind
            service_group = report_groups.get(key, budget_line.service_group)
        else:
            group = group_by_key.get(key, "Services")
            kind = "consumable_category" if key.endswith("consumable_category:Mud Chemicals") else (key.split(":", 1)[0] if key else "unplanned")
            code = unplanned_codes.get((str(group), key), "" if key.startswith("unplanned:") else key.split(":", 1)[-1][:50])
            name = unplanned_names.get((str(group), key), f"Unbudgeted {str(group).lower()}")
            service_group = unplanned_live_groups.get(key) or unplanned_groups.get((str(group), key), "")
        planned_value = planned_by_key.get(key)
        actual_value = _money(actual_by_key.get(key, Decimal("0")))
        split_planned, split_upa, split_npt = class_by_key.get(key, (Decimal("0"),) * 3)
        is_mud_row = summary_mud_key == key
        is_cr_row = key in summary_cr_adj
        cr_modes = summary_cr_modes.get(key, set())
        cr_mode_str = next(iter(cr_modes)) if len(cr_modes) == 1 else ("mixed" if cr_modes else "")
        budget_lines.append(DailyCostBudgetComparison(
            budget_key=key, cost_group=group, budget_kind=kind, item_code=code, item_name=name,
            service_group=service_group,
            planned=_money(planned_value) if planned_value is not None else Decimal("0.00"),
            actual_to_date=actual_value,
            actual_today=actual_today_by_key.get(key, Decimal("0")),
            actual_prior=_money(actual_value - actual_today_by_key.get(key, Decimal("0"))),
            sort_order=budget_line.sort_order if budget_line is not None else 9999,
            balance=_money((planned_value or Decimal("0")) - actual_value),
            is_planned=key in planned_by_key,
            actual_planned=_money(split_planned),
            actual_upa=_money(split_upa),
            actual_npt=_money(split_npt),
            is_mud_reconciled=is_mud_row,
            raw_actual_to_date=(
                actual_mud_chemicals
                if is_mud_row
                else (summary_cr_raw[key] if is_cr_row else None)
            ),
            is_cost_reconciled=is_cr_row,
            cost_reconciliation_mode=cr_mode_str,
            cost_reconciliation_adjustment=_money(summary_cr_adj[key]) if is_cr_row else Decimal("0"),
            raw_actual_today=summary_cr_raw_today[key] if is_cr_row else None,
        ))

    # Tangibles are compared by lump sum (AFE total vs actual total); the
    # per-item rows stay as informational details beneath the group total.
    budget_lines = _tangible_lump_sum_rows(budget_lines)

    # ---- warnings and totals -------------------------------------------------
    warnings: list[DailyCostWarnings] = []
    warnings.extend(mud_warnings)
    tangible_lump_note = _tangible_lump_sum_warning(budget_lines)
    if tangible_lump_note is not None:
        warnings.append(tangible_lump_note)
    if has_cost_reconciliation:
        if cost_recon_adj != 0:
            sign = "+" if cost_recon_adj > 0 else ""
            warnings.append(DailyCostWarnings(
                code="cost-reconciled", severity="info",
                message=(
                    f"Services & Consumables reconciliation overlay applied across "
                    f"{len(cost_recon.summaries)} item(s): {sign}{currency} {cost_recon_adj:,.3f} "
                    f"(Services {currency} {service_recon_adj:,.3f} · Consumables {currency} {consumable_recon_adj:,.3f})."
                ),
            ))
        draft_cr_count = sum(1 for s in cost_recon.summaries if s.status == "draft")
        if include_draft and draft_cr_count:
            warnings.append(DailyCostWarnings(
                code="cost-reconciliation-draft", severity="info",
                message=f"{draft_cr_count} draft cost reconciliation record(s) are included in reconciled figures.",
            ))
        if cost_recon.drift_count:
            warnings.append(DailyCostWarnings(
                code="cost-reconciliation-drift", severity="warning",
                message=(
                    f"{cost_recon.drift_count} reconciled item(s) have recorded daily cost drift since the "
                    "reconciliation was saved. Review in Cost Reconciliation."
                ),
            ))
    for option in afe_options:
        plan = plan_map.get(option.configuration_scope)
        funding = sow_map.get(option.id)
        if plan and (option.id not in adjusted_by_afe or funding.pricing_plan_revision != plan.revision_number):
            warnings.append(DailyCostWarnings(
                code="plan-financial-review", severity="warning",
                message=(f"{option.afe_code} needs financial review for {option.configuration_scope} "
                         f"plan Rev {plan.revision_number}. Comparisons use the last authorized budget."),
            ))
    if actual_total > effective_budget and (effective_budget > 0 or adjusted_planned is not None):
        warnings.append(DailyCostWarnings(
            code="well-over-budget", severity="warning",
            message=f"Actual cost exceeds the effective AFE budget by {currency} {actual_total - effective_budget:,.3f}."))
    over_afe = [row for row in positions if row.over_budget]
    if over_afe:
        warnings.append(DailyCostWarnings(
            code="afe-over-budget", severity="warning",
            message=f"{len(over_afe)} AFE on this well is over its effective budget."))
    if upa or npt:
        warnings.append(DailyCostWarnings(
            code="upa-npt", severity="warning",
            message=f"Unplanned and non-productive charges so far: {currency} {upa + npt:,.3f} "
                    f"(UPA {upa:,.3f} · NPT {npt:,.3f})."))
    if other_expenses:
        warnings.append(DailyCostWarnings(
            code="other-expenses-deducted", severity="warning",
            message=f"Other expenses (LIH, hole problems and similar) so far: {currency} {other_expenses:,.3f}. "
                    "They have no AFE allowance and are deducted from the AFE total above."))
    if lih_total:
        warnings.append(DailyCostWarnings(
            code="lih-cost-deducted", severity="warning",
            message=(
                f"LIH Cost Register: {currency} {lih_total:,.3f} across {lih_entries} day(s) and "
                f"{lih_lines} item(s) is added to the actual cost and deducted explicitly from the AFE "
                f"total. AFE available after LIH: {currency} {_money(effective_budget - lih_total):,.3f}; "
                f"actual cost including LIH: {currency} {actual_including_lih:,.3f}."
            )))
    if lih_excluded:
        warnings.append(DailyCostWarnings(
            code="lih-cost-currency-excluded", severity="info",
            message=(
                "LIH cost recorded in another currency is not added to this "
                f"{currency} comparison: "
                + ", ".join(f"{code} {amount:,.3f}" for code, amount in sorted(lih_excluded.items()))
                + ". Align the register AFE with the well's standard currency."
            )))
    unrated = next((group for group in factors if group.dimension == "rate_source"
                    and any(row.key == "" for row in group.rows)), None)
    if unrated:
        warnings.append(DailyCostWarnings(
            code="unrated-lines", severity="info",
            message="Some daily lines carry no rate source. Review them before closing the well."))
    if not entries:
        warnings.append(DailyCostWarnings(
            code="no-daily-sheets", severity="info",
            message="No daily cost sheet has been started for this well yet."))
    if include_draft:
        draft_count = sum(1 for row in windowed if row.status == "draft")
        if draft_count:
            warnings.append(DailyCostWarnings(
                code="draft-included", severity="info",
                message=f"{draft_count} draft sheet(s) are included in these figures."))

    days = [row.cost_date for row in windowed]
    recorded_days = len(set(days))
    elapsed_days = (max(days) - min(days)).days + 1 if days else 0
    average = _money(actual_total / recorded_days) if recorded_days else Decimal("0.00")
    remaining = effective_budget - actual_total
    days_to_budget = None  # computed below from eligible recurring spend and reserved allowances
    adjusted_balance = _money(adjusted_planned - actual_total) if adjusted_planned is not None else None
    adjusted_used = (
        (actual_total / adjusted_planned * Decimal("100")).quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)
        if adjusted_planned is not None and adjusted_planned > 0
        else None
    )
    # Progress milestones count through the last cost sheet included in this
    # report for each scope. An entered completion timestamp overrides that date
    # inside _well_progress_row and freezes the count at the exact completion time.
    progress_cache: dict = {}
    progress_as_of: dict[str, date] = {}
    for entry in windowed:
        entry_scope = afe_scope.get(entry.afe_id, "drilling")
        if entry_scope not in progress_as_of or entry.cost_date > progress_as_of[entry_scope]:
            progress_as_of[entry_scope] = entry.cost_date
    for cutoff in {*progress_as_of.values(), None}:
        progress_cache[("plan_map", well_id, cutoff)] = plan_map
    active_progress_scopes = (
        (selected_scope,) if selected_scope in ("drilling", "completion") else PROGRESS_SCOPES
    )
    progress_rows = [
        _well_progress_row(db, organization_id, well, progress_scope, as_of=progress_as_of.get(progress_scope), cache=progress_cache)
        for progress_scope in active_progress_scopes
    ]
    spudded_rows = [row for row in progress_rows if row.actual_days is not None]
    spud_actual_days = sum((row.actual_days for row in spudded_rows), Decimal("0.000"))
    spud_days_variance = sum((row.days_variance for row in spudded_rows), Decimal("0.000"))
    totals = DailyCostWellTotals(
        currency=currency, planned=planned_total, actual=actual_total, balance=_money(remaining),
        used_percent=(actual_total / effective_budget * Decimal("100")).quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP) if effective_budget > 0 else Decimal("0.00"),
        services=_money(services), consumables=_money(consumables), tangibles=_money(tangibles),
        other_expenses=_money(other_expenses),
        services_actual_planned=_money(services_actual_planned),
        services_actual_upa=_money(services_actual_upa),
        services_actual_npt=_money(services_actual_npt),
        upa=upa, npt=npt, planned_days=_rate(planned_days), recorded_days=recorded_days,
        elapsed_days=elapsed_days, average_per_day=average, days_to_budget=days_to_budget,
        first_day=min(days) if days else None, last_day=max(days) if days else None,
        sheets=len(windowed),
        draft_sheets=sum(1 for row in windowed if row.status == "draft"),
        submitted_sheets=sum(1 for row in windowed if row.status == "submitted"),
        lines=raw_line_count,
        adjusted_planned=adjusted_planned,
        adjusted_balance=adjusted_balance,
        adjusted_used_percent=adjusted_used,
        adjusted_planned_days=adjusted_planned_days,
        has_adjustment=adjusted_planned is not None or adjusted_planned_days is not None,
        actual_days=spud_actual_days if spudded_rows else None,
        actual_days_basis="spud" if spudded_rows else "recorded",
        spud_actual_days=spud_actual_days if spudded_rows else None,
        spud_days_variance=spud_days_variance if spudded_rows else None,
        raw_actual=raw_actual_total,
        raw_services=raw_services,
        raw_consumables=_money(raw_consumables),
        raw_actual_including_lih=raw_actual_including_lih,
        reconciled_actual=actual_total,
        reconciled_actual_including_lih=actual_including_lih,
        actual_mud_chemicals=actual_mud_chemicals,
        reconciled_mud_cost=_money(reconciled_mud_cost),
        comparison_mud_cost=_money(comparison_mud_cost),
        mud_cost_adjustment=mud_adj,
        service_reconciliation_adjustment=service_recon_adj,
        consumable_reconciliation_adjustment=consumable_recon_adj,
        cost_reconciliation_adjustment=cost_recon_adj,
        total_reconciliation_adjustment=total_recon_adj,
        comparison_services=comparison_services,
        has_cost_reconciliation=has_cost_reconciliation,
        has_any_reconciliation=has_any_reconciliation,
        reconciled_items_count=len(cost_recon.summaries),
        lih_cost=lih_total,
        lih_line_count=lih_lines,
        lih_entries=lih_entries,
        afe_available=_money(effective_budget - lih_total),
        actual_including_lih=actual_including_lih,
        comparison_actual_including_lih=comparison_actual_including_lih,
        comparison_balance_including_lih=comparison_balance_including_lih,
        comparison_used_percent_including_lih=comparison_used_including_lih,
        comparison_adjusted_balance_including_lih=comparison_adjusted_balance_including_lih,
        comparison_actual=comparison_actual,
        comparison_consumables=comparison_consumables,
        comparison_balance=comparison_balance,
        comparison_used_percent=comparison_used,
        comparison_adjusted_balance=comparison_adjusted_balance,
        has_mud_reconciliation=bool(mud_reconciliation and mud_reconciliation.available),
    )
    # ---- LIH Cost Register block --------------------------------------------
    lih_day_rows: list[Any] = []
    if lih_entries:
        lih_query = select(LihCostEntry).where(
            LihCostEntry.organization_id == organization_id,
            LihCostEntry.well_id == well_id,
            LihCostEntry.is_deleted.is_(False),
            LihCostEntry.currency == currency,
        )
        if date_from is not None:
            lih_query = lih_query.where(LihCostEntry.cost_date >= date_from)
        if date_to is not None:
            lih_query = lih_query.where(LihCostEntry.cost_date <= date_to)
        lih_day_rows = list(db.scalars(lih_query.order_by(LihCostEntry.cost_date, LihCostEntry.id)).all())
    # Label every AFE that carries an LIH deduction, including one that has no
    # daily sheet yet, so the deduction always names its AFE.
    lih_afe_labels = {
        row.id: row for row in db.scalars(
            select(Afe).where(Afe.organization_id == organization_id, Afe.well_id == well_id)
        ).all()
    }
    lih_summary = DailyCostLihSummary(
        available=bool(lih_entries),
        currency=currency,
        total=lih_total,
        line_count=lih_lines,
        entry_count=lih_entries,
        deductions_by_afe=[
            DailyCostLihDeduction(
                afe_id=afe_id,
                afe_code=lih_afe_labels[afe_id].afe_code if afe_id in lih_afe_labels else "",
                afe_name=lih_afe_labels[afe_id].afe_name if afe_id in lih_afe_labels else "",
                currency=currency,
                lih_cost=amount,
                afes_total=next(
                    (position.planned_total for position in positions if position.afe_id == afe_id), Decimal("0.00")
                ),
            )
            for afe_id, amount in sorted(lih_by_afe.items())
        ],
        days=[
            DailyCostLihDay(
                entry_id=row.id,
                cost_date=row.cost_date,
                afe_id=row.afe_id,
                afe_code=row.afe_code_snapshot,
                currency=row.currency,
                line_count=row.line_count,
                total_cost=_money(row.total_cost),
            )
            for row in lih_day_rows
        ],
    )

    # ---- forecast, out-of-scope spend and the criteria pivot ------------------
    # Package C (§4.1/4.2): one lifecycle decision per scope via
    # well_lifecycle.forecast_policy. The estimate for an Active scope is
    # incurred actual + recurring run rate x remaining planned days + the
    # unbooked tangible allowance (once, only while work remains). Recurring
    # spend excludes net tangible postings and other one-time adjustments
    # (other expenses and non-tangible lump-sum reconciliation deltas), each
    # classified exactly once. Completed scopes are final actuals only:
    # forecast fields stay null, never a manufactured zero. The basis is
    # lifetime-to-as-of (the period start filter does not shrink it), so a
    # filtered view can never revive forecasting for a completed scope.
    effective_planned = adjusted_planned if adjusted_planned is not None else planned_total
    effective_planned_days_total = (
        adjusted_planned_days if adjusted_planned_days is not None else Decimal(planned_days)
    )

    # A period start must never pair lifetime sheets with period-only adjustments.
    lifetime_recon = cost_recon if date_from is None else cost_reconciliation_service.resolve_well_cost_reconciliation(
        db, organization_id, well_id, scope=selected_scope, currency=currency,
        date_to=date_to, include_draft=include_draft,
    )
    lifetime_mud = mud_resolved
    if date_from is not None and lifetime:
        lifetime_mud = _resolve_well_mud_reconciliation(
            db, organization_id, well, currency=currency, date_to=date_to or max(r.cost_date for r in lifetime),
            include_draft=include_draft, scope=selected_scope,
        )
    scope_fact_delta = defaultdict(Decimal)
    tangible_by_afe = defaultdict(Decimal)
    scope_lump_other = defaultdict(Decimal)
    for entry in lifetime:
        tangible_by_afe[entry.afe_id] += priced[entry.id]["tangibles"]
    for fact in lifetime_recon.facts:
        scope_fact_delta[fact.scope] += fact.delta_standard
        if fact.cost_group == "Tangibles":
            tangible_by_afe[fact.afe_id] += fact.delta_standard
        elif fact.is_lump_sum:
            scope_lump_other[fact.scope] += fact.delta_standard
    snapshots = {}
    if date_from is None and date_to is None:
        for signed in db.scalars(select(WellCloseout).where(
            WellCloseout.organization_id == organization_id, WellCloseout.well_id == well_id,
            WellCloseout.currency == currency,
        ).order_by(WellCloseout.revision.desc())):
            snapshots.setdefault(signed.scope, signed)
    progress_by_scope = {row.scope: row for row in progress_rows}

    forecast_scopes: list[DailyCostScopeForecast] = []
    scope_has_basis: list[bool] = []
    live_scope_names = [
        name for name in ("drilling", "completion")
        if not well.scope_is_deleted(name) and (selected_scope is None or name == selected_scope)
    ]
    for scope_name in live_scope_names:
        decision = well_lifecycle.forecast_policy(well, scope_name)
        scope_entries = [r for r in lifetime if afe_scope[r.afe_id] == scope_name]
        scope_baselines = [b for b in baselines if afe_scope[b.afe_id] == scope_name]
        plans = {b.afe_id: closeout_cost.funding(b, sow_map)[1] for b in scope_baselines}
        incurred = sum((sum(priced[r.id].values()) for r in scope_entries), Decimal("0"))
        if lifetime_mud and lifetime_mud.available and plans:
            incurred += (lifetime_mud.adjustment if len(afe_options) == 1 else
                         sum((lifetime_mud.afe_adjustment.get(key, 0) for key in plans), Decimal("0")))
        incurred = _money(incurred + scope_fact_delta[scope_name])
        tangible_booked = _money(sum((tangible_by_afe[key] for key in plans), Decimal("0")))
        other_one_time = scope_lump_other[scope_name] + sum(
            (one_time_by_entry.get(r.id, 0) for r in scope_entries), Decimal("0")
        )
        recurring_total = _money(incurred - tangible_booked - other_one_time)
        operating_dates = {r.cost_date for r in scope_entries
                           if (priced[r.id]["services"] or priced[r.id]["consumables"] or
                               priced[r.id]["other_expenses"] != one_time_by_entry.get(r.id, 0) or
                               not (priced[r.id]["tangibles"] or priced[r.id]["other_expenses"]))}
        scope_effective_planned = _money(sum(
            (adjusted_by_afe.get(b.afe_id, Decimal(b.total_amount)) for b in scope_baselines),
            Decimal("0"),
        ))
        if scope_name in plan_map and scope_name in planned_days_by_scope:
            eff_days = Decimal(plan_map[scope_name].planned_days_after)
        else:
            eff_days = planned_days_by_scope.get(scope_name, Decimal("0"))
        progress_row = progress_by_scope.get(scope_name)
        if progress_row is not None and progress_row.actual_days is not None:
            elapsed_scope = Decimal(progress_row.actual_days)
            basis_scope = "spud"
        else:
            elapsed_scope = Decimal(len({r.cost_date for r in scope_entries}))
            basis_scope = "recorded"
        remaining_scope = max(eff_days - elapsed_scope, Decimal("0"))
        sample_days = (elapsed_scope if basis_scope == "spud" and operating_dates
                       else Decimal(len(operating_dates)))
        state = decision["state"]
        if state == "final" and scope_name in snapshots:
            signed = snapshots[scope_name]
            if signed.evidence_status == "allocated" and signed.actual_total is not None:
                if incurred != signed.actual_total or scope_effective_planned != signed.afe_total:
                    warnings.append(DailyCostWarnings(code="closeout-drift", severity="warning",
                        message=f"{scope_name.title()} ledger differs from signed closeout {signed.revision}. "
                                "The final position uses the signed amounts. Review the underlying entries."))
                incurred = signed.actual_total
                tangible_booked = signed.tangible_booked or Decimal("0")
                if signed.afe_total is not None:
                    scope_effective_planned = signed.afe_total
        estimate: Decimal | None = None
        rate_scope: Decimal | None = None
        allowance_scope: Decimal | None = None
        if state == "projected":
            if sample_days > 0 and eff_days > 0:
                rate_scope = (recurring_total / sample_days).quantize(
                    DECIMAL_QUANT, rounding=ROUND_HALF_UP
                )
                allowance_scope = (
                    closeout_cost.outstanding(plans, tangible_by_afe)
                    if remaining_scope > 0 else Decimal("0")
                )
                estimate = _money(incurred + rate_scope * remaining_scope + allowance_scope)
            else:
                state = "insufficient_data"
        if state == "projected" and estimate is not None:
            note_scope = (
                f"Recurring {currency} {rate_scope:,.3f} per "
                f"{'elapsed day' if basis_scope == 'spud' else 'recorded day'} over "
                f"{_rate(remaining_scope)} planned day(s) still ahead"
                + (f", plus {currency} {allowance_scope:,.3f} unbooked tangible allowance."
                   if allowance_scope else ".")
            )
        elif state == "insufficient_data":
            note_scope = decision["reason"] or (
                "A forecast needs planned days and a recurring operational sample on this scope."
            )
        else:
            note_scope = decision["reason"]
        scope_has_basis.append(bool(scope_baselines or scope_entries))
        forecast_scopes.append(DailyCostScopeForecast(
            scope=scope_name,
            status=decision["status"],
            calculation_state=("projected" if (decision["state"] == "projected" and estimate is not None) else state),
            currency=currency,
            actual=incurred,
            planned_total=scope_effective_planned,
            actual_variance=_money(incurred - scope_effective_planned) if scope_baselines else None,
            forecast_final_cost=estimate,
            forecast_variance=(_money(estimate - scope_effective_planned) if estimate is not None else None),
            forecast_over_budget=(bool(estimate > scope_effective_planned) if estimate is not None else None),
            run_rate=rate_scope,
            recurring_total=recurring_total,
            tangible_booked=tangible_booked,
            tangible_allowance_remaining=allowance_scope,
            planned_days=_rate(eff_days),
            elapsed_days=_rate(elapsed_scope),
            sample_days=_rate(sample_days),
            remaining_planned_days=_rate(remaining_scope),
            basis=basis_scope,
            note=note_scope,
        ))

    active_scope_rows = [r for r in forecast_scopes if r.status == "active"]
    closed_actual = sum(
        (r.actual for r in forecast_scopes if r.calculation_state in ("final", "under_review")),
        Decimal("0"),
    )
    all_active_estimated = bool(active_scope_rows) and all(
        r.forecast_final_cost is not None for r in active_scope_rows
    )
    combined_estimate: Decimal | None = None
    if all_active_estimated:
        combined_estimate = _money(
            closed_actual + sum((r.forecast_final_cost for r in active_scope_rows), Decimal("0"))
        )
    # Scopes with no cost basis (never configured, no sheets) do not block a
    # final/under-review reading of the scopes that do carry cost.
    basis_rows = [
        row for row, has in zip(forecast_scopes, scope_has_basis) if has
    ]
    if not active_scope_rows and basis_rows and all(r.calculation_state == "final" for r in basis_rows):
        top_state = "final"
    elif active_scope_rows:
        top_state = "projected" if all_active_estimated else "partial"
    elif any(r.calculation_state == "under_review" for r in basis_rows):
        top_state = "under_review"
    elif any(r.calculation_state == "final" for r in basis_rows):
        # Some cost-bearing scopes are closed while others lack a basis: partial.
        top_state = "partial"
    elif any(r.calculation_state == "budget_only" for r in forecast_scopes):
        top_state = "budget_only"
    else:
        top_state = "insufficient_data"
    coverage = "complete" if combined_estimate is not None else (
        "partial" if active_scope_rows else "none"
    )
    active_elapsed = sum((r.sample_days for r in active_scope_rows), Decimal("0"))
    active_recurring = sum((r.recurring_total for r in active_scope_rows), Decimal("0"))
    combined_run_rate: Decimal | None = (
        (active_recurring / active_elapsed).quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)
        if active_elapsed > 0 else None
    )
    funded = [r for r in basis_rows if r.calculation_state != "budget_only"]
    position_actual = actual_total
    if funded and date_from is None and date_to is None:
        effective_planned = _money(sum((r.planned_total for r in funded), Decimal("0")))
        position_actual = _money(sum((r.actual for r in funded), Decimal("0")))
    reserved = sum((r.tangible_allowance_remaining or Decimal("0") for r in active_scope_rows), Decimal("0"))
    runway_budget = effective_planned - position_actual - reserved
    days_to_budget = (
        (runway_budget / combined_run_rate).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        if top_state == "projected" and combined_run_rate and combined_run_rate > 0 and runway_budget > 0
        and date_from is None and date_to is None else None
    )
    totals.days_to_budget = days_to_budget
    if top_state == "projected" and combined_estimate is not None:
        forecast_note = (
            f"Projected at {currency} {combined_run_rate:,.3f} recurring spend per day "
            f"over the planned days still ahead, plus unbooked tangible allowances. "
            f"Tangibles and one-time adjustments are excluded from the run rate."
            if combined_run_rate is not None else "Projected from the scopes below."
        )
        if not spudded_rows and recorded_days:
            forecast_note += " No Well Spud Date & Time is recorded for every scope, so elapsed days use recorded cost dates."
    elif top_state == "partial":
        forecast_note = (
            "Partial coverage: at least one Active scope has no reliable run rate yet, "
            "so no combined forecast is shown. Each scope's basis is listed separately."
        )
    elif top_state == "final":
        forecast_note = "Completed: the final cost is the recorded actual. No forecast is shown for a completed scope."
    elif top_state == "under_review":
        forecast_note = "Actual to date · under review. No new projection is made while a scope is in Final review."
    elif top_state == "budget_only":
        forecast_note = "Upcoming: only the authorized budget is shown until operations start."
    else:
        forecast_note = "A forecast needs at least one recorded cost date on an Active scope."
    forecast = DailyCostForecast(
        available=combined_estimate is not None,
        currency=currency,
        basis="spud" if spudded_rows else "recorded",
        elapsed_days=spud_actual_days if spudded_rows else None,
        recorded_days=recorded_days,
        planned_days=_rate(effective_planned_days_total),
        remaining_planned_days=_rate(sum((r.remaining_planned_days for r in active_scope_rows), Decimal("0"))),
        run_rate=combined_run_rate,
        actual_to_date=_money(position_actual),
        forecast_final_cost=combined_estimate,
        planned_final_cost=_money(effective_planned),
        actual_variance=(
            _money(position_actual - effective_planned)
            if date_from is None and date_to is None else None
        ),
        forecast_variance=(_money(combined_estimate - effective_planned) if combined_estimate is not None else None),
        forecast_over_budget=(bool(combined_estimate > effective_planned) if combined_estimate is not None else None),
        days_to_budget=days_to_budget if top_state == "projected" else None,
        note=forecast_note,
        calculation_state=top_state,
        coverage=coverage,
        period_filtered=bool(date_from is not None or date_to is not None),
        scopes=forecast_scopes,
    )

    # Out of scope = actual with no AFE allowance behind it, plus other expenses,
    # which never carry an allowance. LIH is reported separately because it is
    # deducted from the AFE rather than spent against a line.
    unbudgeted = Decimal("0")
    unplanned_section_amount = Decimal("0")
    out_lines: list[DailyCostOutOfScopeLine] = []
    for row in budget_lines:
        if row.is_group_total:
            # The Tangibles lump-sum row is a presentation total; its per-item
            # detail rows are what count as unbudgeted spend.
            continue
        if row.budget_key.startswith(UNPLANNED_SECTION_KEY_PREFIX):
            # Reported in its own category, never as out-of-scope spend.
            unplanned_section_amount += row.actual_to_date
            continue
        if row.planned > 0 or row.actual_to_date <= 0:
            continue
        unbudgeted += row.actual_to_date
        out_lines.append(DailyCostOutOfScopeLine(
            budget_key=row.budget_key,
            cost_group=str(row.cost_group),
            item_code=row.item_code,
            item_name=row.item_name,
            service_group=row.service_group,
            actual=_money(row.actual_to_date),
            npt=_money(row.actual_npt),
            upa=_money(row.actual_upa),
        ))
    out_lines.sort(key=lambda item: (-item.actual, item.budget_key))
    out_of_scope_amount = _money(unbudgeted + other_expenses)
    out_of_scope = DailyCostOutOfScope(
        available=bool(recorded_days),
        currency=currency,
        amount=out_of_scope_amount,
        line_count=len(out_lines),
        share_percent=(
            (out_of_scope_amount / actual_total * Decimal("100")).quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)
            if actual_total > 0 else Decimal("0.00")
        ),
        planned_amount=Decimal("0.00"),
        other_expenses=_money(other_expenses),
        unbudgeted=_money(unbudgeted),
        unplanned_section_amount=_money(unplanned_section_amount),
        lines=out_lines[:50],
    )

    criteria_rows = db.execute(
        select(
            factor_lines.c.section_code, factor_lines.c.section_name,
            factor_lines.c.phase_code, factor_lines.c.phase_name,
            factor_lines.c.activity_code, factor_lines.c.activity_name,
            factor_lines.c.classification,
            func.sum(factor_lines.c.standard_amount),
        )
        .select_from(factor_lines)
        .group_by(
            factor_lines.c.section_code, factor_lines.c.section_name,
            factor_lines.c.phase_code, factor_lines.c.phase_name,
            factor_lines.c.activity_code, factor_lines.c.activity_name,
            factor_lines.c.classification,
        )
        .order_by(func.sum(factor_lines.c.standard_amount).desc())
    ).all()
    criteria: list[DailyCostCriteriaRow] = []
    for section_code, section_name, phase_code, phase_name, activity_code, activity_name, classification, amount in criteria_rows:
        value = Decimal(amount or 0)
        criteria.append(DailyCostCriteriaRow(
            section_code=str(section_code or ""),
            section_name=str(section_name or ""),
            phase_code=str(phase_code or ""),
            phase_name=str(phase_name or ""),
            activity_code=str(activity_code or ""),
            activity_name=str(activity_name or ""),
            classification=str(classification or "Planned"),
            actual=_money(value),
            npt=_money(value) if str(classification) == "NPT" else Decimal("0.00"),
            upa=_money(value) if str(classification) == "UPA" else Decimal("0.00"),
            share=(
                (value / actual_total * Decimal("100")).quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)
                if actual_total > 0 else Decimal("0.00")
            ),
        ))

    cost_reconciliation_summary: DailyCostReconciliationSummary | None = None
    if has_cost_reconciliation:
        cost_reconciliation_summary = DailyCostReconciliationSummary(
            available=True,
            currency=currency,
            services_adjustment=service_recon_adj,
            consumables_adjustment=consumable_recon_adj,
            total_adjustment=cost_recon_adj,
            total_items=len(cost_recon.summaries),
            draft_items=sum(1 for s in cost_recon.summaries if s.status == "draft"),
            finalized_items=sum(1 for s in cost_recon.summaries if s.status == "finalized"),
            proforma_pending_items=sum(
                1 for s in cost_recon.summaries if s.invoice_stage in ("proforma", "revised_proforma")
            ),
            drift_items=cost_recon.drift_count,
            items=[
                DailyCostReconciliationItem(
                    reconciliation_id=s.reconciliation_id,
                    reconciliation_code=s.reconciliation_code,
                    afe_id=s.afe_id,
                    cost_group=s.cost_group,
                    target_kind=s.target_kind,
                    item_code=s.item_code,
                    item_name=s.item_name,
                    consumable_category=s.consumable_category,
                    service_group=s.service_group,
                    section_label=s.section_label,
                    is_afe_planned=s.is_afe_planned,
                    is_unplanned_section=s.is_unplanned_section,
                    is_invoice_only=s.is_invoice_only,
                    mode=s.mode,
                    status=s.status,
                    effective_date=s.effective_date,
                    invoice_stage=s.invoice_stage,
                    invoice_number=s.invoice_number,
                    proforma_reference=s.proforma_reference,
                    recorded_amount=_money(s.recorded_window_standard),
                    reconciled_amount=_money(s.reconciled_window_standard),
                    adjustment=_money(s.adjustment_window_standard),
                    recorded_changed=s.recorded_changed,
                    recorded_drift=_money(s.recorded_drift),
                    date_line_count=s.date_line_count,
                    remarks=s.remarks,
                )
                for s in cost_recon.summaries
            ],
            warnings=list(cost_recon.warnings),
        )

    return DailyCostWellSummary(
        well=DailyCostWellHeader(
            id=well.id, well_code=well.well_code, well_name=well.well_name,
            rig_code=well.rig.rig_code if well.rig else "", rig_name=well.rig.rig_name if well.rig else "",
            status=well.status, config_status=well.config_status, afes=afe_options,
        ),
        from_date=date_from, to_date=date_to, as_of=max(days) if days else None,
        include_draft=include_draft, totals=totals, afes=positions, daily=daily,
        factors=factors, budget_lines=budget_lines, warnings=warnings,
        progress=progress_rows, mud_cost=mud_reconciliation,
        cost_reconciliation=cost_reconciliation_summary,
        lih_cost=lih_summary,
        forecast=forecast, out_of_scope=out_of_scope, criteria=criteria,
    )


def daily_cost_wells(db: Session, organization_id: str) -> list[DailyCostWellOption]:
    """Wells that carry daily costs, for the module's well picker."""
    tracked = {
        str(row[0]): int(row[1]) for row in db.execute(
            select(DailyCostEntry.well_id, func.count(DailyCostEntry.id))
            .where(DailyCostEntry.organization_id == organization_id, DailyCostEntry.is_deleted.is_(False))
            .group_by(DailyCostEntry.well_id)
        ).all()
    }
    return [well for well in reference_data(db, organization_id).wells if well.id in tracked]



def _other_expense_type(value: Any) -> str:
    """Resolve an imported expense type to a stored code, accepting plain wording.

    Unknown labels are rejected with the accepted list, because a misfiled LIH
    charge would silently change what is deducted from the AFE total.
    """
    raw = str(value or "").strip()
    if not raw:
        raise ValueError(
            "Other expenses need an expense_type (" + ", ".join(OTHER_EXPENSE_TYPE_LABELS) + ")"
        )
    needle = raw.casefold()
    for code, label in OTHER_EXPENSE_TYPE_LABELS.items():
        if needle in (code.casefold(), label.casefold()):
            return code
    alias = OTHER_EXPENSE_TYPE_ALIASES.get(needle)
    if alias:
        return alias
    raise ValueError(
        f"Unknown expense type '{raw}'. Use one of: "
        + ", ".join(f"{code} ({label})" for code, label in OTHER_EXPENSE_TYPE_LABELS.items())
    )


def _import_row(raw: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {}
    for key, value in raw.items():
        normalized = str(key or "").strip().lower().replace(" ", "_").replace("-", "_")
        if normalized and value is not None:
            row[normalized] = value
    return row


def _import_value(row: dict[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        value = row.get(key)
        if value is None:
            continue
        if isinstance(value, float) and value != value:  # spreadsheet NaN
            continue
        text = str(value).strip() if not isinstance(value, (int, float, Decimal)) else value
        if text != "":
            return text
    return default


def _import_lookup(rows: Sequence[Any], value: Any, code_attr: str, label: str) -> Any:
    if value is None or str(value).strip() == "":
        return None
    needle = str(value).strip().casefold()
    matches = [row for row in rows if row.id.casefold() == needle or str(getattr(row, code_attr, "")).strip().casefold() == needle]
    if not matches:
        raise ValueError(f"{label} '{value}' was not found among active records in this workspace")
    if len(matches) > 1:
        raise ValueError(f"{label} '{value}' is ambiguous; use its record ID")
    return matches[0]


def import_daily_cost(
    db: Session,
    organization_id: str,
    entry_id: str,
    data: DailyCostImportRequest,
    user: User,
    request: Request | None,
) -> DailyCostImportResponse:
    """Validate a whole CSV/XLSX-import payload before appending any lines."""
    entry = _get_entry(db, entry_id, organization_id, deleted=False)
    _require_scope_not_signed_off(db, entry, "importing daily cost lines")
    if entry.status != "draft":
        raise HTTPException(status_code=409, detail="Submitted daily cost sheets are read-only")
    activity_rows = db.scalars(select(Activity).where(
        Activity.organization_id == organization_id, Activity.is_deleted.is_(False)
    )).all()
    service_rows = db.scalars(select(Service).where(
        Service.organization_id == organization_id, Service.is_deleted.is_(False)
    )).all()
    vendor_rows = db.scalars(select(Vendor).where(
        Vendor.organization_id == organization_id, Vendor.is_deleted.is_(False), Vendor.status == "active"
    )).all()
    entry_scope = (
        entry.afe.configuration_scope
        if entry.afe is not None and entry.afe.configuration_scope in ("drilling", "completion")
        else "drilling"
    )
    sub_activity_rows = db.scalars(select(WellSubActivity).where(
        WellSubActivity.organization_id == organization_id,
        WellSubActivity.well_id == entry.well_id,
        WellSubActivity.scope == entry_scope,
        WellSubActivity.is_deleted.is_(False),
    )).all()
    worksheet_context = _Worksheets(db, entry)

    kind_rows: dict[str, list[Any]] = {}
    for kind, (model, _, _, _) in CONSUMABLE_KIND_MODEL.items():
        kind_rows[kind] = db.scalars(select(model).where(
            model.organization_id == organization_id, model.is_deleted.is_(False)
        )).all()

    service_inputs: list[DailyCostServiceLineIn] = []
    consumable_inputs: list[DailyCostConsumableLineIn] = []
    tangible_inputs: list[DailyCostTangibleLineIn] = []
    other_inputs: list[DailyCostOtherExpenseLineIn] = []
    errors: list[str] = []
    category_kind = {
        "mud chemicals": "mud_chemical", "mud_chemical": "mud_chemical",
        "cement additives": "cement_additive", "cement_additive": "cement_additive",
        "fuel": "fuel", "drill bits": "drill_bit", "drill_bit": "drill_bit",
    }

    for index, raw in enumerate(data.rows, start=2):
        if len(errors) >= MAX_IMPORT_ERRORS:
            errors.append(f"Stopped after {MAX_IMPORT_ERRORS} errors; correct these rows and import again.")
            break
        try:
            row = _import_row(raw)
            line_type = str(_import_value(row, "line_type", "type", default="")).strip().lower().replace(" ", "_")
            activity = _import_lookup(activity_rows, _import_value(row, "activity_code", "activity_id", "activity"), "activity_code", "Activity")
            if activity is None:
                raise ValueError("Activity code is required")
            section_value = str(_import_value(row, "section_code", "hole_section_code", "hole_section_id", "section")).casefold()
            occurrence_id = str(_import_value(row, "section_instance_id")) or None
            matches = [s for s in entry.baseline.well_sections if (
                not section_value or section_value in (s.hole_section_id.casefold(), s.section_code_snapshot.casefold())
            ) and (not occurrence_id or occurrence_id == s.section_instance_id)] if section_value or occurrence_id else []
            if (section_value or occurrence_id) and not matches:
                raise ValueError("The section or occurrence is not part of this AFE's locked well plan")
            if len(matches) > 1:
                raise ValueError("The hole section is ambiguous; include section_instance_id")
            section = matches[0] if matches else None
            phase_value = _import_value(row, "phase_code", "phase_id", "phase")
            if phase_value and section is None:
                raise ValueError("Choose a hole section before selecting a phase")
            phase = next((p for p in section.phases if str(phase_value).casefold() in (
                p.phase_id.casefold(), p.phase_code_snapshot.casefold(),
            )), None) if phase_value else None
            if phase_value and phase is None:
                raise ValueError(f"Phase '{phase_value}' is not configured under section {section.section_code_snapshot}")
            worksheet_id = str(_import_value(row, "worksheet_id")) or None
            if worksheet_id and worksheet_id not in worksheet_context.rows:
                raise ValueError("The selected worksheet does not belong to this daily sheet")
            sub_value = _import_value(row, "sub_activity_code", "sub_activity_id", "sub_activity")
            if not sub_value:
                raise ValueError(
                    "Sub Activity code is required; configure the well's sub activities "
                    "in Rig & Well Management first"
                )
            sub_activity = _import_lookup(sub_activity_rows, sub_value, "sub_activity_code", "Sub Activity")
            if sub_activity.activity_id != activity.id:
                raise ValueError("The selected Sub Activity does not belong to the selected Activity")
            vendor_value = _import_value(row, "vendor_code", "vendor_id", "vendor")
            vendor = _import_lookup(vendor_rows, vendor_value, "vendor_code", "Vendor") if vendor_value else None
            # Classification (Planned / UPA / NPT) is derived from the Master Data
            # Activity; a legacy "classification" column in the file is ignored.
            classification = classify_activity(activity)
            quantity = _import_value(row, "quantity", "qty", default="1")
            currency = str(_import_value(row, "currency", "currency_code", default="")).strip().upper()
            exchange_value = _import_value(row, "exchange_rate", "usd_exchange_rate", "usd_rate", "usd_conversion_rate", default=None)
            exchange_rate = Decimal(str(exchange_value)) if exchange_value is not None else None
            depth_value = _import_value(row, "actual_depth", "depth", "actual_depth_m", default=None)
            actual_depth = Decimal(str(depth_value)) if depth_value is not None else None
            actual_depth_unit = normalize_depth_unit(str(_import_value(row, "actual_depth_unit", "depth_unit", default="m")))
            override_value = _import_value(row, "override_rate", "daily_rate_override", default=None)
            override_rate = Decimal(str(override_value)) if override_value is not None else None
            override_reason = str(_import_value(row, "override_reason", "rate_override_reason", default=""))
            party_name = str(_import_value(row, "party_name", "responsible_party", default=""))
            common = {
                "activity_id": activity.id,
                "hole_section_id": section.hole_section_id if section else None,
                "section_instance_id": section.section_instance_id if section else None,
                "worksheet_id": worksheet_id,
                "phase_id": phase.phase_id if phase else None,
                "sub_activity_id": sub_activity.id,
                "vendor_id": vendor.id if vendor else None,
                "party_name": party_name,
                "quantity": quantity,
                "currency": currency,
                "exchange_rate": exchange_rate,
                "actual_depth": actual_depth,
                "actual_depth_unit": actual_depth_unit,
                "depth_seq": index,
                "override_rate": override_rate,
                "override_reason": override_reason,
                "remarks": str(_import_value(row, "remarks", "line_remarks", default="")),
            }

            if line_type in OTHER_EXPENSE_LINE_TYPES:
                remarks = str(_import_value(row, "remarks", "line_remarks", default=""))
                expense_type = _other_expense_type(_import_value(row, "expense_type", "other_expense_type", "expense_category"))
                unit_value = _import_value(row, "unit_rate", "rate", "amount", "override_rate", default="")
                if unit_value == "":
                    raise ValueError("Other expenses need a unit_rate (the charge per unit)")
                unit = str(_import_value(row, "quantity_unit", "unit", default="unit")).strip().lower()
                if unit in ("each", "nos", "numbers", "no.", ""):
                    unit = "unit"
                if unit not in OTHER_EXPENSE_UNITS:
                    raise ValueError("For an other expense, quantity_unit must be unit, days or hours")
                other_inputs.append(DailyCostOtherExpenseLineIn(
                    **{**common, "currency": currency or entry.standard_currency, "remarks": remarks},
                    expense_type=expense_type,
                    expense_description=str(_import_value(row, "expense_description", "description", default="")),
                    quantity_unit=unit,  # type: ignore[arg-type]
                    unit_rate=Decimal(str(unit_value)),
                ))
            elif line_type in ("service", "services"):
                service = _import_lookup(service_rows, _import_value(row, "service_code", "service_id", "service"), "service_code", "Service")
                if service is None:
                    raise ValueError("Service code is required")
                rate_id = str(_import_value(row, "baseline_service_rate_id", "afe_rate_id", "rate_id", default="")) or None
                basis_value = _normalise_basis(_import_value(row, "charging_basis", "basis", default="")) or None
                charge_category = str(_import_value(row, "charge_category", "category", default="Operation"))
                candidates = [rate for rate in entry.baseline.service_rates if rate.service_id == service.id]
                if rate_id:
                    chosen_rate = next((rate for rate in candidates if rate.id == rate_id), None)
                    if chosen_rate is None:
                        raise ValueError("AFE rate ID does not belong to this service and locked AFE")
                elif classification == "Planned":
                    if basis_value:
                        candidates = [rate for rate in candidates if rate.charging_basis == basis_value]
                    else:
                        bases = {rate.charging_basis for rate in candidates}
                        if len(bases) == 1:
                            basis_value = next(iter(bases))
                    if basis_value == "Day Rate":
                        candidates = [rate for rate in candidates if rate.rate_kind == "day_rate" and rate.charge_category == charge_category]
                    if section is not None:
                        candidates = [rate for rate in candidates if rate.hole_section_id in (None, section.hole_section_id)]
                    if phase is not None:
                        candidates = [rate for rate in candidates if rate.phase_id in (None, phase.phase_id)]
                    if len(candidates) != 1:
                        raise ValueError("AFE service rate is ambiguous; include baseline_service_rate_id from this AFE")
                    chosen_rate = candidates[0]
                    rate_id = chosen_rate.id
                else:
                    chosen_rate = next((rate for rate in candidates if rate.id == rate_id), None) if rate_id else None
                basis = chosen_rate.charging_basis if chosen_rate else (basis_value or "Day Rate")
                charge_category = chosen_rate.charge_category if chosen_rate and chosen_rate.rate_kind == "day_rate" else charge_category
                unit = str(_import_value(row, "quantity_unit", "unit", default="")).strip().lower()
                if basis not in QUANTITY_UNIT_FOR_BASIS:
                    raise ValueError(
                        f"Charging basis '{basis}' is not one of Day Rate, Per Service Rate or Per Section Rate"
                    )
                if not unit:
                    unit = "unit" if basis == "Day Rate" and charge_category in SERVICE_ONE_TIME else QUANTITY_UNIT_FOR_BASIS[basis]
                if not currency:
                    currency = chosen_rate.currency if chosen_rate else ""
                service_vendor_id = vendor.id if vendor else service.vendor_id
                if service_vendor_id and not common["vendor_id"]:
                    common["vendor_id"] = service_vendor_id
                service_inputs.append(DailyCostServiceLineIn(
                    **{**common, "currency": currency}, service_id=service.id,
                    baseline_service_rate_id=rate_id, charging_basis=basis,
                    charge_category=charge_category, quantity_unit=unit,
                ))
            else:
                category_value = str(_import_value(row, "category", "consumable_category", default="")).strip()
                if line_type in ("tangible", "tangibles"):
                    item_kind, category = "tangible", "Tangibles"
                elif line_type in ("consumable", "consumables", "chemical", "drill_bit", "drill_bits"):
                    item_kind = str(_import_value(row, "item_kind", "kind", default="")).strip().lower()
                    if not item_kind:
                        item_kind = category_kind.get(category_value.lower())
                    if item_kind not in ("mud_chemical", "cement_additive", "fuel", "drill_bit"):
                        raise ValueError("For a consumable, category must be Mud Chemicals, Cement Additives, Fuel or Drill Bits")
                    category = {
                        "mud_chemical": "Mud Chemicals", "cement_additive": "Cement Additives",
                        "fuel": "Fuel", "drill_bit": "Drill Bits",
                    }[item_kind]
                else:
                    raise ValueError("Line Type must be Service, Consumable, Tangible or Other")
                item_code = _import_value(row, "item_code", "catalogue_code", "tangible_code", "item_id", "tangible_id")
                if line_type in ("tangible", "tangibles"):
                    item = _import_lookup(kind_rows["tangible"], item_code, "tangible_code", "Tangible")
                else:
                    _, code_attr, _, _ = CONSUMABLE_KIND_MODEL[item_kind]
                    item = _import_lookup(kind_rows[item_kind], item_code, code_attr, "Catalogue item")
                if item is None:
                    raise ValueError("Catalogue item code is required")
                if not currency:
                    snap = _rate_snapshot_index(entry.rate_baseline).get((item_kind, item.id))
                    currency = (snap.currency if snap else getattr(item, "currency", "") or "").upper()
                common["currency"] = currency
                if item_kind == "tangible":
                    tangible_inputs.append(DailyCostTangibleLineIn(**common, tangible_id=item.id))
                else:
                    consumable_inputs.append(DailyCostConsumableLineIn(
                        **common, category=category, item_kind=item_kind, item_id=item.id,
                    ))
        except (ValueError, ValidationError, ArithmeticError) as error:
            if isinstance(error, ValidationError):
                message = "; ".join(item["msg"] for item in error.errors())
            else:
                message = str(error)
            errors.append(f"Row {index}: {message}")

    if errors:
        return DailyCostImportResponse(imported_count=0, error_count=len(errors), errors=errors[:MAX_IMPORT_ERRORS], success=False)
    payload = DailyCostSaveIn(
        expected_updated_at=entry.updated_at,
        services=service_inputs, consumables=consumable_inputs, tangibles=tangible_inputs,
        other_expenses=other_inputs,
    )
    save_day(db, organization_id, entry.id, payload, user, request, action="import")
    return DailyCostImportResponse(
        imported_count=len(service_inputs) + len(consumable_inputs) + len(tangible_inputs) + len(other_inputs),
        error_count=0, errors=[], success=True,
    )

def record_export(db: Session, user: User, data: DailyCostExportAudit, request: Request | None) -> None:
    _audit(
        db, user=user, action="export", entity_type="daily_cost_export", entity_id=None,
        label=data.module, summary=f"Exported {data.record_count} {data.module} record(s) as {data.format.upper()}"
        + (" including deleted records" if data.include_deleted else "")
        + (f"; well {data.well_id}" if data.well_id else "")
        + (f"; daily sheet {data.entry_id}" if data.entry_id else "")
        + (f"; period {data.date_from or 'inception'} to {data.date_to or date.today()}; include drafts: {data.include_draft}"
           if data.module == "well-cost-sheet" else ""),
        request=request,
    )
    _commit(db)


def mud_reconciliation_overview(
    db: Session,
    organization_id: str,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    include_draft: bool = True,
) -> list[DailyCostWellMudOverviewItem]:
    """Per-well mud reconciliation adjustments across tracked wells in one call."""
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="The start date must not be after the end date")
    entry_stmt = select(
        DailyCostEntry.well_id,
        DailyCostEntry.standard_currency,
        func.max(DailyCostEntry.cost_date),
    ).where(
        DailyCostEntry.organization_id == organization_id,
        DailyCostEntry.is_deleted.is_(False),
    )
    if not include_draft:
        entry_stmt = entry_stmt.where(DailyCostEntry.status == "submitted")
    if date_from is not None:
        entry_stmt = entry_stmt.where(DailyCostEntry.cost_date >= date_from)
    if date_to is not None:
        entry_stmt = entry_stmt.where(DailyCostEntry.cost_date <= date_to)
    entry_rows = db.execute(entry_stmt.group_by(DailyCostEntry.well_id, DailyCostEntry.standard_currency)).all()
    if not entry_rows:
        return []
    currencies_by_well: dict[str, set[str]] = defaultdict(set)
    max_date_by_well: dict[str, date] = {}
    for w_id, cur, max_d in entry_rows:
        wid = str(w_id)
        currencies_by_well[wid].add(str(cur))
        if max_d is not None and (wid not in max_date_by_well or max_d > max_date_by_well[wid]):
            max_date_by_well[wid] = max_d
    single_currency_wells = {wid: next(iter(curs)) for wid, curs in currencies_by_well.items() if len(curs) == 1}
    if not single_currency_wells:
        return []
    mud_wells = list(
        db.scalars(
            select(Well).where(
                Well.organization_id == organization_id,
                Well.is_deleted.is_(False),
                Well.id.in_(list(single_currency_wells.keys())),
                select(MudCostEntry.id)
                .where(
                    MudCostEntry.organization_id == organization_id,
                    MudCostEntry.well_id == Well.id,
                    MudCostEntry.is_deleted.is_(False),
                )
                .exists(),
            )
        ).all()
    )
    out: list[DailyCostWellMudOverviewItem] = []
    for well_obj in sorted(mud_wells, key=lambda w: w.well_code):
        w_cur = single_currency_wells[well_obj.id]
        eff_to = date_to or max_date_by_well.get(well_obj.id, date.today())
        resolved = _resolve_well_mud_reconciliation(
            db,
            organization_id,
            well_obj,
            currency=w_cur,
            date_from=date_from,
            date_to=eff_to,
            include_draft=include_draft,
            skip_if_no_mud_entries=True,
        )
        if not resolved.available:
            continue
        out.append(DailyCostWellMudOverviewItem(
            well_id=well_obj.id,
            currency=w_cur,
            has_mud_reconciliation=True,
            unplanned_mud_chemicals=resolved.unplanned_mud_actual,
            actual_mud_chemicals=resolved.actual_mud_chemicals,
            reconciled_mud_cost=resolved.reconciled_mud_cost,
            comparison_mud_cost=resolved.comparison_mud_cost,
            mud_cost_adjustment=resolved.adjustment,
            mud_cost_adjustment_usd=resolved.adjustment_usd,
        ))
    return out



# ---------------------------------------------------------------------------
# Unplanned sections: hole sections drilled without an AFE / SOW allowance.
# ---------------------------------------------------------------------------

UNPLANNED_SECTION_KEY_PREFIX = "unplanned:section:"


def _unplanned_budget_key(section_id: str, suffix: str) -> str:
    return f"{UNPLANNED_SECTION_KEY_PREFIX}{section_id}:{suffix}"


@dataclass(frozen=True)
class _UnplannedSectionScope:
    """Section facts for a line priced against an unplanned section (same shape as a baseline section)."""

    hole_section_id: str
    section_code_snapshot: str
    section_name_snapshot: str


def _entry_scope_name(entry: DailyCostEntry) -> str:
    if entry.afe is not None and entry.afe.configuration_scope in ("drilling", "completion"):
        return entry.afe.configuration_scope
    return ""


def _unplanned_for_line_or_none(db: Session, entry: DailyCostEntry, data: Any, *, label: str) -> DailyCostUnplannedSection | None:
    section_id = getattr(data, "unplanned_section_id", None)
    if not section_id:
        return None
    row = db.scalar(select(DailyCostUnplannedSection).where(
        DailyCostUnplannedSection.id == section_id,
        DailyCostUnplannedSection.organization_id == entry.organization_id,
    ))
    if row is None:
        raise HTTPException(status_code=422, detail=f"{label}: choose an unplanned section from this workspace")
    if row.is_deleted:
        raise HTTPException(status_code=422, detail=f"{label}: this unplanned section is in Deleted Entries; restore it first")
    if row.well_id != entry.well_id or row.scope != _entry_scope_name(entry):
        raise HTTPException(status_code=422, detail=f"{label}: this unplanned section belongs to another well or scope")
    if not (data.remarks or "").strip():
        raise HTTPException(status_code=422, detail=f"{label}: remarks are required for cost against an unplanned section")
    return row


def _unplanned_scope(
    db: Session, organization_id: str, row: DailyCostUnplannedSection, data: Any, *, label: str,
) -> tuple[_UnplannedSectionScope, Any | None]:
    if data.hole_section_id and data.hole_section_id != row.hole_section_id:
        raise HTTPException(status_code=422, detail=f"{label}: the hole section does not match the selected unplanned section")
    section = _UnplannedSectionScope(
        hole_section_id=row.hole_section_id,
        section_code_snapshot=row.section_code_snapshot,
        section_name_snapshot=row.section_name_snapshot,
    )
    if not data.phase_id:
        return section, None
    declared = {phase.phase_id: phase for phase in row.phases}
    if declared:
        phase = declared.get(data.phase_id)
        if phase is None:
            raise HTTPException(status_code=422, detail=f"{label}: that phase is not declared for this unplanned section")
        return section, phase
    master = _active_master(db, Phase, data.phase_id, organization_id, "Phase")
    return section, SimpleNamespace(
        phase_id=master.id, phase_code_snapshot=master.phase_code, phase_name_snapshot=master.phase_name,
    )


def _unplanned_cost_map(
    db: Session, organization_id: str, section_ids: Sequence[str],
) -> dict[str, dict[str, Decimal | int]]:
    """Live cost and line count per unplanned section, read from non-deleted daily sheets."""
    result: dict[str, dict[str, Decimal | int]] = {
        section_id: {"services": Decimal("0"), "consumables": Decimal("0"), "lines": 0} for section_id in section_ids
    }
    if not section_ids:
        return result
    for model, bucket in ((DailyCostServiceLine, "services"), (DailyCostConsumableLine, "consumables")):
        rows = db.execute(
            select(model.unplanned_section_id, func.sum(model.standard_amount), func.count(model.id))
            .join(DailyCostEntry, DailyCostEntry.id == model.entry_id)
            .where(
                DailyCostEntry.organization_id == organization_id,
                DailyCostEntry.is_deleted.is_(False),
                model.unplanned_section_id.in_(list(section_ids)),
            )
            .group_by(model.unplanned_section_id)
        ).all()
        for section_id, amount, count in rows:
            result[section_id][bucket] = _money(Decimal(str(amount or 0)))
            result[section_id]["lines"] = int(result[section_id]["lines"]) + int(count or 0)
    return result


def _unplanned_out(row: DailyCostUnplannedSection, cost: dict[str, Decimal | int]) -> DailyCostUnplannedSectionOut:
    services = Decimal(cost["services"])
    consumables = Decimal(cost["consumables"])
    return DailyCostUnplannedSectionOut(
        id=row.id,
        well_id=row.well_id,
        scope=row.scope,
        hole_section_id=row.hole_section_id,
        section_code=row.section_code_snapshot,
        section_name=row.section_name_snapshot,
        phases=[
            DailyCostUnplannedPhaseOut(phase_id=phase.phase_id, phase_code=phase.phase_code_snapshot, phase_name=phase.phase_name_snapshot)
            for phase in row.phases
        ],
        from_depth=row.from_depth,
        to_depth=row.to_depth,
        reason=row.reason,
        is_deleted=row.is_deleted,
        deleted_at=row.deleted_at,
        created_by=row.created_by,
        created_at=row.created_at,
        services_cost=_money(services),
        consumables_cost=_money(consumables),
        total_cost=_money(services + consumables),
        line_count=int(cost["lines"]),
    )


def _unplanned_or_404(db: Session, organization_id: str, section_id: str) -> DailyCostUnplannedSection:
    row = db.scalar(select(DailyCostUnplannedSection).where(
        DailyCostUnplannedSection.id == section_id,
        DailyCostUnplannedSection.organization_id == organization_id,
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="Unplanned section not found")
    return row


def _plan_section_ids(well: Well, scope: str) -> set[str]:
    sections = well.completion_sections if scope == "completion" else well.sections
    return {row.hole_section_id for row in sections}


def _unplanned_phase_rows(
    db: Session, organization_id: str, phase_ids: Sequence[str], section_id: str,
) -> list[DailyCostUnplannedSectionPhase]:
    rows: list[DailyCostUnplannedSectionPhase] = []
    for index, phase_id in enumerate(dict.fromkeys(phase_ids)):
        phase = _active_master(db, Phase, phase_id, organization_id, "Phase")
        rows.append(DailyCostUnplannedSectionPhase(
            id=uid(), organization_id=organization_id, unplanned_section_id=section_id,
            phase_id=phase.id, phase_code_snapshot=phase.phase_code,
            phase_name_snapshot=phase.phase_name, sort_order=index,
        ))
    return rows


def _check_unplanned_depths(from_depth: Decimal | None, to_depth: Decimal | None) -> None:
    if from_depth is not None and to_depth is not None and to_depth < from_depth:
        raise HTTPException(status_code=422, detail="To depth cannot be shallower than from depth")


def unplanned_sections(
    db: Session, organization_id: str, well_id: str, scope: str, *, include_deleted: bool = False,
) -> list[DailyCostUnplannedSectionOut]:
    well = db.scalar(select(Well).where(Well.id == well_id, Well.organization_id == organization_id))
    if well is None:
        raise HTTPException(status_code=422, detail="Select a well from this workspace")
    query = select(DailyCostUnplannedSection).where(
        DailyCostUnplannedSection.organization_id == organization_id,
        DailyCostUnplannedSection.well_id == well_id,
        DailyCostUnplannedSection.scope == scope,
    ).order_by(DailyCostUnplannedSection.created_at, DailyCostUnplannedSection.id)
    if not include_deleted:
        query = query.where(DailyCostUnplannedSection.is_deleted.is_(False))
    rows = list(db.scalars(query).all())
    cost = _unplanned_cost_map(db, organization_id, [row.id for row in rows])
    return [_unplanned_out(row, cost[row.id]) for row in rows]


def create_unplanned_section(
    db: Session, organization_id: str, data: DailyCostUnplannedSectionIn, user: User, request: Request | None,
) -> DailyCostUnplannedSectionOut:
    _check_unplanned_depths(data.from_depth, data.to_depth)
    with _WRITE_LOCK:
        # The lifecycle gate applies: a scope in final review or completed takes no new costs.
        well = _well_or_422(db, organization_id, data.well_id, data.scope)
        section = _active_master(db, HoleSection, data.hole_section_id, organization_id, "Hole section")
        if section.id in _plan_section_ids(well, data.scope):
            raise HTTPException(
                status_code=422,
                detail=f"{section.section_code} is already in this well's {data.scope} plan; record its costs against the AFE section",
            )
        live = db.scalar(select(DailyCostUnplannedSection.id).where(
            DailyCostUnplannedSection.organization_id == organization_id,
            DailyCostUnplannedSection.well_id == well.id,
            DailyCostUnplannedSection.scope == data.scope,
            DailyCostUnplannedSection.hole_section_id == section.id,
            DailyCostUnplannedSection.is_deleted.is_(False),
        ))
        if live:
            raise HTTPException(status_code=409, detail=f"{section.section_code} already has a live unplanned section for this scope")
        row = DailyCostUnplannedSection(
            id=uid(), organization_id=organization_id, well_id=well.id, scope=data.scope,
            hole_section_id=section.id, section_code_snapshot=section.section_code,
            section_name_snapshot=section.section_name, from_depth=data.from_depth, to_depth=data.to_depth,
            reason=data.reason.strip(), is_deleted=False, created_by=_actor_name(user),
        )
        db.add(row)
        row.phases = _unplanned_phase_rows(db, organization_id, data.phase_ids, row.id)
        _flush(db, operation="saving unplanned section")
        _audit(
            db, user=user, action="create", entity_type="daily_cost_unplanned_section", entity_id=row.id,
            label=f"{section.section_code} ({data.scope})",
            summary=f"Added unplanned section {section.section_code} for {data.scope}: {row.reason}",
            request=request,
        )
        _commit(db)
        db.refresh(row)
        return _unplanned_out(row, _unplanned_cost_map(db, organization_id, [row.id])[row.id])


def update_unplanned_section(
    db: Session, organization_id: str, section_id: str, data: DailyCostUnplannedSectionUpdate,
    user: User, request: Request | None,
) -> DailyCostUnplannedSectionOut:
    _check_unplanned_depths(data.from_depth, data.to_depth)
    with _WRITE_LOCK:
        row = _unplanned_or_404(db, organization_id, section_id)
        if row.is_deleted:
            raise HTTPException(status_code=409, detail="Restore this unplanned section before editing it")
        _well_or_422(db, organization_id, row.well_id, row.scope)
        before = (row.from_depth, row.to_depth, row.reason, [phase.phase_id for phase in row.phases])
        row.from_depth = data.from_depth
        row.to_depth = data.to_depth
        row.reason = data.reason.strip()
        keep = set(data.phase_ids)
        row.phases = [phase for phase in row.phases if phase.phase_id in keep]
        present = {phase.phase_id for phase in row.phases}
        new_ids = [pid for pid in data.phase_ids if pid not in present]
        row.phases.extend(_unplanned_phase_rows(db, organization_id, new_ids, row.id))
        for index, phase in enumerate(row.phases):
            phase.sort_order = index
        _flush(db, operation="saving unplanned section")
        after = (row.from_depth, row.to_depth, row.reason, [phase.phase_id for phase in row.phases])
        if before != after:
            _audit(
                db, user=user, action="update", entity_type="daily_cost_unplanned_section", entity_id=row.id,
                label=f"{row.section_code_snapshot} ({row.scope})",
                summary=f"Edited unplanned section {row.section_code_snapshot}: {row.reason}",
                request=request,
            )
        _commit(db)
        db.refresh(row)
        return _unplanned_out(row, _unplanned_cost_map(db, organization_id, [row.id])[row.id])


def _set_unplanned_deleted(
    db: Session, organization_id: str, section_id: str, user: User, request: Request | None, *, deleted: bool,
) -> DailyCostUnplannedSectionOut:
    with _WRITE_LOCK:
        row = _unplanned_or_404(db, organization_id, section_id)
        if row.is_deleted == deleted:
            raise HTTPException(status_code=409, detail="Unplanned section is already " + ("deleted" if deleted else "live"))
        if deleted:
            cost = _unplanned_cost_map(db, organization_id, [row.id])[row.id]
            if int(cost["lines"]) > 0:
                raise HTTPException(
                    status_code=409,
                    detail=f"{row.section_code_snapshot} has {cost['lines']} cost line(s) recorded; delete those lines first",
                )
        else:
            clash = db.scalar(select(DailyCostUnplannedSection.id).where(
                DailyCostUnplannedSection.organization_id == organization_id,
                DailyCostUnplannedSection.well_id == row.well_id,
                DailyCostUnplannedSection.scope == row.scope,
                DailyCostUnplannedSection.hole_section_id == row.hole_section_id,
                DailyCostUnplannedSection.is_deleted.is_(False),
                DailyCostUnplannedSection.id != row.id,
            ))
            if clash:
                raise HTTPException(status_code=409, detail=f"{row.section_code_snapshot} already has a live unplanned section for this scope")
            _well_or_422(db, organization_id, row.well_id, row.scope)
        row.is_deleted = deleted
        row.deleted_at = _now() if deleted else None
        _audit(
            db, user=user, action="delete" if deleted else "restore", entity_type="daily_cost_unplanned_section",
            entity_id=row.id, label=f"{row.section_code_snapshot} ({row.scope})",
            summary=f"{'Deleted' if deleted else 'Restored'} unplanned section {row.section_code_snapshot}",
            request=request,
        )
        _commit(db)
        db.refresh(row)
        return _unplanned_out(row, _unplanned_cost_map(db, organization_id, [row.id])[row.id])


def delete_unplanned_section(db: Session, organization_id: str, section_id: str, user: User, request: Request | None) -> DailyCostUnplannedSectionOut:
    return _set_unplanned_deleted(db, organization_id, section_id, user, request, deleted=True)


def restore_unplanned_section(db: Session, organization_id: str, section_id: str, user: User, request: Request | None) -> DailyCostUnplannedSectionOut:
    return _set_unplanned_deleted(db, organization_id, section_id, user, request, deleted=False)


# --------------------------------------------------------------------------- #
# Revision 2 §5.2 — one worksheet per path under each daily sheet header
# --------------------------------------------------------------------------- #

_COMMON_BUCKET = "common"


def _has_path_funding(db: Session, organization_id: str, afe_id: str) -> bool:
    # Match the funding resolver: active proposals and formerly signed rows
    # matter, including revocations. Withdrawn unsigned proposals do not.
    return bool(db.scalar(select(exists().where(
        AfePathAssignment.organization_id == organization_id, AfePathAssignment.afe_id == afe_id,
        or_(AfePathAssignment.is_active.is_(True), AfePathAssignment.approved_at.is_not(None)),
    ))))


def _dated_award(db: Session, organization_id: str, afe: Afe, cost_date: date) -> AfeFundingAward | None:
    result = afe_service.resolve_funding(db, organization_id, afe.well_id, afe.configuration_scope, cost_date)
    return next((award for award in result.awards if award.afe_id == afe.id and award.assignments), None)


def _no_dated_coverage(cost_date: date) -> HTTPException:
    return HTTPException(status_code=409, detail=f"This AFE has no effective approved coverage for that cost on {cost_date.isoformat()}.")


@dataclass
class _Worksheets:
    db: Session
    entry: DailyCostEntry
    persist: bool = False

    @cached_property
    def rows(self) -> dict[str, DailyCostPathWorksheet]:
        return {row.id: row for row in self.db.scalars(select(DailyCostPathWorksheet).where(
            DailyCostPathWorksheet.organization_id == self.entry.organization_id,
            DailyCostPathWorksheet.entry_id == self.entry.id,
        ))}

    @cached_property
    def paths(self) -> dict[str, WellDrillingPath]:
        return {path.id: path for path in self.db.scalars(select(WellDrillingPath).where(
            WellDrillingPath.organization_id == self.entry.organization_id,
            WellDrillingPath.well_id == self.entry.well_id,
        ).order_by(WellDrillingPath.programme_order, WellDrillingPath.path_code, WellDrillingPath.id))}

    @cached_property
    def occurrences(self) -> dict[str, WellSectionInstance]:
        return {row.id: row for row in self.db.scalars(select(WellSectionInstance).where(
            WellSectionInstance.organization_id == self.entry.organization_id,
            WellSectionInstance.well_id == self.entry.well_id,
        ))}

    @cached_property
    def managed(self) -> bool:
        return _has_path_funding(self.db, self.entry.organization_id, self.entry.afe_id)

    @cached_property
    def award(self) -> AfeFundingAward | None:
        return _dated_award(self.db, self.entry.organization_id, self.entry.afe, self.entry.cost_date) if self.managed else None

    def path_eligible(self, path_id: str, occurrence_id: str | None = None, *, opening: bool = False) -> bool:
        path = self.paths.get(path_id)
        if not path or self.entry.afe.configuration_scope != "drilling" or path.status in {"cancelled", "field_decision"}:
            return False
        if path.decision_at and as_utc(path.decision_at).astimezone(WAT).date() > self.entry.cost_date:
            return False
        if occurrence_id:
            occurrence = self.occurrences.get(occurrence_id)
            if not occurrence or occurrence.path_id != path_id or occurrence.execution_state == "cancelled":
                return False
        if not self.managed:
            # Conventional MH needs no new funding record. Never infer authority
            # over an enhanced branch from a legacy AFE or a header's path hint.
            return path.path_type == "MH" and path.origin == "original" and sum(
                row.status != "cancelled" for row in self.paths.values()
            ) == 1
        return self.award is not None and any(
            coverage.path_id == path_id and (
                not coverage.section_instance_ids or occurrence_id in coverage.section_instance_ids
                or (opening and any(occ in self.occurrences and self.occurrences[occ].execution_state != "cancelled"
                                    for occ in coverage.section_instance_ids))
            ) for coverage in self.award.assignments
        )

    def can_open_common(self) -> bool:
        return not self.managed or self.award is not None

    def options(self) -> list[DailyCostPathOption]:
        if self.entry.status != "draft":
            return []
        return [DailyCostPathOption(
            id=row.id, well_id=row.well_id, path_code=row.path_code, path_name=f"{row.path_code} ({row.path_type})",
            path_type=row.path_type, status=row.status, origin=row.origin, parent_path_id=row.parent_path_id,
        ) for row in self.paths.values() if self.path_eligible(row.id, opening=True)]

    def get_or_open(self, path_id: str | None) -> tuple[DailyCostPathWorksheet, bool]:
        bucket = path_id or _COMMON_BUCKET
        existing = next((row for row in self.rows.values() if row.bucket_key == bucket), None)
        if existing is not None:
            return existing, False
        # Preview gets the same identity as a subsequent save, without writing
        # a row or creating a transient id that a later preview cannot resolve.
        row = DailyCostPathWorksheet(
            id=str(uuid5(NAMESPACE_URL, f"wellsenseiq/daily-cost/{self.entry.id}/{bucket}")),
            organization_id=self.entry.organization_id, entry_id=self.entry.id, path_id=path_id,
            bucket_key=bucket, status="draft", revision=1,
        )
        self.rows[row.id] = row
        if self.persist:
            self.db.add(row)
            self.db.flush()
        return row, True

    def validate_target(self, worksheet: DailyCostPathWorksheet, occurrence_id: str | None, *, opening: bool = False) -> None:
        if worksheet.path_id is None:
            if worksheet.bucket_key != _COMMON_BUCKET:
                raise HTTPException(status_code=422, detail="The selected worksheet is not a valid Common bucket.")
            if not self.can_open_common():
                raise _no_dated_coverage(self.entry.cost_date)
            if occurrence_id:
                occurrence = self.occurrences.get(occurrence_id)
                if occurrence is None or occurrence.execution_state == "cancelled":
                    raise HTTPException(status_code=422, detail="Choose an eligible occurrence from this sheet's well.")
                if self.managed and not self.path_eligible(occurrence.path_id, occurrence_id):
                    raise _no_dated_coverage(self.entry.cost_date)
            return
        if not self.path_eligible(worksheet.path_id, occurrence_id, opening=opening):
            raise _no_dated_coverage(self.entry.cost_date)

    def resolve_line(self, data: Any, old: Any | None, fields: dict[str, Any]) -> str | None:
        occurrence_id = fields["section_instance_id"]
        prior_worksheet = getattr(old, "worksheet_id", None)
        checked_keys = (
            "section_instance_id", "hole_section_id", "phase_id", "unplanned_section_id",
            "activity_id", "sub_activity_id", "vendor_id", "classification", "quantity", "quantity_unit",
            "service_id", "charging_basis", "baseline_service_rate_id", "charge_category", "item_id", "item_kind",
            "tangible_id", "expense_type", "captured_rate", "override_rate", "currency", "amount", "standard_amount", "usd_amount",
        )
        same_charge = old is not None and all(fields.get(key) == getattr(old, key, None) for key in checked_keys)
        if same_charge and "rate_items" in fields:
            component_keys = ("baseline_service_rate_id", "charge_category", "quantity", "quantity_unit", "override_rate", "amount", "standard_amount", "usd_amount")
            def components(items: Sequence[Any]) -> list[tuple[Any, ...]]:
                return [tuple(getattr(item, key) for key in component_keys) for item in items]
            if old.rate_items:
                same_charge = components(old.rate_items) == components(fields["rate_items"])
        requested = data.worksheet_id or prior_worksheet
        inferred = self.occurrences.get(occurrence_id) if occurrence_id else None
        if requested:
            row = self.rows.get(requested)
            if row is None:
                raise HTTPException(status_code=422, detail="The selected worksheet does not belong to this daily sheet.")
            # Existing attribution is historical. Preserve a no-op/remarks edit
            # even if the funding chain or path eligibility has since changed.
            if row.id == prior_worksheet and same_charge:
                return row.id
            if occurrence_id and (inferred is None or (row.path_id and inferred.path_id != row.path_id)):
                raise HTTPException(status_code=422, detail="The selected worksheet does not match this line's wellbore occurrence.")
            self.validate_target(row, occurrence_id)
            return row.id
        if old is not None and occurrence_id == old.section_instance_id and (not self.managed or same_charge):
            return None  # Preserve historical Unassigned on a legacy round trip.
        if occurrence_id:
            if inferred is None:
                raise HTTPException(status_code=422, detail="The selected occurrence does not belong to this sheet's well.")
            if self.path_eligible(inferred.path_id, occurrence_id):
                return self.get_or_open(inferred.path_id)[0].id
            if self.managed:
                raise _no_dated_coverage(self.entry.cost_date)
            # Legacy callers may still price a locked occurrence. Without an
            # effective managed award that does not make it a booked path cost.
        if self.managed:
            raise HTTPException(status_code=422, detail="Select an eligible path worksheet or explicitly choose Common for this cost.")
        return None

    def allocation_rules(self, selected: list[DailyCostCommonAllocationIn] | None) -> dict[str, Decimal]:
        stored = self.saved_allocations()
        if selected is None:
            return {row.worksheet_id: row.percent for row in stored}
        shares = {item.worksheet_id: item.percent for item in selected}
        if len(shares) != len(selected) or sum(shares.values()) > 100:
            raise HTTPException(status_code=422, detail="Allocate to distinct path worksheets with a combined share no greater than 100%.")
        if shares and not any(row.bucket_key == _COMMON_BUCKET for row in self.rows.values()):
            raise HTTPException(status_code=422, detail="Open the Common worksheet before distributing its costs.")
        before = {row.worksheet_id: row.percent for row in stored}
        for key, percent in shares.items():
            row = self.rows.get(key)
            if row is None or row.path_id is None:
                raise HTTPException(status_code=422, detail="Allocate Common costs only to path worksheets under this daily sheet.")
            if before.get(key) != percent:
                self.validate_target(row, None, opening=True)
        return shares

    def saved_allocations(self) -> list[DailyCostCommonAllocation]:
        return list(self.db.scalars(select(DailyCostCommonAllocation).where(
            DailyCostCommonAllocation.organization_id == self.entry.organization_id,
            DailyCostCommonAllocation.entry_id == self.entry.id,
        )))


def _split_common_units(amount: Decimal, shares: list[Decimal]) -> list[Decimal]:
    """Largest remainders in ledger thousandths; stable input order breaks ties."""
    units = int(abs(amount) / MONEY)
    exact = [units * share / 100 for share in shares]
    whole = [int(value) for value in exact]
    order = sorted(range(len(shares)), key=lambda i: (-(exact[i] - whole[i]), i))
    for i in order[:units - sum(whole)]:
        whole[i] += 1
    quantum = -MONEY if amount < 0 else MONEY
    return [value * quantum for value in whole]


def _worksheet_summary(
    context: _Worksheets, lines: Iterable[Any], rules: dict[str, Decimal],
) -> tuple[list[DailyCostWorksheetOut], DailyCostAttributionAmount, int]:
    amounts: dict[str | None, DailyCostAttributionAmount] = defaultdict(DailyCostAttributionAmount)
    counts: dict[str | None, int] = defaultdict(int)
    for line in lines:
        key = line.worksheet_id if line.worksheet_id in context.rows else None
        counts[key] += 1
        amount = amounts[key]
        amount.native_by_currency[line.currency] = amount.native_by_currency.get(line.currency, Decimal(0)) + line.amount
        amount.standard_amount += line.standard_amount
        amount.amount_usd += line.usd_amount

    def order(row: DailyCostPathWorksheet) -> tuple[bool, int, str, str]:
        path = context.paths.get(row.path_id or "")
        return row.path_id is None, path.programme_order if path else 0, path.path_code if path else "", row.id

    worksheets = sorted(context.rows.values(), key=order)
    common = next((row for row in worksheets if row.bucket_key == _COMMON_BUCKET), None)
    distribution: dict[str, DailyCostAttributionAmount] = {}
    if common is not None:
        targets = sorted(row.id for row in worksheets if row.path_id and row.id in rules)
        keys = [*targets, common.id]
        shares = [rules[key] for key in targets]
        shares.append(Decimal(100) - sum(shares))
        source = amounts[common.id]
        native = {currency: _split_common_units(amount, shares) for currency, amount in source.native_by_currency.items()}
        standard = _split_common_units(source.standard_amount, shares)
        usd = _split_common_units(source.amount_usd, shares)
        distribution = {key: DailyCostAttributionAmount(
            native_by_currency={currency: values[i] for currency, values in native.items()},
            standard_amount=standard[i], amount_usd=usd[i],
        ) for i, key in enumerate(keys)}

    result = []
    for row in worksheets:
        path = context.paths.get(row.path_id or "")
        raw = amounts[row.id]
        distributed = distribution.get(row.id, DailyCostAttributionAmount())
        is_common = row.bucket_key == _COMMON_BUCKET
        if is_common:
            attributed = distributed
        else:
            native = dict(raw.native_by_currency)
            for currency, amount in distributed.native_by_currency.items():
                native[currency] = native.get(currency, Decimal(0)) + amount
            attributed = DailyCostAttributionAmount(
                native_by_currency=native, standard_amount=raw.standard_amount + distributed.standard_amount,
                amount_usd=raw.amount_usd + distributed.amount_usd,
            )
        single = len(raw.native_by_currency) == 1
        currency = next(iter(raw.native_by_currency)) if single else context.entry.standard_currency
        result.append(DailyCostWorksheetOut(
            id=row.id, path_id=row.path_id, path_code=path.path_code if path else "", path_type=path.path_type if path else "",
            bucket_key=row.bucket_key, is_common=is_common, status=context.entry.status, revision=row.revision,
            line_count=counts[row.id], amount=raw.native_by_currency[currency] if single else raw.standard_amount,
            amount_currency=currency, amount_usd=raw.amount_usd, standard_amount=raw.standard_amount,
            native_by_currency=raw.native_by_currency, allocation_percent=rules.get(row.id, Decimal(0)),
            distributed_amount=distributed, attributed_amount=attributed, created_at=as_utc(row.created_at), updated_at=as_utc(row.updated_at),
        ))
    return result, amounts[None], counts[None]


def _entry_lines(entry: DailyCostEntry) -> Iterable[Any]:
    for relationship in LINE_RELATIONSHIP.values():
        yield from getattr(entry, relationship)


def _validate_dated_posting(context: _Worksheets) -> None:
    if not context.managed:
        return
    if context.award is None:
        raise _no_dated_coverage(context.entry.cost_date)
    for line in _entry_lines(context.entry):
        worksheet = context.rows.get(line.worksheet_id)
        if worksheet is None:
            raise HTTPException(status_code=409, detail="Attribute each cost to an eligible path or Common before posting to this AFE.")
        context.validate_target(worksheet, line.section_instance_id)
    for target in context.allocation_rules(None):
        if target in context.rows:
            context.validate_target(context.rows[target], None, opening=True)


def _require_current_daily_cost(entry: DailyCostEntry, payload: DailyCostSaveIn) -> None:
    if payload.expected_updated_at and as_utc(payload.expected_updated_at) != as_utc(entry.updated_at):
        raise HTTPException(status_code=409, detail="This daily cost sheet changed. Reload it before applying your edits.")


def _save_allocation_rules(context: _Worksheets, shares: dict[str, Decimal], user: User, request: Request | None) -> None:
    stored = {row.worksheet_id: row for row in context.saved_allocations()}
    prior = {key: row.percent for key, row in stored.items()}
    if prior == shares:
        return
    entry = context.entry
    for key, row in stored.items():
        if key not in shares:
            context.db.delete(row)
    for key, percent in shares.items():
        if key in stored:
            stored[key].percent = percent
        else:
            context.db.add(DailyCostCommonAllocation(organization_id=entry.organization_id, entry_id=entry.id, worksheet_id=key, percent=percent))
    def describe(values: dict[str, Decimal]) -> str:
        return ", ".join(f"{context.rows[key].bucket_key}: {values[key]:g}%" for key in sorted(values)) or "none"
    _audit(context.db, user=user, action="allocate_common", entity_type="daily_cost", entity_id=entry.id,
           label=entry.daily_cost_code, summary=f"Common distribution changed from {describe(prior)} to {describe(shares)}.", request=request)


def ensure_worksheet(
    db: Session, organization_id: str, entry_id: str, data: DailyCostWorksheetIn, user: User, request: Request | None,
) -> list[DailyCostWorksheetOut]:
    """Explicitly open one worksheet under the existing locked Draft header."""
    try:
        with _WRITE_LOCK:
            entry = _get_entry(db, entry_id, organization_id, deleted=False, lock=True, lock_well=True)
            _require_scope_not_signed_off(db, entry, "opening a worksheet")
            if entry.status != "draft":
                raise HTTPException(status_code=409, detail="Worksheets can only be opened while the daily sheet is a draft.")
            context = _Worksheets(db, entry, persist=True)
            if data.path_id and data.path_id not in context.paths:
                raise HTTPException(status_code=422, detail="The selected path does not belong to this sheet's well.")
            if data.path_id and not context.path_eligible(data.path_id, opening=True) or not data.path_id and not context.can_open_common():
                raise _no_dated_coverage(entry.cost_date)
            row, created = context.get_or_open(data.path_id)
            if created:
                label = context.paths[data.path_id].path_code if data.path_id else "Common"
                audit.record(db, organization_id=organization_id, actor=user, action="daily_cost.worksheet_open",
                             entity_type="daily_cost_path_worksheet", entity_id=row.id,
                             entity_label=f"{entry.daily_cost_code} / {label}",
                             summary=f"Opened {label} worksheet for {entry.daily_cost_code}.", request=request)
            result = _worksheet_summary(context, _entry_lines(entry), context.allocation_rules(None))[0]
            _commit(db)
            return result
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_http_error(error, operation="opening a daily cost worksheet") from error


def list_entry_worksheets(db: Session, organization_id: str, entry_id: str) -> list[DailyCostWorksheetOut]:
    """Return persisted tabs without making writes on a GET or touching signed data."""
    entry = _get_entry(db, entry_id, organization_id, deleted=False)
    context = _Worksheets(db, entry)
    return _worksheet_summary(context, _entry_lines(entry), context.allocation_rules(None))[0]
