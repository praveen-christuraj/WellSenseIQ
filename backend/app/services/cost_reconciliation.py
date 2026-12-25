"""Services & Consumables Cost Reconciliation service & shared portfolio resolver.

Every downstream consumer (``daily_cost``, ``business_dashboard``, ``usage_reports``,
``casing_policy_report``, ``cost_intelligence``, ``assistant``, ``ai_context``)
reads reconciliation deltas through :func:`resolve_well_cost_reconciliation` or
:func:`resolve_portfolio_cost_reconciliation` so reconciliation math exists in
one place only and submitted daily cost sheets are never modified.

Mud settlement deltas are measured against the technical section cost.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
import re
from typing import Any, Iterable

from fastapi import HTTPException, Request, status
from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.cost_reconciliation import (
    ALLOWED_ALLOCATION_METHODS,
    ALLOWED_CONSUMABLE_CATEGORIES,
    ALLOWED_MODES,
    CATEGORY_TO_ITEM_KIND,
    AdjustmentFact,
    DateLineSpec,
    ReconciliationRecordSpec,
    RecordedLineFact,
    ResolutionOutput,
    TargetSpec,
    ZERO,
    build_source_line_key,
    build_target_signature,
    convert_amount,
    default_budget_key,
    is_mud_chemical_target,
    line_matches_target,
    money,
    resolve_reconciliation_deltas,
    targets_overlap,
    validate_date_lines_no_mix,
)
from app.models import (
    Afe,
    AfeServiceLine,
    CementAdditive,
    CostReconciliation,
    CostReconciliationDateLine,
    CostReconciliationEvent,
    Currency,
    DailyCostBaseline,
    DailyCostBaselineBudgetLine,
    DailyCostBaselineExchangeRate,
    DailyCostBaselineServiceRate,
    DailyCostConsumableLine,
    DailyCostEntry,
    DailyCostServiceLine,
    DailyCostServiceRateItem,
    DailyCostUnplannedSection,
    DrillBit,
    FuelType,
    HoleSection,
    Invoice,
    Rig,
    Service,
    User,
    Vendor,
    Well,
)
from app.schemas.cost_reconciliation import (
    AllocationPreviewRow,
    CostReconciliationBulkResult,
    CostReconciliationCreate,
    CostReconciliationDateLineIn,
    CostReconciliationDateLineOut,
    CostReconciliationEventOut,
    CostReconciliationExportAudit,
    CostReconciliationImportError,
    CostReconciliationImportRequest,
    CostReconciliationImportResponse,
    CostReconciliationItemDatesOut,
    CostReconciliationLedgerRow,
    CostReconciliationOut,
    CostReconciliationOverviewOut,
    CostReconciliationOverviewWellOut,
    CostReconciliationPreviewIn,
    CostReconciliationPreviewOut,
    CostReconciliationReference,
    CostReconciliationUpdate,
    CostReconciliationWorkspaceOut,
    ItemDateGroupOut,
    ItemRecordedLineOut,
    ReconInvoiceOption,
    ReconReferenceAfe,
    ReconReferenceConsumable,
    ReconReferenceCurrency,
    ReconReferenceOption,
    ReconReferenceRig,
    ReconReferenceService,
    ReconReferenceVendor,
    ReconReferenceWell,
    WorkspaceItemOut,
    WorkspaceKpisOut,
    WorkspaceSectionOption,
)
from app.models.cost_reconciliation import MudSettlementSource
from app.models.drilling_path import DailyCostPathWorksheet
from app.services import audit, well_lifecycle

MUD_EXCLUSION_MESSAGE = "Select a submitted mud section and fluid in the reconciliation workspace."

INVOICE_STAGE_OPTIONS: tuple[tuple[str, str, str], ...] = (
    ("actual_invoice", "Actual invoice", "Final vendor invoice replacing daily estimate or proforma."),
    ("proforma", "Proforma (awaiting actual)", "Provisional invoice pending final vendor invoice."),
    ("rate_adjustment", "Contract rate adjustment", "Revised contract or agreed unit rate applied post-job."),
    ("credit_debit_note", "Credit / debit note", "Commercial credit or debit adjustment against prior invoice."),
    ("lump_sum_settlement", "Lump-sum settlement", "Agreed close-out settlement covering the job."),
    ("other", "Other commercial reconciliation", "Other documented reconciliation adjustment."),
)

ALLOCATION_METHOD_OPTIONS: tuple[tuple[str, str, str], ...] = (
    ("proportional", "Proportional to recorded lines", "Distributes lump-sum delta across recorded Planned/UPA/NPT and section shares (exact rounding)."),
    ("planned_only", "Planned classification only", "Books 100% of lump-sum delta under Planned so NPT/UPA cost stays untouched."),
)

_CODE_SAFE = re.compile(r"[^A-Z0-9]+")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _actor_name(user: User) -> str:
    return (user.full_name or user.email or "").strip()[:255]


def _default_currency(db: Session, organization_id: str) -> str:
    row = db.scalar(
        select(Currency.currency_code)
        .where(
            Currency.organization_id == organization_id,
            Currency.is_deleted.is_(False),
            Currency.is_default.is_(True),
        )
        .limit(1)
    )
    if row:
        return str(row).upper()
    first = db.scalar(
        select(Currency.currency_code)
        .where(Currency.organization_id == organization_id, Currency.is_deleted.is_(False))
        .order_by(Currency.currency_code.asc())
        .limit(1)
    )
    return str(first).upper() if first else "USD"


def _label_pair(code: str, name: str) -> str:
    c = (code or "").strip()
    n = (name or "").strip()
    if c and n and c.lower() != n.lower():
        return f"{c} · {n}"
    return n or c


def _flush(db: Session, *, operation: str) -> None:
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        msg = str(exc.orig or exc).lower()
        if "uq_cost_recon_active_target" in msg:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active reconciliation already exists for that service/consumable scope on this AFE.",
            ) from exc
        if "uq_cost_recon_org_code" in msg:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Reconciliation code collision; please retry saving.",
            ) from exc
        if "uq_cost_recon_date_line" in msg:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Duplicate operating date / line row in date-wise reconciliation.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Database constraint rejected {operation}.",
        ) from exc


def _next_code(db: Session, organization_id: str, well_code: str) -> str:
    slug = _CODE_SAFE.sub("", (well_code or "WELL").upper())[:18] or "WELL"
    prefix = f"REC-{slug}-"
    existing_codes = list(
        db.scalars(
            select(CostReconciliation.reconciliation_code).where(
                CostReconciliation.organization_id == organization_id,
                CostReconciliation.reconciliation_code.like(f"{prefix}%"),
            )
        ).all()
    )
    highest = 0
    for code in existing_codes:
        tail = str(code)[len(prefix):]
        if tail.isdigit():
            highest = max(highest, int(tail))
    return f"{prefix}{highest + 1:04d}"


def _latest_baseline_for_afe(db: Session, organization_id: str, afe_id: str) -> DailyCostBaseline | None:
    return db.scalar(
        select(DailyCostBaseline)
        .where(
            DailyCostBaseline.organization_id == organization_id,
            DailyCostBaseline.afe_id == afe_id,
        )
        .order_by(DailyCostBaseline.locked_at.desc(), DailyCostBaseline.id.desc())
        .limit(1)
    )


def _baseline_fx_map(db: Session, baseline_id: str | None) -> dict[str, Decimal]:
    if not baseline_id:
        return {}
    rows = db.execute(
        select(DailyCostBaselineExchangeRate.currency_code, DailyCostBaselineExchangeRate.rate)
        .where(DailyCostBaselineExchangeRate.baseline_id == baseline_id)
    ).all()
    return {str(code).upper(): money(rate) for code, rate in rows if rate and Decimal(rate) > 0}


def _afe_currency_and_usd_fx(
    db: Session,
    organization_id: str,
    afe: Afe,
    baseline: DailyCostBaseline | None = None,
) -> tuple[str, Decimal, dict[str, Decimal], date | None]:
    bl = baseline or _latest_baseline_for_afe(db, organization_id, afe.id)
    latest_entry = db.execute(
        select(
            DailyCostEntry.standard_currency,
            DailyCostEntry.usd_exchange_rate,
            DailyCostEntry.cost_date,
        )
        .where(
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.afe_id == afe.id,
            DailyCostEntry.is_deleted.is_(False),
        )
        .order_by(DailyCostEntry.cost_date.desc(), DailyCostEntry.id.desc())
        .limit(1)
    ).first()
    std_currency = (
        (bl.standard_currency if bl and bl.standard_currency else "")
        or (latest_entry[0] if latest_entry and latest_entry[0] else "")
        or (getattr(afe, "standard_currency", "") or getattr(afe, "currency_code", "") or "")
        or _default_currency(db, organization_id)
    ).upper()
    fx_map = _baseline_fx_map(db, bl.id if bl else None)
    fx_map.setdefault(std_currency, Decimal("1.000"))
    if std_currency == "USD":
        usd_fx = Decimal("1.000")
    elif latest_entry and latest_entry[1] and Decimal(latest_entry[1]) > 0:
        usd_fx = money(latest_entry[1])
    elif "USD" in fx_map and fx_map["USD"] > 0:
        # baseline stores 1 foreign = rate standard -> 1 standard = 1 / rate USD
        usd_fx = money(Decimal("1") / fx_map["USD"])
        if usd_fx <= 0:
            usd_fx = Decimal("1.000")
    else:
        usd_fx = Decimal("1.000")
    latest_date = latest_entry[2] if latest_entry else None
    return std_currency, usd_fx, fx_map, latest_date


def _resolve_input_fx(
    input_currency: str,
    standard_currency: str,
    supplied_fx: Decimal | None,
    fx_map: dict[str, Decimal],
) -> Decimal:
    ic = input_currency.strip().upper()
    sc = standard_currency.strip().upper()
    if ic == sc:
        return Decimal("1.000")
    if supplied_fx is not None:
        if supplied_fx <= 0:
            raise HTTPException(status_code=422, detail="Exchange rate must be greater than zero.")
        return money(supplied_fx)
    if ic in fx_map and fx_map[ic] > 0:
        return money(fx_map[ic])
    raise HTTPException(
        status_code=422,
        detail=(
            f"Exchange rate from {ic} to AFE standard currency {sc} is required "
            "(no locked baseline FX rate found for this currency)."
        ),
    )


def _mud_groups(db: Session, org: str, rows: list[RecordedLineFact]) -> list[RecordedLineFact]:
    """Turn submitted purchases into technical section totals with traceable sources."""
    from dataclasses import replace
    from uuid import NAMESPACE_URL, uuid5

    from app.domain.cost_reconciliation import allocate_largest_remainder
    from app.models.mud_cost import MudCostSectionSetting
    from app.services.mud_cost import reconcile_well

    if not rows:
        return []
    wells = {ln.well_id for ln in rows}
    settings = {
        (s.well_id, s.section_scope, s.hole_section_id): s.mud_type
        for s in db.scalars(select(MudCostSectionSetting).where(
            MudCostSectionSetting.organization_id == org, MudCostSectionSetting.well_id.in_(wells)
        ))
    }
    memberships = {
        source.line_id: (group_id, source.mud_type)
        for source, group_id in db.execute(
            select(MudSettlementSource, CostReconciliation.item_id)
            .join(CostReconciliation, CostReconciliation.id == MudSettlementSource.reconciliation_id)
            .where(CostReconciliation.organization_id == org, CostReconciliation.well_id.in_(wells),
                   CostReconciliation.is_deleted.is_(False))
        )
    }
    # Allocate once across every submitted line, even in a single-AFE view.
    weights = defaultdict(list)
    for wid, scope, hole, lid, amount in db.execute(
        select(DailyCostEntry.well_id, Afe.configuration_scope, DailyCostConsumableLine.hole_section_id,
               DailyCostConsumableLine.id, DailyCostConsumableLine.standard_amount)
        .select_from(DailyCostConsumableLine)
        .join(DailyCostEntry, DailyCostEntry.id == DailyCostConsumableLine.entry_id)
        .join(Afe, Afe.id == DailyCostEntry.afe_id)
        .where(DailyCostEntry.organization_id == org, DailyCostConsumableLine.organization_id == org,
               Afe.organization_id == org, DailyCostEntry.well_id.in_(wells), DailyCostEntry.status == "submitted",
               DailyCostEntry.is_deleted.is_(False), DailyCostConsumableLine.category == "Mud Chemicals",
               DailyCostConsumableLine.unplanned_section_id.is_(None))
        .order_by(DailyCostEntry.cost_date, DailyCostConsumableLine.id)
    ):
        weights[wid, scope, hole].append((lid, money(amount)))
    technical = {}
    for well in db.scalars(select(Well).where(Well.organization_id == org, Well.id.in_(wells))):
        for section in reconcile_well(db, org, well, include_draft=False).sections:
            if section.reconciled_cost is not None:
                entries = weights[well.id, section.section_scope, section.hole_section_id]
                if entries:
                    shares = allocate_largest_remainder(money(section.reconciled_cost), [v for _, v in entries])
                    technical.update({lid: share for (lid, _), share in zip(entries, shares)})

    groups = defaultdict(list)
    for ln in rows:
        key = ln.well_id, ln.scope, ln.hole_section_id
        group_id, fluid = memberships.get(ln.line_id, ("", settings.get(key, "")))
        groups[ln.afe_id, key, ln.unplanned_section_id, ln.path_id, ln.section_instance_id, fluid, group_id].append(ln)
    result = []
    for (afe, key, us, path, occurrence, fluid, group_id), lines in groups.items():
        lines.sort(key=lambda ln: (ln.cost_date, ln.line_id))
        # Membership changes invalidate an open editor. Saved batches keep their ID.
        if not group_id:
            identity = "|".join([org, afe, *key, us, path, occurrence, fluid, *(ln.line_id for ln in lines)])
            group_id = str(uuid5(NAMESPACE_URL, identity))
        for ln in lines:
            share = technical.get(ln.line_id, ln.standard_amount)
            usd = ln.usd_amount if share == ln.standard_amount else money(share * ln.usd_fx)
            result.append(replace(
                ln, item_kind="mud_section", item_id=group_id, item_code=fluid or "Unassigned",
                item_name=f"Mud Chemicals · {ln.section_code or ln.section_name} · {fluid or 'Unassigned'}"
                          + (f" · path {path[:8]}" if path else "")
                          + (f" · section {occurrence[:8]}" if occurrence else ""),
                raw_mud_amount=ln.standard_amount, standard_amount=share, usd_amount=usd, uom="",
            ))
    return result


def _load_recorded_lines(
    db: Session,
    organization_id: str,
    *,
    afe_ids: Iterable[str],
    include_draft: bool = True,
    include_mud: bool = True,
) -> list[RecordedLineFact]:
    """Load full-history Services & Consumables lines for the specified AFEs.

    Splits ``DailyCostServiceLine`` rows that hold ``DailyCostServiceRateItem``
    children identically to ``daily_cost._line_union`` so budget keys and
    charge categories never double-count. Only submitted mud purchases qualify for settlement.
    """
    afe_id_list = sorted({aid for aid in afe_ids if aid})
    if not afe_id_list:
        return []

    facts: list[RecordedLineFact] = []
    status_filter = () if include_draft else (DailyCostEntry.status == "submitted",)

    # 1a. Service lines WITHOUT rate_items
    has_rate_items = exists(
        select(DailyCostServiceRateItem.id).where(
            DailyCostServiceRateItem.service_line_id == DailyCostServiceLine.id
        )
    )
    svc_plain_stmt = (
        select(
            DailyCostEntry.id,
            DailyCostEntry.well_id,
            DailyCostEntry.afe_id,
            Afe.configuration_scope,
            DailyCostEntry.cost_date,
            DailyCostEntry.status,
            DailyCostEntry.standard_currency,
            DailyCostServiceLine.id,
            DailyCostServiceLine.service_id,
            DailyCostServiceLine.service_code_snapshot,
            DailyCostServiceLine.service_name_snapshot,
            DailyCostServiceLine.service_group_snapshot,
            DailyCostServiceLine.quantity_unit,
            DailyCostServiceLine.budget_key,
            DailyCostServiceLine.unplanned_section_id,
            DailyCostServiceLine.hole_section_id,
            DailyCostServiceLine.section_code_snapshot,
            DailyCostServiceLine.section_name_snapshot,
            DailyCostServiceLine.phase_id,
            DailyCostServiceLine.phase_code_snapshot,
            DailyCostServiceLine.phase_name_snapshot,
            DailyCostServiceLine.activity_id,
            DailyCostServiceLine.activity_code_snapshot,
            DailyCostServiceLine.activity_name_snapshot,
            DailyCostServiceLine.sub_activity_id,
            DailyCostServiceLine.sub_activity_code_snapshot,
            DailyCostServiceLine.sub_activity_name_snapshot,
            DailyCostServiceLine.classification,
            DailyCostServiceLine.vendor_id,
            DailyCostServiceLine.vendor_code_snapshot,
            DailyCostServiceLine.vendor_name_snapshot,
            DailyCostServiceLine.party_name,
            DailyCostServiceLine.charging_basis,
            DailyCostServiceLine.charge_category,
            DailyCostServiceLine.standard_amount,
            DailyCostServiceLine.usd_amount,
        )
        .select_from(DailyCostServiceLine)
        .join(DailyCostEntry, DailyCostServiceLine.entry_id == DailyCostEntry.id)
        .join(Afe, DailyCostEntry.afe_id == Afe.id)
        .where(
            DailyCostServiceLine.organization_id == organization_id,
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.is_deleted.is_(False),
            DailyCostEntry.afe_id.in_(afe_id_list),
            ~has_rate_items,
            *status_filter,
        )
    )
    for row in db.execute(svc_plain_stmt).all():
        facts.append(
            RecordedLineFact(
                entry_id=row[0],
                well_id=row[1],
                afe_id=row[2],
                scope=row[3] or "drilling",
                cost_date=row[4],
                entry_status=row[5] or "submitted",
                standard_currency=(row[6] or "USD").upper(),
                cost_group="Services",
                line_id=row[7],
                rate_item_id="",
                service_id=row[8] or "",
                item_code=row[9] or "",
                item_name=row[10] or "",
                service_group=row[11] or "",
                uom=row[12] or "",
                budget_key=row[13] or "",
                unplanned_section_id=row[14] or "",
                hole_section_id=row[15] or "",
                section_code=row[16] or "",
                section_name=row[17] or "",
                phase_id=row[18] or "",
                phase_code=row[19] or "",
                phase_name=row[20] or "",
                activity_id=row[21] or "",
                activity_code=row[22] or "",
                activity_name=row[23] or "",
                sub_activity_id=row[24] or "",
                sub_activity_code=row[25] or "",
                sub_activity_name=row[26] or "",
                classification=row[27] or "Planned",
                vendor_id=row[28] or "",
                vendor_code=row[29] or "",
                vendor_name=row[30] or "",
                party_name=row[31] or "",
                charging_basis=row[32] or "",
                charge_category=row[33] or "",
                standard_amount=money(row[34]),
                usd_amount=money(row[35]),
            )
        )

    # 1b. Service rate_items (split multi-component service lines)
    svc_ri_stmt = (
        select(
            DailyCostEntry.id,
            DailyCostEntry.well_id,
            DailyCostEntry.afe_id,
            Afe.configuration_scope,
            DailyCostEntry.cost_date,
            DailyCostEntry.status,
            DailyCostEntry.standard_currency,
            DailyCostServiceLine.id,
            DailyCostServiceRateItem.id,
            DailyCostServiceLine.service_id,
            DailyCostServiceLine.service_code_snapshot,
            DailyCostServiceLine.service_name_snapshot,
            DailyCostServiceLine.service_group_snapshot,
            DailyCostServiceRateItem.quantity_unit,
            DailyCostServiceRateItem.budget_key,
            DailyCostServiceLine.unplanned_section_id,
            DailyCostServiceLine.hole_section_id,
            DailyCostServiceLine.section_code_snapshot,
            DailyCostServiceLine.section_name_snapshot,
            DailyCostServiceLine.phase_id,
            DailyCostServiceLine.phase_code_snapshot,
            DailyCostServiceLine.phase_name_snapshot,
            DailyCostServiceLine.activity_id,
            DailyCostServiceLine.activity_code_snapshot,
            DailyCostServiceLine.activity_name_snapshot,
            DailyCostServiceLine.sub_activity_id,
            DailyCostServiceLine.sub_activity_code_snapshot,
            DailyCostServiceLine.sub_activity_name_snapshot,
            DailyCostServiceLine.classification,
            DailyCostServiceLine.vendor_id,
            DailyCostServiceLine.vendor_code_snapshot,
            DailyCostServiceLine.vendor_name_snapshot,
            DailyCostServiceLine.party_name,
            DailyCostServiceRateItem.charging_basis,
            DailyCostServiceRateItem.charge_category,
            DailyCostServiceRateItem.standard_amount,
            DailyCostServiceRateItem.usd_amount,
        )
        .select_from(DailyCostServiceRateItem)
        .join(DailyCostServiceLine, DailyCostServiceRateItem.service_line_id == DailyCostServiceLine.id)
        .join(DailyCostEntry, DailyCostServiceLine.entry_id == DailyCostEntry.id)
        .join(Afe, DailyCostEntry.afe_id == Afe.id)
        .where(
            DailyCostServiceLine.organization_id == organization_id,
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.is_deleted.is_(False),
            DailyCostEntry.afe_id.in_(afe_id_list),
            *status_filter,
        )
    )
    for row in db.execute(svc_ri_stmt).all():
        facts.append(
            RecordedLineFact(
                entry_id=row[0],
                well_id=row[1],
                afe_id=row[2],
                scope=row[3] or "drilling",
                cost_date=row[4],
                entry_status=row[5] or "submitted",
                standard_currency=(row[6] or "USD").upper(),
                cost_group="Services",
                line_id=row[7],
                rate_item_id=row[8] or "",
                service_id=row[9] or "",
                item_code=row[10] or "",
                item_name=row[11] or "",
                service_group=row[12] or "",
                uom=row[13] or "",
                budget_key=row[14] or "",
                unplanned_section_id=row[15] or "",
                hole_section_id=row[16] or "",
                section_code=row[17] or "",
                section_name=row[18] or "",
                phase_id=row[19] or "",
                phase_code=row[20] or "",
                phase_name=row[21] or "",
                activity_id=row[22] or "",
                activity_code=row[23] or "",
                activity_name=row[24] or "",
                sub_activity_id=row[25] or "",
                sub_activity_code=row[26] or "",
                sub_activity_name=row[27] or "",
                classification=row[28] or "Planned",
                vendor_id=row[29] or "",
                vendor_code=row[30] or "",
                vendor_name=row[31] or "",
                party_name=row[32] or "",
                charging_basis=row[33] or "",
                charge_category=row[34] or "",
                standard_amount=money(row[35]),
                usd_amount=money(row[36]),
            )
        )

    mud_lines: list[RecordedLineFact] = []
    cons_stmt = (
        select(
            DailyCostEntry.id,
            DailyCostEntry.well_id,
            DailyCostEntry.afe_id,
            Afe.configuration_scope,
            DailyCostEntry.cost_date,
            DailyCostEntry.status,
            DailyCostEntry.standard_currency,
            DailyCostConsumableLine.id,
            DailyCostConsumableLine.category,
            DailyCostConsumableLine.item_kind,
            DailyCostConsumableLine.item_id,
            DailyCostConsumableLine.item_code_snapshot,
            DailyCostConsumableLine.item_name_snapshot,
            DailyCostConsumableLine.uom,
            DailyCostConsumableLine.budget_key,
            DailyCostConsumableLine.unplanned_section_id,
            DailyCostConsumableLine.hole_section_id,
            DailyCostConsumableLine.section_code_snapshot,
            DailyCostConsumableLine.section_name_snapshot,
            DailyCostConsumableLine.phase_id,
            DailyCostConsumableLine.phase_code_snapshot,
            DailyCostConsumableLine.phase_name_snapshot,
            DailyCostConsumableLine.activity_id,
            DailyCostConsumableLine.activity_code_snapshot,
            DailyCostConsumableLine.activity_name_snapshot,
            DailyCostConsumableLine.sub_activity_id,
            DailyCostConsumableLine.sub_activity_code_snapshot,
            DailyCostConsumableLine.sub_activity_name_snapshot,
            DailyCostConsumableLine.classification,
            DailyCostConsumableLine.vendor_id,
            DailyCostConsumableLine.vendor_code_snapshot,
            DailyCostConsumableLine.vendor_name_snapshot,
            DailyCostConsumableLine.party_name,
            DailyCostConsumableLine.standard_amount,
            DailyCostConsumableLine.usd_amount,
            func.coalesce(DailyCostPathWorksheet.path_id, DailyCostEntry.path_id),
            DailyCostEntry.usd_exchange_rate, DailyCostConsumableLine.section_instance_id,
        )
        .select_from(DailyCostConsumableLine)
        .outerjoin(DailyCostPathWorksheet, (DailyCostPathWorksheet.id == DailyCostConsumableLine.worksheet_id)
                   & (DailyCostPathWorksheet.organization_id == organization_id)
                   & (DailyCostPathWorksheet.entry_id == DailyCostConsumableLine.entry_id))
        .join(DailyCostEntry, DailyCostConsumableLine.entry_id == DailyCostEntry.id)
        .join(Afe, DailyCostEntry.afe_id == Afe.id)
        .where(
            DailyCostConsumableLine.organization_id == organization_id,
            DailyCostEntry.organization_id == organization_id,
            DailyCostEntry.is_deleted.is_(False),
            DailyCostEntry.afe_id.in_(afe_id_list),
            DailyCostConsumableLine.category.in_([*ALLOWED_CONSUMABLE_CATEGORIES, "Mud Chemicals"] if include_mud else ALLOWED_CONSUMABLE_CATEGORIES),
            *status_filter,
        )
    )
    for row in db.execute(cons_stmt).all():
        mud = row[8] == "Mud Chemicals"
        if mud and row[5] != "submitted":
            continue
        (mud_lines if mud else facts).append(
            RecordedLineFact(
                entry_id=row[0],
                well_id=row[1],
                afe_id=row[2],
                scope=row[3] or "drilling",
                cost_date=row[4],
                entry_status=row[5] or "submitted",
                standard_currency=(row[6] or "USD").upper(),
                cost_group="Consumables",
                line_id=row[7],
                consumable_category=row[8] or "",
                item_kind=row[9] or "",
                item_id=row[10] or "",
                item_code=row[11] or "",
                item_name=row[12] or "",
                uom=row[13] or "",
                budget_key=row[14] or "",
                unplanned_section_id=row[15] or "",
                hole_section_id=row[16] or "",
                section_code=row[17] or "",
                section_name=row[18] or "",
                phase_id=row[19] or "",
                phase_code=row[20] or "",
                phase_name=row[21] or "",
                activity_id=row[22] or "",
                activity_code=row[23] or "",
                activity_name=row[24] or "",
                sub_activity_id=row[25] or "",
                sub_activity_code=row[26] or "",
                sub_activity_name=row[27] or "",
                classification=row[28] or "Planned",
                vendor_id=row[29] or "",
                vendor_code=row[30] or "",
                vendor_name=row[31] or "",
                party_name=row[32] or "",
                standard_amount=money(row[33]),
                usd_amount=money(row[34]),
                path_id=row[35] or "", usd_fx=money(row[36] or 1), section_instance_id=row[37] or "",
            )
        )

    return facts + _mud_groups(db, organization_id, mud_lines)


def _model_to_target(row: CostReconciliation) -> TargetSpec:
    return TargetSpec(
        cost_group=row.cost_group,
        target_kind=row.target_kind,
        service_id=row.service_id or "",
        consumable_category=row.consumable_category or "",
        item_kind=row.item_kind or "",
        item_id=row.item_id or "",
        unplanned_section_id=row.unplanned_section_id or "",
        hole_section_id=row.hole_section_id or "",
        charge_category=row.charge_category or "",
        target_budget_key=row.target_budget_key or "",
        label=_label_pair(row.item_code_snapshot, row.item_name_snapshot),
        code=row.reconciliation_code,
    )


def _model_to_spec(row: CostReconciliation) -> ReconciliationRecordSpec:
    std_cur = (row.standard_currency or "USD").upper()
    usd_fx = money(row.usd_exchange_rate) if row.usd_exchange_rate and row.usd_exchange_rate > 0 else Decimal("1.000")
    ls_std = money(row.lump_sum_standard_amount)
    ls_usd = ls_std if std_cur == "USD" else convert_amount(ls_std, usd_fx)
    return ReconciliationRecordSpec(
        id=row.id,
        reconciliation_code=row.reconciliation_code,
        well_id=row.well_id,
        afe_id=row.afe_id,
        scope=row.scope or "drilling",
        status=row.status,
        mode=row.reconciliation_mode,
        allocation_method=row.allocation_method or "proportional",
        effective_date=row.effective_date,
        standard_currency=std_cur,
        usd_exchange_rate=usd_fx,
        target=_model_to_target(row),
        is_afe_planned=bool(row.is_afe_planned),
        is_unplanned_section=bool(row.is_unplanned_section),
        is_invoice_only=bool(row.is_invoice_only),
        item_code=row.item_code_snapshot or "",
        item_name=row.item_name_snapshot or "",
        service_group=row.service_group_snapshot or "",
        section_code=row.section_code_snapshot or "",
        section_name=row.section_name_snapshot or "",
        uom=row.uom_snapshot or "",
        vendor_id=row.vendor_id or "",
        vendor_code=row.vendor_code_snapshot or "",
        vendor_name=row.vendor_name_snapshot or "",
        recorded_standard_snapshot=money(row.recorded_standard_snapshot),
        lump_sum_standard_amount=ls_std,
        lump_sum_usd_amount=ls_usd,
        invoice_stage=row.invoice_stage or "actual_invoice",
        proforma_reference=row.proforma_reference or "",
        invoice_number=row.invoice_number or "",
        invoice_date=row.invoice_date,
        remarks=row.remarks or "",
        date_lines=tuple(
            DateLineSpec(
                cost_date=dl.cost_date,
                reconciled_standard_amount=money(dl.reconciled_standard_amount),
                reconciled_usd_amount=money(dl.reconciled_usd_amount),
                recorded_standard_snapshot=money(dl.recorded_standard_snapshot),
                source_line_id=dl.source_line_id or "",
                source_rate_item_id=dl.source_rate_item_id or "",
                hole_section_id=dl.hole_section_id or "",
                phase_id=dl.phase_id or "",
                activity_id=dl.activity_id or "",
                classification_snapshot=dl.classification_snapshot or "",
                charge_category_snapshot=dl.charge_category_snapshot or "",
                invoice_number=dl.invoice_number or "",
                invoice_stage=dl.invoice_stage or "",
                remarks=dl.remarks or "",
            )
            for dl in row.date_lines
        ),
    )


# ── Shared resolvers (used by ALL downstream reports & dashboards) ──────────


def resolve_portfolio_cost_reconciliation(
    db: Session,
    organization_id: str,
    well_ids: Iterable[str] | None = None,
    *,
    afe_id: str | None = None,
    scope: str | None = None,
    currency: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_draft: bool = True,
) -> ResolutionOutput:
    """Batch-resolve active Services & Consumables reconciliations across wells.

    Fast-path: runs a single indexed query on ``cost_reconciliations`` first and
    returns immediately without touching daily cost lines when zero matching
    reconciliations exist.
    """
    stmt = select(CostReconciliation).where(
        CostReconciliation.organization_id == organization_id,
        CostReconciliation.is_deleted.is_(False),
    )
    if well_ids is not None:
        id_list = sorted({wid for wid in well_ids if wid})
        if not id_list:
            return ResolutionOutput()
        stmt = stmt.where(CostReconciliation.well_id.in_(id_list))
    if afe_id:
        stmt = stmt.where(CostReconciliation.afe_id == afe_id)
    if scope:
        stmt = stmt.where(CostReconciliation.scope == scope)
    if currency:
        stmt = stmt.where(func.upper(CostReconciliation.standard_currency) == currency.strip().upper())
    if not include_draft:
        stmt = stmt.where(CostReconciliation.status == "finalized")

    stmt = stmt.where((CostReconciliation.item_kind != "mud_section") | (CostReconciliation.status == "finalized"))
    rows = list(db.scalars(stmt.order_by(CostReconciliation.reconciliation_code.asc())).all())
    if not rows:
        return ResolutionOutput()

    afe_ids = {r.afe_id for r in rows}
    recorded_lines = _load_recorded_lines(
        db, organization_id, afe_ids=afe_ids, include_draft=include_draft,
        include_mud=any(r.item_kind == "mud_section" for r in rows),
    )
    specs = [_model_to_spec(r) for r in rows]
    return resolve_reconciliation_deltas(specs, recorded_lines, date_from=date_from, date_to=date_to)


def resolve_well_cost_reconciliation(
    db: Session,
    organization_id: str,
    well_id: str,
    *,
    afe_id: str | None = None,
    scope: str | None = None,
    currency: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_draft: bool = True,
) -> ResolutionOutput:
    """Resolve active Services & Consumables reconciliations for one well."""
    return resolve_portfolio_cost_reconciliation(
        db,
        organization_id,
        [well_id],
        afe_id=afe_id,
        scope=scope,
        currency=currency,
        date_from=date_from,
        date_to=date_to,
        include_draft=include_draft,
    )


def cost_reconciliation_overview(
    db: Session,
    organization_id: str,
    *,
    well_ids: Iterable[str] | None = None,
    scope: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_draft: bool = True,
) -> CostReconciliationOverviewOut:
    """Single-request per-(well, currency) summary mirroring mud-reconciliation-overview."""
    res = resolve_portfolio_cost_reconciliation(
        db,
        organization_id,
        well_ids,
        scope=scope,
        date_from=date_from,
        date_to=date_to,
        include_draft=include_draft,
    )
    if not res.summaries:
        return CostReconciliationOverviewOut(wells=[])

    buckets: dict[tuple[str, str], dict[str, Any]] = {}
    for s in res.summaries:
        key = (s.well_id, s.standard_currency)
        b = buckets.setdefault(
            key,
            {
                "well_id": s.well_id,
                "scope": scope or "",
                "currency": s.standard_currency,
                "services_adjustment": ZERO,
                "consumables_adjustment": ZERO,
                "total_adjustment": ZERO,
                "unplanned_section_adjustment": ZERO,
                "total_adjustment_usd": ZERO,
                "reconciled_items_count": 0,
                "draft_items_count": 0,
                "finalized_items_count": 0,
                "proforma_pending_count": 0,
            },
        )
        if s.cost_group == "Services":
            b["services_adjustment"] = money(b["services_adjustment"] + s.adjustment_window_standard)
        else:
            b["consumables_adjustment"] = money(b["consumables_adjustment"] + s.adjustment_window_standard)
        b["total_adjustment"] = money(b["total_adjustment"] + s.adjustment_window_standard)
        if s.is_unplanned_section:
            b["unplanned_section_adjustment"] = money(
                b["unplanned_section_adjustment"] + s.adjustment_window_standard
            )
        b["total_adjustment_usd"] = money(b["total_adjustment_usd"] + s.adjustment_window_usd)
        b["reconciled_items_count"] += 1
        if s.status == "draft":
            b["draft_items_count"] += 1
        else:
            b["finalized_items_count"] += 1
        if s.invoice_stage == "proforma":
            b["proforma_pending_count"] += 1

    return CostReconciliationOverviewOut(
        wells=[
            CostReconciliationOverviewWellOut(**b, has_reconciliation=True)
            for _, b in sorted(buckets.items())
        ]
    )


def facts_by_well(res: ResolutionOutput) -> dict[str, list[AdjustmentFact]]:
    grouped: dict[str, list[AdjustmentFact]] = defaultdict(list)
    for fact in res.facts:
        grouped[fact.well_id].append(fact)
    return grouped


# ── Serialization helpers ───────────────────────────────────────────────────


def _serialize_reconciliation(
    row: CostReconciliation,
    recorded_lines: Iterable[RecordedLineFact] | None = None,
    *,
    include_events: bool = False,
) -> CostReconciliationOut:
    target = _model_to_target(row)
    std_cur = (row.standard_currency or "USD").upper()
    matched = (
        [ln for ln in recorded_lines if ln.afe_id == row.afe_id and line_matches_target(ln, target)]
        if recorded_lines is not None
        else None
    )

    date_lines_out: list[CostReconciliationDateLineOut] = []
    by_date: dict[date, list[RecordedLineFact]] = defaultdict(list)
    if matched is not None:
        for ln in matched:
            by_date[ln.cost_date].append(ln)

    live_dl_drift_total = ZERO
    live_dl_changed = False
    live_dl_adj_total = ZERO
    live_dl_adj_usd_total = ZERO

    for dl in row.date_lines:
        if matched is not None:
            day_lines = by_date.get(dl.cost_date, [])
            if dl.source_line_id:
                t_lines = [
                    ln for ln in day_lines
                    if ln.line_id == dl.source_line_id
                    and (not dl.source_rate_item_id or ln.rate_item_id == dl.source_rate_item_id)
                ]
            else:
                t_lines = day_lines
            live_std = money(sum((ln.standard_amount for ln in t_lines), ZERO))
            live_usd = money(sum((ln.usd_amount for ln in t_lines), ZERO))
            drift = money(live_std - money(dl.recorded_standard_snapshot))
            changed = drift != ZERO
            if changed:
                live_dl_changed = True
                live_dl_drift_total = money(live_dl_drift_total + drift)
            adj_std = money(money(dl.reconciled_standard_amount) - live_std)
            rec_usd = money(dl.reconciled_standard_amount) if std_cur == "USD" else money(dl.reconciled_usd_amount)
            live_dl_adj_total = money(live_dl_adj_total + adj_std)
            live_dl_adj_usd_total = money(live_dl_adj_usd_total + money(rec_usd - live_usd))
        else:
            live_std = money(dl.recorded_standard_snapshot)
            drift = ZERO
            changed = False
            adj_std = money(dl.adjustment_standard_snapshot)

        date_lines_out.append(
            CostReconciliationDateLineOut(
                id=dl.id,
                reconciliation_id=dl.reconciliation_id,
                entry_id=dl.entry_id,
                cost_date=dl.cost_date,
                source_line_id=dl.source_line_id,
                source_rate_item_id=dl.source_rate_item_id,
                source_line_key=dl.source_line_key or "",
                source_line_label=dl.source_line_label_snapshot or "",
                hole_section_id=dl.hole_section_id,
                phase_id=dl.phase_id,
                activity_id=dl.activity_id,
                classification=dl.classification_snapshot or "",
                charge_category=dl.charge_category_snapshot or "",
                recorded_standard_snapshot=money(dl.recorded_standard_snapshot),
                live_recorded_standard=live_std,
                recorded_changed=changed,
                recorded_drift=drift,
                input_currency=dl.input_currency,
                exchange_rate=money(dl.exchange_rate),
                reconciled_native_amount=money(dl.reconciled_native_amount),
                reconciled_standard_amount=money(dl.reconciled_standard_amount),
                usd_exchange_rate=money(dl.usd_exchange_rate),
                reconciled_usd_amount=money(dl.reconciled_usd_amount),
                adjustment_standard=adj_std,
                invoice_stage=dl.invoice_stage or "",
                invoice_number=dl.invoice_number or "",
                invoice_date=dl.invoice_date,
                remarks=dl.remarks or "",
                sort_order=dl.sort_order,
            )
        )

    if matched is not None:
        live_recorded = money(sum((ln.standard_amount for ln in matched), ZERO))
        live_recorded_usd = money(sum((ln.usd_amount for ln in matched), ZERO))
        if row.reconciliation_mode == "lump_sum":
            rec_std_total = money(row.lump_sum_standard_amount)
            usd_fx = money(row.usd_exchange_rate) if row.usd_exchange_rate > 0 else Decimal("1.000")
            rec_usd_total = rec_std_total if std_cur == "USD" else convert_amount(rec_std_total, usd_fx)
            adj_std_total = money(rec_std_total - live_recorded)
            adj_usd_total = money(rec_usd_total - live_recorded_usd)
            drift_val = money(live_recorded - money(row.recorded_standard_snapshot))
            changed_flag = drift_val != ZERO
        else:
            rec_std_total = money(live_recorded + live_dl_adj_total)
            rec_usd_total = money(live_recorded_usd + live_dl_adj_usd_total)
            adj_std_total = live_dl_adj_total
            adj_usd_total = live_dl_adj_usd_total
            drift_val = live_dl_drift_total
            changed_flag = live_dl_changed
    else:
        live_recorded = money(row.recorded_standard_snapshot)
        rec_std_total = money(row.reconciled_standard_total)
        rec_usd_total = money(row.reconciled_usd_total)
        adj_std_total = money(row.adjustment_standard_snapshot)
        adj_usd_total = money(row.adjustment_usd_snapshot)
        drift_val = ZERO
        changed_flag = False

    events_out = (
        [
            CostReconciliationEventOut(
                id=ev.id,
                revision=ev.revision,
                action=ev.action,
                reconciliation_mode=ev.reconciliation_mode,
                previous_standard_total=money(ev.previous_standard_total) if ev.previous_standard_total is not None else None,
                new_standard_total=money(ev.new_standard_total),
                delta_standard=money(ev.delta_standard),
                standard_currency=ev.standard_currency,
                invoice_stage=ev.invoice_stage or "",
                invoice_number=ev.invoice_number or "",
                remarks=ev.remarks or "",
                actor_name=ev.actor_name or "",
                actor_email=ev.actor_email or "",
                acted_at=ev.acted_at,
            )
            for ev in row.events
        ]
        if include_events
        else []
    )

    return CostReconciliationOut(
        id=row.id,
        reconciliation_code=row.reconciliation_code,
        rig_id=row.rig_id,
        rig_code=row.rig_code_snapshot,
        rig_name=row.rig_name_snapshot,
        well_id=row.well_id,
        well_code=row.well_code_snapshot,
        well_name=row.well_name_snapshot,
        afe_id=row.afe_id,
        afe_code=row.afe_code_snapshot,
        afe_name=row.afe_name_snapshot,
        scope=row.scope,
        cost_group=row.cost_group,
        target_kind=row.target_kind,
        target_signature=row.target_signature,
        service_id=row.service_id,
        consumable_category=row.consumable_category or "",
        item_kind=row.item_kind or "",
        item_id=row.item_id,
        is_unplanned_section=bool(row.is_unplanned_section),
        unplanned_section_id=row.unplanned_section_id,
        hole_section_id=row.hole_section_id,
        charge_category=row.charge_category or "",
        target_budget_key=row.target_budget_key or "",
        is_afe_planned=bool(row.is_afe_planned),
        is_invoice_only=bool(row.is_invoice_only),
        item_code=row.item_code_snapshot,
        item_name=row.item_name_snapshot,
        service_group=row.service_group_snapshot or "",
        section_code=row.section_code_snapshot or "",
        section_name=row.section_name_snapshot or "",
        section_label=_label_pair(row.section_code_snapshot, row.section_name_snapshot),
        uom=row.uom_snapshot or "",
        vendor_id=row.vendor_id,
        vendor_code=row.vendor_code_snapshot or "",
        vendor_name=row.vendor_name_snapshot or "",
        reconciliation_mode=row.reconciliation_mode,
        allocation_method=row.allocation_method,
        effective_date=row.effective_date,
        status=row.status,
        standard_currency=std_cur,
        input_currency=row.input_currency,
        exchange_rate=money(row.exchange_rate),
        usd_exchange_rate=money(row.usd_exchange_rate),
        recorded_standard_snapshot=money(row.recorded_standard_snapshot),
        live_recorded_standard=live_recorded,
        recorded_changed=changed_flag,
        recorded_drift=drift_val,
        lump_sum_native_amount=money(row.lump_sum_native_amount) if row.lump_sum_native_amount is not None else None,
        lump_sum_standard_amount=money(row.lump_sum_standard_amount) if row.lump_sum_standard_amount is not None else None,
        reconciled_standard_total=rec_std_total,
        adjustment_standard=adj_std_total,
        reconciled_usd_total=rec_usd_total,
        adjustment_usd=adj_usd_total,
        date_line_count=len(row.date_lines),
        invoice_stage=row.invoice_stage,
        proforma_reference=row.proforma_reference or "",
        proforma_amount=money(row.proforma_amount) if row.proforma_amount is not None else None,
        invoice_number=row.invoice_number or "",
        invoice_date=row.invoice_date,
        linked_invoice_id=row.linked_invoice_id,
        linked_invoice_number=row.linked_invoice_number_snapshot or "",
        remarks=row.remarks,
        status_remarks=row.status_remarks or "",
        revision=row.revision,
        finalized_at=row.finalized_at,
        finalized_by=row.finalized_by or "",
        is_deleted=bool(row.is_deleted),
        deleted_at=row.deleted_at,
        created_by=row.created_by or "",
        updated_by=row.updated_by or "",
        created_at=row.created_at,
        updated_at=row.updated_at,
        date_lines=date_lines_out,
        events=events_out,
    )


# ── Master Data / Target lookup helpers ─────────────────────────────────────


def _load_consumable_item(
    db: Session,
    organization_id: str,
    category: str,
    item_kind: str,
    item_id: str,
) -> tuple[str, str, str, str]:
    """Return ``(item_kind, code, name, uom)`` for a non-mud consumable item."""
    if is_mud_chemical_target(category, item_kind):
        raise HTTPException(status_code=422, detail=MUD_EXCLUSION_MESSAGE)
    kind = item_kind or CATEGORY_TO_ITEM_KIND.get(category, "")
    if kind == "cement_additive":
        obj = db.scalar(
            select(CementAdditive).where(
                CementAdditive.organization_id == organization_id,
                CementAdditive.id == item_id,
            )
        )
        if not obj:
            raise HTTPException(status_code=404, detail="Cement additive not found.")
        return kind, obj.additive_code, obj.additive_name, obj.uom or ""
    if kind == "fuel":
        obj = db.scalar(
            select(FuelType).where(
                FuelType.organization_id == organization_id,
                FuelType.id == item_id,
            )
        )
        if not obj:
            raise HTTPException(status_code=404, detail="Fuel type not found.")
        return kind, obj.fuel_code, obj.fuel_name, obj.uom or "L"
    if kind == "drill_bit":
        obj = db.scalar(
            select(DrillBit).where(
                DrillBit.organization_id == organization_id,
                DrillBit.id == item_id,
            )
        )
        if not obj:
            raise HTTPException(status_code=404, detail="Drill bit not found.")
        return kind, obj.bit_code, obj.bit_name, "unit"
    raise HTTPException(status_code=422, detail=MUD_EXCLUSION_MESSAGE)


def _check_overlaps(
    db: Session,
    organization_id: str,
    afe_id: str,
    candidate: TargetSpec,
    *,
    exclude_id: str | None = None,
) -> str | None:
    stmt = select(CostReconciliation).where(
        CostReconciliation.organization_id == organization_id,
        CostReconciliation.afe_id == afe_id,
        CostReconciliation.is_deleted.is_(False),
    )
    if exclude_id:
        stmt = stmt.where(CostReconciliation.id != exclude_id)
    for row in db.scalars(stmt).all():
        reason = targets_overlap(candidate, _model_to_target(row))
        if reason:
            return reason
    return None


def _resolve_afe_and_well(
    db: Session,
    organization_id: str,
    well_id: str,
    afe_id: str,
) -> tuple[Well, Rig, Afe, str]:
    well = db.scalar(
        select(Well).where(
            Well.organization_id == organization_id,
            Well.id == well_id,
            Well.is_deleted.is_(False),
        )
    )
    if not well:
        raise HTTPException(status_code=404, detail="Well not found.")
    afe = db.scalar(
        select(Afe).where(
            Afe.organization_id == organization_id,
            Afe.id == afe_id,
            Afe.well_id == well.id,
            Afe.is_deleted.is_(False),
        )
    )
    if not afe:
        raise HTTPException(status_code=404, detail="AFE not found for the selected well.")
    rig_id = afe.rig_id or well.rig_id
    rig = db.scalar(
        select(Rig).where(Rig.organization_id == organization_id, Rig.id == rig_id)
    ) if rig_id else None
    if not rig:
        raise HTTPException(status_code=422, detail="Rig linked to this well/AFE could not be resolved.")
    scope = (afe.configuration_scope or "drilling").strip().lower()
    if scope not in ("drilling", "completion"):
        scope = "drilling"
    return well, rig, afe, scope


def _resolve_target_metadata(
    db: Session,
    organization_id: str,
    well: Well,
    afe: Afe,
    scope: str,
    *,
    cost_group: str,
    target_kind: str,
    service_id: str | None,
    consumable_category: str,
    item_kind: str,
    item_id: str | None,
    unplanned_section_id: str | None,
    hole_section_id: str | None,
    charge_category: str,
    target_budget_key: str,
    vendor_id: str | None,
    baseline: DailyCostBaseline | None,
    unplanned_mud_type: str | None = None,
) -> dict[str, Any]:
    if is_mud_chemical_target(consumable_category, item_kind) and item_kind != "mud_section":
        raise HTTPException(status_code=422, detail=MUD_EXCLUSION_MESSAGE)

    sec_code = ""
    sec_name = ""
    is_unplanned_sec = False
    if unplanned_section_id:
        usec = db.scalar(
            select(DailyCostUnplannedSection).where(
                DailyCostUnplannedSection.organization_id == organization_id,
                DailyCostUnplannedSection.id == unplanned_section_id,
                DailyCostUnplannedSection.well_id == well.id,
                DailyCostUnplannedSection.is_deleted.is_(False),
            )
        )
        if not usec:
            raise HTTPException(status_code=404, detail="Unplanned section not found on this well.")
        if usec.scope != scope:
            raise HTTPException(
                status_code=422,
                detail=f"Unplanned section belongs to '{usec.scope}', not '{scope}'.",
            )
        is_unplanned_sec = True
        sec_code = usec.section_code_snapshot or ""
        sec_name = usec.section_name_snapshot or ""
    elif hole_section_id:
        hsec = db.scalar(
            select(HoleSection).where(
                HoleSection.organization_id == organization_id,
                HoleSection.id == hole_section_id,
            )
        )
        if not hsec:
            raise HTTPException(status_code=404, detail="Hole section not found.")
        sec_code = hsec.section_code or ""
        sec_name = hsec.section_name or ""

    resolved_kind = ""
    item_code = ""
    item_name = ""
    service_group = ""
    uom = ""
    resolved_bkey = (target_budget_key or "").strip()
    is_afe_planned = False

    if cost_group == "Services":
        svc = db.scalar(
            select(Service).where(
                Service.organization_id == organization_id,
                Service.id == service_id,
            )
        )
        if not svc:
            raise HTTPException(status_code=404, detail="Service not found.")
        item_code = svc.service_code
        item_name = svc.service_name
        service_group = svc.service_group or ""
        consumable_category = ""
        resolved_kind = ""
        item_id = None
        if not is_unplanned_sec:
            # Check if service exists on locked AFE baseline (or AFE service lines)
            if baseline:
                rate_match = db.scalar(
                    select(DailyCostBaselineServiceRate)
                    .where(
                        DailyCostBaselineServiceRate.baseline_id == baseline.id,
                        DailyCostBaselineServiceRate.service_id == svc.id,
                    )
                    .limit(1)
                )
                if rate_match:
                    is_afe_planned = True
                    if not resolved_bkey:
                        resolved_bkey = f"service:{rate_match.source_afe_line_id}"
            if not is_afe_planned:
                afe_line_id = db.scalar(
                    select(AfeServiceLine.id)
                    .where(
                        AfeServiceLine.organization_id == organization_id,
                        AfeServiceLine.afe_id == afe.id,
                        AfeServiceLine.service_id == svc.id,
                    )
                    .limit(1)
                )
                if afe_line_id:
                    is_afe_planned = True
                    if not resolved_bkey:
                        resolved_bkey = f"service:{afe_line_id}"
    elif item_kind == "mud_section":
        source = next((ln for ln in _load_recorded_lines(db, organization_id, afe_ids=[afe.id], include_draft=False)
                       if ln.item_kind == item_kind and ln.item_id == item_id
                       and ln.unplanned_section_id == (unplanned_section_id or "")
                       and (unplanned_section_id or ln.hole_section_id == hole_section_id)), None)
        if unplanned_mud_type == "BRINE" and scope != "completion":
            raise HTTPException(status_code=422, detail="Brine requires Completion scope.")
        if not source or (source.item_code == "Unassigned" and not (unplanned_section_id and unplanned_mud_type)):
            raise HTTPException(status_code=422, detail="Configure the section mud type and refresh submitted lines.")
        resolved_kind, item_code, item_name = item_kind, source.item_code, source.item_name
        if source.item_code == "Unassigned" and unplanned_mud_type:
            item_code = unplanned_mud_type
            item_name = item_name.replace("Unassigned", item_code)
        resolved_bkey = source.budget_key
        is_afe_planned = not resolved_bkey.startswith("unplanned:")
    else:
        if consumable_category not in ALLOWED_CONSUMABLE_CATEGORIES:
            raise HTTPException(status_code=422, detail=MUD_EXCLUSION_MESSAGE)
        service_id = None
        if target_kind == "consumable_item":
            if not item_id:
                raise HTTPException(status_code=422, detail="Consumable item_id is required.")
            resolved_kind, item_code, item_name, uom = _load_consumable_item(
                db, organization_id, consumable_category, item_kind, item_id
            )
            if not is_unplanned_sec and baseline:
                bl_match = db.scalar(
                    select(DailyCostBaselineBudgetLine)
                    .where(
                        DailyCostBaselineBudgetLine.baseline_id == baseline.id,
                        DailyCostBaselineBudgetLine.cost_group == "Consumables",
                        DailyCostBaselineBudgetLine.item_key == item_id,
                    )
                    .limit(1)
                )
                if bl_match:
                    is_afe_planned = True
                    if not resolved_bkey:
                        resolved_bkey = f"{bl_match.budget_kind}:{bl_match.item_key}"
                else:
                    cat_match = db.scalar(
                        select(DailyCostBaselineBudgetLine)
                        .where(
                            DailyCostBaselineBudgetLine.baseline_id == baseline.id,
                            DailyCostBaselineBudgetLine.budget_kind == "consumable_category",
                            DailyCostBaselineBudgetLine.item_key == consumable_category,
                        )
                        .limit(1)
                    )
                    if cat_match:
                        is_afe_planned = True
                        if not resolved_bkey:
                            resolved_bkey = f"consumable_category:{consumable_category}"
        else:
            resolved_kind = CATEGORY_TO_ITEM_KIND.get(consumable_category, "")
            item_id = None
            item_code = consumable_category.upper().replace(" ", "_")
            item_name = f"All {consumable_category}"
            if not is_unplanned_sec and baseline:
                cat_match = db.scalar(
                    select(DailyCostBaselineBudgetLine)
                    .where(
                        DailyCostBaselineBudgetLine.baseline_id == baseline.id,
                        DailyCostBaselineBudgetLine.cost_group == "Consumables",
                        DailyCostBaselineBudgetLine.item_key == consumable_category,
                    )
                    .limit(1)
                )
                if cat_match:
                    is_afe_planned = True
                    if not resolved_bkey:
                        resolved_bkey = f"{cat_match.budget_kind}:{cat_match.item_key}"

    if not resolved_bkey:
        resolved_bkey = default_budget_key(
            cost_group=cost_group,
            target_kind=target_kind,
            service_id=service_id,
            consumable_category=consumable_category,
            item_kind=resolved_kind,
            item_id=item_id,
            unplanned_section_id=unplanned_section_id,
        )

    v_code = ""
    v_name = ""
    if vendor_id:
        vendor = db.scalar(
            select(Vendor).where(Vendor.organization_id == organization_id, Vendor.id == vendor_id)
        )
        if not vendor:
            raise HTTPException(status_code=404, detail="Vendor not found.")
        v_code = vendor.vendor_code
        v_name = vendor.vendor_name

    sig = build_target_signature(
        cost_group=cost_group,
        target_kind=target_kind,
        service_id=service_id,
        consumable_category=consumable_category,
        item_kind=resolved_kind,
        item_id=item_id,
        unplanned_section_id=unplanned_section_id,
        hole_section_id=hole_section_id,
        charge_category=charge_category,
    )
    target = TargetSpec(
        cost_group=cost_group,
        target_kind=target_kind,
        service_id=service_id or "",
        consumable_category=consumable_category,
        item_kind=resolved_kind,
        item_id=item_id or "",
        unplanned_section_id=unplanned_section_id or "",
        hole_section_id=hole_section_id or "",
        charge_category=charge_category or "",
        target_budget_key=resolved_bkey,
        label=_label_pair(item_code, item_name),
    )

    return {
        "target": target,
        "target_signature": sig,
        "service_id": service_id,
        "consumable_category": consumable_category,
        "item_kind": resolved_kind,
        "item_id": item_id,
        "is_unplanned_section": is_unplanned_sec,
        "unplanned_section_id": unplanned_section_id,
        "hole_section_id": hole_section_id,
        "charge_category": (charge_category or "").strip(),
        "target_budget_key": resolved_bkey,
        "is_afe_planned": is_afe_planned,
        "item_code": item_code,
        "item_name": item_name,
        "service_group": service_group,
        "section_code": sec_code,
        "section_name": sec_name,
        "uom": uom,
        "vendor_id": vendor_id,
        "vendor_code": v_code,
        "vendor_name": v_name,
    }


def _resolve_linked_invoice(
    db: Session,
    organization_id: str,
    well_id: str,
    linked_invoice_id: str | None,
    *,
    can_read_invoices: bool,
) -> tuple[str | None, str]:
    if not linked_invoice_id:
        return None, ""
    if not can_read_invoices:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Linking an IDVS invoice requires the invoice-processing:read permission.",
        )
    inv = db.scalar(
        select(Invoice).where(
            Invoice.organization_id == organization_id,
            Invoice.id == linked_invoice_id,
            Invoice.is_deleted.is_(False),
        )
    )
    if not inv:
        raise HTTPException(status_code=404, detail="Linked IDVS invoice not found.")
    if inv.well_id and inv.well_id != well_id:
        raise HTTPException(
            status_code=422,
            detail=f"IDVS invoice {inv.invoice_number} belongs to a different well ({inv.well_code_snapshot}).",
        )
    return inv.id, inv.invoice_number


def _build_date_line_models(
    organization_id: str,
    reconciliation_id: str,
    date_lines_in: list[CostReconciliationDateLineIn],
    matched_lines: list[RecordedLineFact],
    *,
    default_input_currency: str,
    default_fx: Decimal,
    default_usd_fx: Decimal,
    standard_currency: str,
    fx_map: dict[str, Decimal],
) -> tuple[list[CostReconciliationDateLine], list[DateLineSpec], Decimal, Decimal]:
    by_date: dict[date, list[RecordedLineFact]] = defaultdict(list)
    for ln in matched_lines:
        by_date[ln.cost_date].append(ln)

    specs: list[DateLineSpec] = []
    models: list[CostReconciliationDateLine] = []
    total_adj_std = ZERO
    total_adj_usd = ZERO

    for idx, dl in enumerate(date_lines_in):
        ic = (dl.input_currency or default_input_currency).strip().upper()
        if dl.input_currency and ic != default_input_currency:
            fx = _resolve_input_fx(ic, standard_currency, dl.exchange_rate, fx_map)
        elif dl.exchange_rate is not None:
            fx = Decimal("1.000") if ic == standard_currency else money(dl.exchange_rate)
        else:
            fx = Decimal("1.000") if ic == standard_currency else default_fx
        usd_fx = Decimal("1.000") if standard_currency == "USD" else money(dl.usd_exchange_rate or default_usd_fx)
        native_amt = money(dl.reconciled_native_amount)
        std_amt = native_amt if ic == standard_currency else convert_amount(native_amt, fx)
        usd_amt = std_amt if standard_currency == "USD" else convert_amount(std_amt, usd_fx)

        day_lines = by_date.get(dl.cost_date, [])
        if not day_lines and matched_lines and matched_lines[0].item_kind == "mud_section":
            raise HTTPException(status_code=422, detail="Select a submitted consumption date for this mud section.")
        if dl.source_line_id:
            t_lines = [
                ln for ln in day_lines
                if ln.line_id == dl.source_line_id
                and (not dl.source_rate_item_id or ln.rate_item_id == dl.source_rate_item_id)
            ]
            if not t_lines:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Referenced daily cost line on {dl.cost_date.isoformat()} does not match "
                        "this service/consumable scope or does not exist."
                    ),
                )
        else:
            t_lines = day_lines

        rec_std = money(sum((ln.standard_amount for ln in t_lines), ZERO))
        rec_usd = money(sum((ln.usd_amount for ln in t_lines), ZERO))
        adj_std = money(std_amt - rec_std)
        adj_usd = money(usd_amt - rec_usd)
        total_adj_std = money(total_adj_std + adj_std)
        total_adj_usd = money(total_adj_usd + adj_usd)

        rep = t_lines[0] if t_lines else None
        line_key = build_source_line_key(dl.source_line_id, dl.source_rate_item_id)
        label_parts: list[str] = []
        if rep and dl.source_line_id:
            if rep.activity_name or rep.activity_code:
                label_parts.append(_label_pair(rep.activity_code, rep.activity_name))
            if rep.charge_category:
                label_parts.append(rep.charge_category)
            if rep.classification:
                label_parts.append(rep.classification)
        line_label = " · ".join(label_parts)[:250]

        specs.append(
            DateLineSpec(
                cost_date=dl.cost_date,
                reconciled_standard_amount=std_amt,
                reconciled_usd_amount=usd_amt,
                recorded_standard_snapshot=rec_std,
                source_line_id=dl.source_line_id or "",
                source_rate_item_id=dl.source_rate_item_id or "",
                hole_section_id=rep.hole_section_id if (rep and dl.source_line_id) else "",
                phase_id=rep.phase_id if (rep and dl.source_line_id) else "",
                activity_id=rep.activity_id if (rep and dl.source_line_id) else "",
                classification_snapshot=rep.classification if (rep and dl.source_line_id) else "",
                charge_category_snapshot=rep.charge_category if (rep and dl.source_line_id) else "",
                invoice_number=dl.invoice_number,
                invoice_stage=dl.invoice_stage,
                remarks=dl.remarks,
            )
        )
        models.append(
            CostReconciliationDateLine(
                organization_id=organization_id,
                reconciliation_id=reconciliation_id,
                entry_id=rep.entry_id if rep else None,
                cost_date=dl.cost_date,
                source_line_id=dl.source_line_id,
                source_line_key=line_key,
                source_rate_item_id=dl.source_rate_item_id,
                source_line_label_snapshot=line_label,
                hole_section_id=(rep.hole_section_id or None) if (rep and dl.source_line_id) else None,
                phase_id=(rep.phase_id or None) if (rep and dl.source_line_id) else None,
                activity_id=(rep.activity_id or None) if (rep and dl.source_line_id) else None,
                classification_snapshot=rep.classification if (rep and dl.source_line_id) else "",
                charge_category_snapshot=rep.charge_category if (rep and dl.source_line_id) else "",
                recorded_standard_snapshot=rec_std,
                input_currency=ic,
                exchange_rate=fx,
                reconciled_native_amount=native_amt,
                reconciled_standard_amount=std_amt,
                usd_exchange_rate=usd_fx,
                reconciled_usd_amount=usd_amt,
                adjustment_standard_snapshot=adj_std,
                invoice_stage=dl.invoice_stage,
                invoice_number=dl.invoice_number,
                invoice_date=dl.invoice_date,
                remarks=dl.remarks,
                sort_order=idx,
            )
        )

    mix_error = validate_date_lines_no_mix(specs)
    if mix_error:
        raise HTTPException(status_code=422, detail=mix_error)

    return models, specs, total_adj_std, total_adj_usd


def _add_event(
    db: Session,
    *,
    rec: CostReconciliation,
    action: str,
    previous_total: Decimal | None,
    new_total: Decimal,
    remarks: str,
    user: User,
) -> None:
    prev = money(previous_total) if previous_total is not None else None
    new_val = money(new_total)
    delta = money(new_val - (prev if prev is not None else money(rec.recorded_standard_snapshot)))
    db.add(
        CostReconciliationEvent(
            organization_id=rec.organization_id,
            reconciliation_id=rec.id,
            revision=rec.revision,
            action=action,
            reconciliation_mode=rec.reconciliation_mode,
            previous_standard_total=prev,
            new_standard_total=new_val,
            delta_standard=delta,
            standard_currency=rec.standard_currency,
            invoice_stage=rec.invoice_stage or "",
            invoice_number=rec.invoice_number or "",
            remarks=(remarks or "")[:1000],
            actor_name=_actor_name(user),
            actor_email=(user.email or "")[:255],
            acted_at=_now(),
        )
    )


def _default_effective_date(
    mode: str,
    supplied: date | None,
    matched_lines: list[RecordedLineFact],
    date_lines_in: list[CostReconciliationDateLineIn],
    latest_afe_date: date | None,
    well: Well,
    scope: str,
) -> date:
    if supplied is not None:
        return supplied
    if mode == "date_wise" and date_lines_in:
        return max(dl.cost_date for dl in date_lines_in)
    if matched_lines:
        return max(ln.cost_date for ln in matched_lines)
    if latest_afe_date is not None:
        return latest_afe_date
    comp_at = getattr(well, f"{scope}_progress_completed_at", None)
    if comp_at is not None:
        return comp_at.date()
    return _now().date()


# ── Read Endpoints ──────────────────────────────────────────────────────────


def reference(db: Session, user: User, *, can_link_invoices: bool = False) -> CostReconciliationReference:
    org_id = user.organization_id
    default_cur = _default_currency(db, org_id)

    rigs = [
        ReconReferenceRig(id=r.id, rig_code=r.rig_code, rig_name=r.rig_name)
        for r in db.scalars(
            select(Rig)
            .where(Rig.organization_id == org_id, Rig.is_deleted.is_(False))
            .order_by(Rig.rig_code.asc())
        ).all()
    ]

    entry_counts_by_well = dict(
        db.execute(
            select(DailyCostEntry.well_id, func.count(DailyCostEntry.id))
            .where(DailyCostEntry.organization_id == org_id, DailyCostEntry.is_deleted.is_(False))
            .group_by(DailyCostEntry.well_id)
        ).all()
    )
    recon_counts_by_well = dict(
        db.execute(
            select(CostReconciliation.well_id, func.count(CostReconciliation.id))
            .where(CostReconciliation.organization_id == org_id, CostReconciliation.is_deleted.is_(False))
            .group_by(CostReconciliation.well_id)
        ).all()
    )

    wells = [
        ReconReferenceWell(
            id=w.id,
            rig_id=w.rig_id,
            well_code=w.well_code,
            well_name=w.well_name,
            drilling_status=w.scope_value("drilling", "status"),
            completion_status=w.scope_value("completion", "status"),
            drilling_progress_completed_at=w.drilling_progress_completed_at,
            completion_progress_completed_at=w.completion_progress_completed_at,
            default_currency=default_cur,
            has_daily_entries=bool(entry_counts_by_well.get(w.id, 0)),
            reconciliation_count=int(recon_counts_by_well.get(w.id, 0)),
        )
        for w in db.scalars(
            select(Well)
            .where(Well.organization_id == org_id, Well.is_deleted.is_(False))
            .order_by(Well.well_code.asc())
        ).all()
    ]

    entry_stats_by_afe = {
        afe_id: (int(cnt), max_dt)
        for afe_id, cnt, max_dt in db.execute(
            select(
                DailyCostEntry.afe_id,
                func.count(DailyCostEntry.id),
                func.max(DailyCostEntry.cost_date),
            )
            .where(DailyCostEntry.organization_id == org_id, DailyCostEntry.is_deleted.is_(False))
            .group_by(DailyCostEntry.afe_id)
        ).all()
    }
    afe_rows = list(
        db.scalars(
            select(Afe)
            .where(Afe.organization_id == org_id, Afe.is_deleted.is_(False))
            .order_by(Afe.afe_code.asc())
        ).all()
    )
    afes: list[ReconReferenceAfe] = []
    for afe in afe_rows:
        std_cur, usd_fx, fx_map, latest_dt = _afe_currency_and_usd_fx(db, org_id, afe)
        cnt, max_dt = entry_stats_by_afe.get(afe.id, (0, latest_dt))
        afes.append(
            ReconReferenceAfe(
                id=afe.id,
                well_id=afe.well_id,
                rig_id=afe.rig_id,
                afe_code=afe.afe_code,
                afe_name=afe.afe_name,
                configuration_scope=afe.configuration_scope or "drilling",
                status=afe.status or "",
                standard_currency=std_cur,
                latest_usd_exchange_rate=usd_fx,
                baseline_exchange_rates=fx_map,
                entry_count=cnt,
                latest_cost_date=max_dt or latest_dt,
            )
        )

    currencies = [
        ReconReferenceCurrency(
            code=c.currency_code.upper(),
            name=c.currency_name,
            symbol=getattr(c, "currency_symbol", "") or "",
            is_default=bool(c.is_default),
        )
        for c in db.scalars(
            select(Currency)
            .where(Currency.organization_id == org_id, Currency.is_deleted.is_(False))
            .order_by(Currency.is_default.desc(), Currency.currency_code.asc())
        ).all()
    ]

    services = [
        ReconReferenceService(
            id=s.id,
            service_code=s.service_code,
            service_name=s.service_name,
            service_group=s.service_group or "",
        )
        for s in db.scalars(
            select(Service)
            .where(Service.organization_id == org_id, Service.is_deleted.is_(False))
            .order_by(Service.service_code.asc())
        ).all()
    ]

    consumables: list[ReconReferenceConsumable] = []
    for ca in db.scalars(
        select(CementAdditive)
        .where(CementAdditive.organization_id == org_id, CementAdditive.is_deleted.is_(False))
        .order_by(CementAdditive.additive_code.asc())
    ).all():
        consumables.append(
            ReconReferenceConsumable(
                id=ca.id,
                item_kind="cement_additive",
                category="Cement Additives",
                item_code=ca.additive_code,
                item_name=ca.additive_name,
                uom=ca.uom or "",
            )
        )
    for ft in db.scalars(
        select(FuelType)
        .where(FuelType.organization_id == org_id, FuelType.is_deleted.is_(False))
        .order_by(FuelType.fuel_code.asc())
    ).all():
        consumables.append(
            ReconReferenceConsumable(
                id=ft.id,
                item_kind="fuel",
                category="Fuel",
                item_code=ft.fuel_code,
                item_name=ft.fuel_name,
                uom=ft.uom or "L",
            )
        )
    for bit in db.scalars(
        select(DrillBit)
        .where(DrillBit.organization_id == org_id, DrillBit.is_deleted.is_(False))
        .order_by(DrillBit.bit_code.asc())
    ).all():
        consumables.append(
            ReconReferenceConsumable(
                id=bit.id,
                item_kind="drill_bit",
                category="Drill Bits",
                item_code=bit.bit_code,
                item_name=bit.bit_name,
                uom="unit",
            )
        )

    vendors = [
        ReconReferenceVendor(id=v.id, vendor_code=v.vendor_code, vendor_name=v.vendor_name)
        for v in db.scalars(
            select(Vendor)
            .where(Vendor.organization_id == org_id, Vendor.is_deleted.is_(False))
            .order_by(Vendor.vendor_code.asc())
        ).all()
    ]

    deleted_count = int(
        db.scalar(
            select(func.count(CostReconciliation.id)).where(
                CostReconciliation.organization_id == org_id,
                CostReconciliation.is_deleted.is_(True),
            )
        )
        or 0
    )

    return CostReconciliationReference(
        default_currency=default_cur,
        rigs=rigs,
        wells=wells,
        afes=afes,
        currencies=currencies,
        services=services,
        consumables=consumables,
        vendors=vendors,
        invoice_stages=[
            ReconReferenceOption(value=v, label=lbl, description=desc)
            for v, lbl, desc in INVOICE_STAGE_OPTIONS
        ],
        allocation_methods=[
            ReconReferenceOption(value=v, label=lbl, description=desc)
            for v, lbl, desc in ALLOCATION_METHOD_OPTIONS
        ],
        consumable_categories=sorted(ALLOWED_CONSUMABLE_CATEGORIES),
        can_link_invoices=can_link_invoices,
        deleted_count=deleted_count,
    )


def list_well_invoices(
    db: Session,
    user: User,
    well_id: str,
    *,
    vendor_id: str | None = None,
) -> list[ReconInvoiceOption]:
    stmt = select(Invoice).where(
        Invoice.organization_id == user.organization_id,
        Invoice.is_deleted.is_(False),
        Invoice.well_id == well_id,
    )
    if vendor_id:
        stmt = stmt.where(Invoice.vendor_id == vendor_id)
    rows = list(db.scalars(stmt.order_by(Invoice.invoice_date.desc(), Invoice.invoice_number.asc()).limit(200)).all())
    return [
        ReconInvoiceOption(
            id=inv.id,
            invoice_number=inv.invoice_number,
            invoice_date=inv.invoice_date,
            vendor_id=inv.vendor_id,
            vendor_code=inv.vendor_code_snapshot,
            vendor_name=inv.vendor_name_snapshot,
            currency_code=(inv.currency_code or "USD").upper(),
            service_description=inv.service_description or "",
            invoice_subtotal=money(inv.invoice_subtotal),
            verified_subtotal=money(inv.verified_subtotal),
            workflow_status=inv.status or "",
        )
        for inv in rows
    ]


def workspace(
    db: Session,
    user: User,
    *,
    well_id: str,
    afe_id: str | None = None,
    scope: str | None = None,
    include_draft: bool = True,
    include_mud_notice: bool = True,
) -> CostReconciliationWorkspaceOut:
    """Single-page reconciliation workbench for one well (+ optional AFE/scope)."""
    org_id = user.organization_id
    well = db.scalar(
        select(Well).where(Well.organization_id == org_id, Well.id == well_id, Well.is_deleted.is_(False))
    )
    if not well:
        raise HTTPException(status_code=404, detail="Well not found.")
    rig = db.scalar(select(Rig).where(Rig.organization_id == org_id, Rig.id == well.rig_id)) if well.rig_id else None

    afe_stmt = select(Afe).where(
        Afe.organization_id == org_id, Afe.well_id == well.id, Afe.is_deleted.is_(False)
    )
    if scope in ("drilling", "completion"):
        afe_stmt = afe_stmt.where(Afe.configuration_scope == scope)
    well_afes = list(db.scalars(afe_stmt.order_by(Afe.afe_code.asc())).all())

    selected_afes: list[Afe] = []
    if afe_id:
        match = next((a for a in well_afes if a.id == afe_id), None)
        if not match:
            raise HTTPException(status_code=404, detail="AFE not found on this well.")
        selected_afes = [match]
    else:
        selected_afes = well_afes

    afe_refs: list[ReconReferenceAfe] = []
    afe_currency_map: dict[str, tuple[str, Decimal, dict[str, Decimal], date | None]] = {}
    baselines: dict[str, DailyCostBaseline | None] = {}
    for a in well_afes:
        bl = _latest_baseline_for_afe(db, org_id, a.id)
        baselines[a.id] = bl
        info = _afe_currency_and_usd_fx(db, org_id, a, bl)
        afe_currency_map[a.id] = info
        cnt = int(
            db.scalar(
                select(func.count(DailyCostEntry.id)).where(
                    DailyCostEntry.organization_id == org_id,
                    DailyCostEntry.afe_id == a.id,
                    DailyCostEntry.is_deleted.is_(False),
                )
            )
            or 0
        )
        afe_refs.append(
            ReconReferenceAfe(
                id=a.id,
                well_id=a.well_id,
                rig_id=a.rig_id,
                afe_code=a.afe_code,
                afe_name=a.afe_name,
                configuration_scope=a.configuration_scope or "drilling",
                status=a.status or "",
                standard_currency=info[0],
                latest_usd_exchange_rate=info[1],
                baseline_exchange_rates=info[2],
                entry_count=cnt,
                latest_cost_date=info[3],
            )
        )

    primary_afe = selected_afes[0] if selected_afes else None
    active_scope = (
        primary_afe.configuration_scope
        if (primary_afe and len(selected_afes) == 1)
        else (scope if scope in ("drilling", "completion") else "drilling")
    )
    scope_status = well.scope_value(active_scope, "status")
    blocker = well_lifecycle.reconciliation_blocker(well, active_scope, "editing cost reconciliations")
    is_frozen = bool(blocker)
    progress_completed_at = getattr(well, f"{active_scope}_progress_completed_at", None)

    selected_ids = [a.id for a in selected_afes]
    currencies_seen = {afe_currency_map[a.id][0] for a in selected_afes}
    mixed_currencies = len(currencies_seen) > 1
    std_cur = (
        afe_currency_map[primary_afe.id][0]
        if primary_afe
        else _default_currency(db, org_id)
    )
    latest_usd_fx = afe_currency_map[primary_afe.id][1] if primary_afe else Decimal("1.000")
    bl_fx_map = afe_currency_map[primary_afe.id][2] if primary_afe else {std_cur: Decimal("1.000")}

    # Sections list (planned hole sections + unplanned sections) for target narrowing
    sections_out: list[WorkspaceSectionOption] = []
    seen_hs: set[str] = set()
    for sec in well.sections_for_scope(active_scope):
        hs_id = getattr(sec, "hole_section_id", None)
        if hs_id and hs_id not in seen_hs:
            seen_hs.add(hs_id)
            hsec = db.scalar(select(HoleSection).where(HoleSection.id == hs_id))
            if hsec:
                sections_out.append(
                    WorkspaceSectionOption(id=hsec.id, code=hsec.section_code, name=hsec.section_name, is_unplanned=False)
                )
    for usec in db.scalars(
        select(DailyCostUnplannedSection)
        .where(
            DailyCostUnplannedSection.organization_id == org_id,
            DailyCostUnplannedSection.well_id == well.id,
            DailyCostUnplannedSection.is_deleted.is_(False),
        )
        .order_by(DailyCostUnplannedSection.section_code_snapshot.asc())
    ).all():
        if not scope or usec.scope == scope:
            sections_out.append(
                WorkspaceSectionOption(
                    id=usec.id,
                    code=usec.section_code_snapshot,
                    name=f"{usec.section_name_snapshot} (Unplanned)",
                    is_unplanned=True,
                )
            )

    # Recorded totals from daily_cost_entries (including tangibles/other/mud for exact reconciliation KPI bridge)
    status_filter = () if include_draft else (DailyCostEntry.status == "submitted",)
    recorded_services = ZERO
    recorded_consumables_all = ZERO
    recorded_tangibles = ZERO
    recorded_other = ZERO
    recorded_mud_total = ZERO
    effective_afe_total = ZERO

    if selected_ids:
        totals_row = db.execute(
            select(
                func.coalesce(func.sum(DailyCostEntry.services_total), 0),
                func.coalesce(func.sum(DailyCostEntry.consumables_total), 0),
                func.coalesce(func.sum(DailyCostEntry.tangibles_total), 0),
                func.coalesce(func.sum(DailyCostEntry.other_expenses_total), 0),
            ).where(
                DailyCostEntry.organization_id == org_id,
                DailyCostEntry.afe_id.in_(selected_ids),
                DailyCostEntry.is_deleted.is_(False),
                *status_filter,
            )
        ).first()
        if totals_row:
            recorded_services = money(totals_row[0])
            recorded_consumables_all = money(totals_row[1])
            recorded_tangibles = money(totals_row[2])
            recorded_other = money(totals_row[3])

        mud_rows = db.execute(
            select(
                DailyCostEntry.afe_id,
                DailyCostConsumableLine.unplanned_section_id,
                DailyCostConsumableLine.section_code_snapshot,
                DailyCostConsumableLine.section_name_snapshot,
                func.coalesce(func.sum(DailyCostConsumableLine.standard_amount), 0),
                func.coalesce(func.sum(DailyCostConsumableLine.usd_amount), 0),
                func.count(func.distinct(DailyCostEntry.cost_date)),
                func.min(DailyCostEntry.cost_date),
                func.max(DailyCostEntry.cost_date),
            )
            .select_from(DailyCostConsumableLine)
            .join(DailyCostEntry, DailyCostConsumableLine.entry_id == DailyCostEntry.id)
            .where(
                DailyCostConsumableLine.organization_id == org_id,
                DailyCostEntry.organization_id == org_id,
                DailyCostEntry.afe_id.in_(selected_ids),
                DailyCostEntry.is_deleted.is_(False),
                DailyCostConsumableLine.category == "Mud Chemicals",
                *status_filter,
            )
            .group_by(
                DailyCostEntry.afe_id,
                DailyCostConsumableLine.unplanned_section_id,
                DailyCostConsumableLine.section_code_snapshot,
                DailyCostConsumableLine.section_name_snapshot,
            )
        ).all()
        recorded_mud_total = money(sum((money(r[4]) for r in mud_rows), ZERO))

        for a in selected_afes:
            bl = baselines.get(a.id)
            if bl is not None:
                effective_afe_total = money(effective_afe_total + money(bl.total_amount))
            else:
                effective_afe_total = money(effective_afe_total + money(getattr(a, "total_amount", ZERO)))
    else:
        mud_rows = []

    recorded_consumables_non_mud = money(max(ZERO, recorded_consumables_all - recorded_mud_total))
    recorded_total = money(recorded_services + recorded_consumables_all + recorded_tangibles + recorded_other)

    # Technical adjustments follow the selected AFEs, never the whole well twice.
    recorded_lines = _load_recorded_lines(db, org_id, afe_ids=selected_ids, include_draft=include_draft)
    mud_lines = [ln for ln in recorded_lines if ln.raw_mud_amount is not None]
    mud_adj = money(sum((ln.standard_amount - ln.raw_mud_amount for ln in mud_lines), ZERO))
    has_mud_recon = any(ln.item_code != "Unassigned" for ln in mud_lines)
    recon_rows = (
        list(
            db.scalars(
                select(CostReconciliation)
                .where(
                    CostReconciliation.organization_id == org_id,
                    CostReconciliation.afe_id.in_(selected_ids),
                    CostReconciliation.is_deleted.is_(False),
                )
                .order_by(CostReconciliation.reconciliation_code.asc())
            ).all()
        )
        if selected_ids
        else []
    )
    recon_by_sig: dict[tuple[str, str], CostReconciliation] = {
        (r.afe_id, r.target_signature): r for r in recon_rows
    }
    recon_out_by_id: dict[str, CostReconciliationOut] = {
        r.id: _serialize_reconciliation(r, recorded_lines, include_events=False) for r in recon_rows
    }
    recon_targets_by_afe: dict[str, list[tuple[CostReconciliation, TargetSpec]]] = defaultdict(list)
    for r in recon_rows:
        recon_targets_by_afe[r.afe_id].append((r, _model_to_target(r)))

    # Build unified catalog of workspace items keyed by (afe_id, target_signature)
    afe_by_id = {a.id: a for a in selected_afes}
    item_map: dict[tuple[str, str], dict[str, Any]] = {}

    def _ensure_item(key: tuple[str, str], data: dict[str, Any]) -> dict[str, Any]:
        cur = item_map.get(key)
        if cur is None:
            item_map[key] = data
            return data
        if data.get("is_afe_planned"):
            cur["is_afe_planned"] = True
        if data.get("planned_amount"):
            cur["planned_amount"] = money(cur["planned_amount"] + money(data["planned_amount"]))
        if not cur.get("target_budget_key") and data.get("target_budget_key"):
            cur["target_budget_key"] = data["target_budget_key"]
        if not cur.get("service_group") and data.get("service_group"):
            cur["service_group"] = data["service_group"]
        if not cur.get("vendor_name") and data.get("vendor_name"):
            cur["vendor_id"] = data.get("vendor_id")
            cur["vendor_code"] = data.get("vendor_code", "")
            cur["vendor_name"] = data.get("vendor_name", "")
        return cur

    # Lookup unplanned section snapshots once
    unplanned_sec_map = {
        u.id: (u.section_code_snapshot, u.section_name_snapshot)
        for u in db.scalars(
            select(DailyCostUnplannedSection).where(
                DailyCostUnplannedSection.organization_id == org_id,
                DailyCostUnplannedSection.well_id == well.id,
            )
        ).all()
    }

    # (A) Seed from locked AFE baselines (so AFE-planned services & non-mud consumables with 0 daily lines appear!)
    service_by_code = {
        s.service_code.upper(): s
        for s in db.scalars(select(Service).where(Service.organization_id == org_id)).all()
    }
    service_by_id = {s.id: s for s in service_by_code.values()}

    for a in selected_afes:
        a_cur = afe_currency_map[a.id][0]
        bl = baselines.get(a.id)
        if not bl:
            continue
        rate_svc_by_source = {
            sr.source_afe_line_id: sr.service_id
            for sr in db.scalars(
                select(DailyCostBaselineServiceRate).where(DailyCostBaselineServiceRate.baseline_id == bl.id)
            ).all()
        }
        afe_svc_by_line = {
            lid: sid
            for lid, sid in db.execute(
                select(AfeServiceLine.id, AfeServiceLine.service_id).where(
                    AfeServiceLine.organization_id == org_id,
                    AfeServiceLine.afe_id == a.id,
                )
            ).all()
        }
        for bl_line in db.scalars(
            select(DailyCostBaselineBudgetLine)
            .where(DailyCostBaselineBudgetLine.baseline_id == bl.id)
            .order_by(DailyCostBaselineBudgetLine.sort_order.asc())
        ).all():
            if bl_line.cost_group == "Services":
                sid = (
                    rate_svc_by_source.get(bl_line.source_afe_line_id)
                    or afe_svc_by_line.get(bl_line.source_afe_line_id)
                    or (service_by_code.get((bl_line.item_code_snapshot or "").upper()).id
                        if service_by_code.get((bl_line.item_code_snapshot or "").upper())
                        else None)
                )
                if not sid:
                    continue
                svc_obj = service_by_id.get(sid)
                sig = build_target_signature(cost_group="Services", target_kind="service", service_id=sid)
                _ensure_item(
                    (a.id, sig),
                    {
                        "target_signature": sig,
                        "afe_id": a.id,
                        "afe_code": a.afe_code,
                        "scope": a.configuration_scope or "drilling",
                        "cost_group": "Services",
                        "target_kind": "service",
                        "service_id": sid,
                        "consumable_category": "",
                        "item_kind": "",
                        "item_id": None,
                        "is_unplanned_section": False,
                        "unplanned_section_id": None,
                        "hole_section_id": None,
                        "charge_category": "",
                        "target_budget_key": f"{bl_line.budget_kind}:{bl_line.item_key}",
                        "is_afe_planned": True,
                        "item_code": svc_obj.service_code if svc_obj else bl_line.item_code_snapshot,
                        "item_name": svc_obj.service_name if svc_obj else bl_line.item_name_snapshot,
                        "service_group": (svc_obj.service_group if svc_obj and svc_obj.service_group else bl_line.service_group) or "",
                        "section_code": "",
                        "section_name": "",
                        "uom": bl_line.uom or "",
                        "vendor_id": None,
                        "vendor_code": "",
                        "vendor_name": "",
                        "standard_currency": a_cur,
                        "planned_amount": money(bl_line.planned_amount),
                    },
                )
            elif bl_line.cost_group == "Consumables":
                if bl_line.budget_kind == "consumable_category":
                    cat = (bl_line.item_key or "").strip()
                    if cat not in ALLOWED_CONSUMABLE_CATEGORIES:
                        continue  # Excludes Mud Chemicals
                    sig = build_target_signature(
                        cost_group="Consumables",
                        target_kind="consumable_category",
                        consumable_category=cat,
                    )
                    _ensure_item(
                        (a.id, sig),
                        {
                            "target_signature": sig,
                            "afe_id": a.id,
                            "afe_code": a.afe_code,
                            "scope": a.configuration_scope or "drilling",
                            "cost_group": "Consumables",
                            "target_kind": "consumable_category",
                            "service_id": None,
                            "consumable_category": cat,
                            "item_kind": CATEGORY_TO_ITEM_KIND.get(cat, ""),
                            "item_id": None,
                            "is_unplanned_section": False,
                            "unplanned_section_id": None,
                            "hole_section_id": None,
                            "charge_category": "",
                            "target_budget_key": f"consumable_category:{cat}",
                            "is_afe_planned": True,
                            "item_code": cat.upper().replace(" ", "_"),
                            "item_name": f"All {cat}",
                            "service_group": "",
                            "section_code": "",
                            "section_name": "",
                            "uom": bl_line.uom or "",
                            "vendor_id": None,
                            "vendor_code": "",
                            "vendor_name": "",
                            "standard_currency": a_cur,
                            "planned_amount": money(bl_line.planned_amount),
                        },
                    )
                elif bl_line.budget_kind in ("cement_additive", "fuel", "drill_bit"):
                    cat_lookup = {v: k for k, v in CATEGORY_TO_ITEM_KIND.items()}
                    cat = cat_lookup[bl_line.budget_kind]
                    sig = build_target_signature(
                        cost_group="Consumables",
                        target_kind="consumable_item",
                        consumable_category=cat,
                        item_kind=bl_line.budget_kind,
                        item_id=bl_line.item_key,
                    )
                    _ensure_item(
                        (a.id, sig),
                        {
                            "target_signature": sig,
                            "afe_id": a.id,
                            "afe_code": a.afe_code,
                            "scope": a.configuration_scope or "drilling",
                            "cost_group": "Consumables",
                            "target_kind": "consumable_item",
                            "service_id": None,
                            "consumable_category": cat,
                            "item_kind": bl_line.budget_kind,
                            "item_id": bl_line.item_key,
                            "is_unplanned_section": False,
                            "unplanned_section_id": None,
                            "hole_section_id": None,
                            "charge_category": "",
                            "target_budget_key": f"{bl_line.budget_kind}:{bl_line.item_key}",
                            "is_afe_planned": True,
                            "item_code": bl_line.item_code_snapshot,
                            "item_name": bl_line.item_name_snapshot,
                            "service_group": "",
                            "section_code": "",
                            "section_name": "",
                            "uom": bl_line.uom or "",
                            "vendor_id": None,
                            "vendor_code": "",
                            "vendor_name": "",
                            "standard_currency": a_cur,
                            "planned_amount": money(bl_line.planned_amount),
                        },
                    )

    # (B) Seed from recorded daily lines (catches unbudgeted & unplanned-section services + non-mud consumables)
    for ln in recorded_lines:
        a = afe_by_id.get(ln.afe_id)
        if not a:
            continue
        is_us = bool(ln.unplanned_section_id)
        us_code, us_name = unplanned_sec_map.get(ln.unplanned_section_id, (ln.section_code, ln.section_name)) if is_us else ("", "")
        if ln.cost_group == "Services":
            sig = build_target_signature(
                cost_group="Services",
                target_kind="service",
                service_id=ln.service_id,
                unplanned_section_id=ln.unplanned_section_id or None,
            )
            _ensure_item(
                (a.id, sig),
                {
                    "target_signature": sig,
                    "afe_id": a.id,
                    "afe_code": a.afe_code,
                    "scope": a.configuration_scope or "drilling",
                    "cost_group": "Services",
                    "target_kind": "service",
                    "service_id": ln.service_id,
                    "consumable_category": "",
                    "item_kind": "",
                    "item_id": None,
                    "is_unplanned_section": is_us,
                    "unplanned_section_id": ln.unplanned_section_id or None,
                    "hole_section_id": None,
                    "charge_category": "",
                    "target_budget_key": ln.budget_key,
                    "is_afe_planned": (not is_us) and (not ln.budget_key.startswith("unplanned:")),
                    "item_code": ln.item_code,
                    "item_name": ln.item_name,
                    "service_group": ln.service_group,
                    "section_code": us_code,
                    "section_name": us_name,
                    "uom": ln.uom,
                    "vendor_id": ln.vendor_id or None,
                    "vendor_code": ln.vendor_code,
                    "vendor_name": ln.vendor_name,
                    "standard_currency": ln.standard_currency,
                    "planned_amount": ZERO,
                },
            )
        else:
            sig = build_target_signature(
                cost_group="Consumables",
                target_kind="consumable_item",
                consumable_category=ln.consumable_category,
                item_kind=ln.item_kind,
                item_id=ln.item_id,
                hole_section_id=ln.hole_section_id if ln.item_kind == "mud_section" and not is_us else None,
                unplanned_section_id=ln.unplanned_section_id or None,
            )
            _ensure_item(
                (a.id, sig),
                {
                    "target_signature": sig,
                    "afe_id": a.id,
                    "afe_code": a.afe_code,
                    "scope": a.configuration_scope or "drilling",
                    "cost_group": "Consumables",
                    "target_kind": "consumable_item",
                    "service_id": None,
                    "consumable_category": ln.consumable_category,
                    "item_kind": ln.item_kind,
                    "item_id": ln.item_id,
                    "is_unplanned_section": is_us,
                    "unplanned_section_id": ln.unplanned_section_id or None,
                    "hole_section_id": ln.hole_section_id if ln.item_kind == "mud_section" and not is_us else None,
                    "charge_category": "",
                    "target_budget_key": ln.budget_key,
                    "is_afe_planned": (not is_us) and (not ln.budget_key.startswith("unplanned:")),
                    "item_code": ln.item_code,
                    "item_name": ln.item_name,
                    "service_group": "",
                    "section_code": ln.section_code if ln.item_kind == "mud_section" else us_code,
                    "section_name": ln.section_name if ln.item_kind == "mud_section" else us_name,
                    "uom": ln.uom,
                    "vendor_id": ln.vendor_id or None,
                    "vendor_code": ln.vendor_code,
                    "vendor_name": ln.vendor_name,
                    "standard_currency": ln.standard_currency,
                    "planned_amount": ZERO,
                },
            )

    # (C) Ensure every active reconciliation appears (including narrowed section/charge-category & invoice-only)
    for r in recon_rows:
        key = (r.afe_id, r.target_signature)
        if key not in item_map:
            item_map[key] = {
                "target_signature": r.target_signature,
                "afe_id": r.afe_id,
                "afe_code": r.afe_code_snapshot,
                "scope": r.scope,
                "cost_group": r.cost_group,
                "target_kind": r.target_kind,
                "service_id": r.service_id,
                "consumable_category": r.consumable_category or "",
                "item_kind": r.item_kind or "",
                "item_id": r.item_id,
                "is_unplanned_section": bool(r.is_unplanned_section),
                "unplanned_section_id": r.unplanned_section_id,
                "hole_section_id": r.hole_section_id,
                "charge_category": r.charge_category or "",
                "target_budget_key": r.target_budget_key or "",
                "is_afe_planned": bool(r.is_afe_planned),
                "item_code": r.item_code_snapshot,
                "item_name": r.item_name_snapshot,
                "service_group": r.service_group_snapshot or "",
                "section_code": r.section_code_snapshot or "",
                "section_name": r.section_name_snapshot or "",
                "uom": r.uom_snapshot or "",
                "vendor_id": r.vendor_id,
                "vendor_code": r.vendor_code_snapshot or "",
                "vendor_name": r.vendor_name_snapshot or "",
                "standard_currency": r.standard_currency,
                "planned_amount": ZERO,
            }

    # Resolve recorded amounts, overlap blocks & live deltas per item
    lines_by_afe: dict[str, list[RecordedLineFact]] = defaultdict(list)
    for ln in recorded_lines:
        lines_by_afe[ln.afe_id].append(ln)

    items_out: list[WorkspaceItemOut] = []
    svc_adj_total = ZERO
    cons_adj_total = ZERO
    reconciled_count = 0
    draft_count = 0
    finalized_count = 0
    proforma_count = 0
    drift_count = 0

    for (item_afe_id, sig), info in item_map.items():
        spec = TargetSpec(
            cost_group=info["cost_group"],
            target_kind=info["target_kind"],
            service_id=info["service_id"] or "",
            consumable_category=info["consumable_category"] or "",
            item_kind=info["item_kind"] or "",
            item_id=info["item_id"] or "",
            unplanned_section_id=info["unplanned_section_id"] or "",
            hole_section_id=info["hole_section_id"] or "",
            charge_category=info["charge_category"] or "",
            target_budget_key=info["target_budget_key"] or "",
        )
        matched = [ln for ln in lines_by_afe.get(item_afe_id, ()) if line_matches_target(ln, spec)]
        rec_amt = money(sum((ln.standard_amount for ln in matched), ZERO))
        rec_usd = money(sum((ln.usd_amount for ln in matched), ZERO))
        rec_dates = sorted({ln.cost_date for ln in matched})
        first_dt = rec_dates[0] if rec_dates else None
        last_dt = rec_dates[-1] if rec_dates else None

        recon_row = recon_by_sig.get((item_afe_id, sig))
        recon_out = recon_out_by_id.get(recon_row.id) if recon_row else None

        blocked_code = ""
        blocked_reason = ""
        if recon_row is None:
            for existing_row, existing_spec in recon_targets_by_afe.get(item_afe_id, ()):
                reason = targets_overlap(spec, existing_spec)
                if reason:
                    blocked_code = existing_row.reconciliation_code
                    blocked_reason = reason
                    break

        if recon_out is not None and (include_draft or recon_out.status == "finalized"):
            eff_amt = money(recon_out.reconciled_standard_total)
            adj_amt = money(recon_out.adjustment_standard)
            if info["cost_group"] == "Services":
                svc_adj_total = money(svc_adj_total + adj_amt)
            else:
                cons_adj_total = money(cons_adj_total + adj_amt)
            reconciled_count += 1
            if recon_out.status == "draft":
                draft_count += 1
            else:
                finalized_count += 1
            if recon_out.invoice_stage == "proforma":
                proforma_count += 1
            if recon_out.recorded_changed:
                drift_count += 1
        elif recon_out is not None:
            # Draft reconciliation exists but include_draft=False: preview stays hidden from active KPI
            eff_amt = rec_amt
            adj_amt = ZERO
            draft_count += 1
            if recon_out.invoice_stage == "proforma":
                proforma_count += 1
        else:
            eff_amt = rec_amt
            adj_amt = ZERO

        planned_amt = money(info["planned_amount"])
        sec_label = _label_pair(info["section_code"], info["section_name"])
        if info["is_unplanned_section"] and sec_label:
            sec_label = f"{sec_label} (Unplanned)"
        elif not sec_label:
            sec_label = "Whole AFE"

        items_out.append(
            WorkspaceItemOut(
                target_signature=sig,
                afe_id=item_afe_id,
                afe_code=info["afe_code"],
                scope=info["scope"],
                cost_group=info["cost_group"],
                target_kind=info["target_kind"],
                service_id=info["service_id"],
                consumable_category=info["consumable_category"],
                item_kind=info["item_kind"],
                item_id=info["item_id"],
                is_unplanned_section=info["is_unplanned_section"],
                unplanned_section_id=info["unplanned_section_id"],
                hole_section_id=info["hole_section_id"],
                charge_category=info["charge_category"],
                target_budget_key=info["target_budget_key"],
                is_afe_planned=info["is_afe_planned"],
                is_invoice_only=len(matched) == 0,
                mud_managed=spec.item_kind == "mud_section" and info["item_code"] == "Unassigned" and not spec.unplanned_section_id,
                raw_mud_amount=money(sum(ln.raw_mud_amount or ZERO for ln in matched)) if spec.item_kind == "mud_section" else None,
                item_code=info["item_code"],
                item_name=info["item_name"],
                service_group=info["service_group"],
                section_code=info["section_code"],
                section_name=info["section_name"],
                section_label=sec_label,
                uom=info["uom"],
                vendor_id=info["vendor_id"],
                vendor_code=info["vendor_code"],
                vendor_name=info["vendor_name"],
                standard_currency=info["standard_currency"],
                planned_amount=planned_amt,
                recorded_amount=rec_amt,
                recorded_usd=rec_usd,
                recorded_days_count=len(rec_dates),
                first_cost_date=first_dt,
                last_cost_date=last_dt,
                effective_amount=eff_amt,
                adjustment_amount=adj_amt,
                variance_vs_afe=money(planned_amt - eff_amt),
                reconciliation=recon_out,
                blocked_by_code=blocked_code,
                blocked_by_reason=blocked_reason,
            )
        )

    # Sort deterministically: Services then Consumables, planned then unplanned, code ascending
    items_out.sort(
        key=lambda x: (
            0 if x.cost_group == "Services" else 1,
            1 if x.is_unplanned_section else 0,
            x.consumable_category,
            x.service_group,
            x.item_code.upper(),
            x.section_code.upper(),
            x.charge_category.upper(),
        )
    )

    eligible_count = len(items_out)

    cost_adj_total = money(svc_adj_total + cons_adj_total)
    total_adj = money(mud_adj + cost_adj_total)
    final_reconciled = money(recorded_total + total_adj)

    warnings: list[str] = []
    if mixed_currencies:
        warnings.append(
            "This well spans multiple AFE currencies. Select a single AFE for exact single-currency KPI totals."
        )
    if drift_count:
        warnings.append(
            f"{drift_count} reconciled item{'s have' if drift_count != 1 else ' has'} daily costs that changed "
            "after the reconciliation was saved. Review flagged rows to confirm final invoice amounts."
        )
    if not progress_completed_at and scope_status == "active":
        warnings.append(
            "Well progress completion timestamp is not yet recorded. You may enter reconciliations now, "
            "but additional daily cost sheets could shift variances until progress is finalized."
        )

    return CostReconciliationWorkspaceOut(
        well_id=well.id,
        well_code=well.well_code,
        well_name=well.well_name,
        rig_id=rig.id if rig else well.rig_id,
        rig_code=rig.rig_code if rig else "",
        rig_name=rig.rig_name if rig else "",
        afe_id=primary_afe.id if (primary_afe and len(selected_afes) == 1) else None,
        afe_code=primary_afe.afe_code if (primary_afe and len(selected_afes) == 1) else "",
        afe_name=primary_afe.afe_name if (primary_afe and len(selected_afes) == 1) else "",
        scope=active_scope,
        scope_status=scope_status,
        is_frozen=is_frozen,
        blocker_message=blocker,
        progress_completed_at=progress_completed_at,
        standard_currency=std_cur,
        latest_usd_exchange_rate=latest_usd_fx,
        baseline_exchange_rates=bl_fx_map,
        include_draft=include_draft,
        afes=afe_refs,
        sections=sections_out,
        kpis=WorkspaceKpisOut(
            standard_currency=std_cur,
            mixed_currencies=mixed_currencies,
            effective_afe_total=effective_afe_total,
            recorded_services=recorded_services,
            recorded_consumables_non_mud=recorded_consumables_non_mud,
            recorded_mud_total=recorded_mud_total,
            recorded_tangibles=recorded_tangibles,
            recorded_other_expenses=recorded_other,
            recorded_total=recorded_total,
            mud_reconciliation_adjustment=mud_adj,
            has_mud_reconciliation=has_mud_recon,
            service_reconciliation_adjustment=svc_adj_total,
            consumable_reconciliation_adjustment=cons_adj_total,
            cost_reconciliation_adjustment=cost_adj_total,
            total_reconciliation_adjustment=total_adj,
            final_reconciled_total=final_reconciled,
            afe_balance_reconciled=money(effective_afe_total - final_reconciled),
            total_items=eligible_count,
            reconciled_items=reconciled_count,
            draft_items=draft_count,
            finalized_items=finalized_count,
            proforma_pending_items=proforma_count,
            drift_items=drift_count,
        ),
        items=items_out,
        warnings=warnings,
    )


def item_dates(
    db: Session,
    user: User,
    *,
    well_id: str,
    afe_id: str,
    cost_group: str,
    target_kind: str,
    service_id: str | None = None,
    consumable_category: str = "",
    item_kind: str = "",
    item_id: str | None = None,
    unplanned_section_id: str | None = None,
    hole_section_id: str | None = None,
    charge_category: str = "",
    include_draft: bool = True,
) -> CostReconciliationItemDatesOut:
    """Chronological daily breakdown (+ individual lines) for date-wise reconciliation."""
    org_id = user.organization_id
    if is_mud_chemical_target(consumable_category, item_kind) and item_kind != "mud_section":
        raise HTTPException(status_code=422, detail=MUD_EXCLUSION_MESSAGE)
    well, _rig, afe, _scope = _resolve_afe_and_well(db, org_id, well_id, afe_id)
    std_cur, usd_fx, _fx_map, _latest_dt = _afe_currency_and_usd_fx(db, org_id, afe)

    norm_kind = item_kind or (CATEGORY_TO_ITEM_KIND.get(consumable_category, "") if cost_group == "Consumables" else "")
    sig = build_target_signature(
        cost_group=cost_group,
        target_kind=target_kind,
        service_id=service_id,
        consumable_category=consumable_category,
        item_kind=norm_kind,
        item_id=item_id,
        unplanned_section_id=unplanned_section_id,
        hole_section_id=hole_section_id,
        charge_category=charge_category,
    )
    target = TargetSpec(
        cost_group=cost_group,
        target_kind=target_kind,
        service_id=service_id or "",
        consumable_category=consumable_category or "",
        item_kind=norm_kind,
        item_id=item_id or "",
        unplanned_section_id=unplanned_section_id or "",
        hole_section_id=hole_section_id or "",
        charge_category=charge_category or "",
    )

    recorded_lines = _load_recorded_lines(db, org_id, afe_ids=[afe.id], include_draft=include_draft)
    matched = [ln for ln in recorded_lines if line_matches_target(ln, target)]

    # Pull daily entry codes + line native qty/rate/remarks for rich display
    entry_ids = sorted({ln.entry_id for ln in matched})
    entry_meta = (
        {
            eid: (code, dt, st)
            for eid, code, dt, st in db.execute(
                select(
                    DailyCostEntry.id,
                    DailyCostEntry.daily_cost_code,
                    DailyCostEntry.cost_date,
                    DailyCostEntry.status,
                ).where(DailyCostEntry.id.in_(entry_ids))
            ).all()
        }
        if entry_ids
        else {}
    )

    line_extra: dict[str, tuple[Decimal, str, Decimal, str, Decimal, str]] = {}
    if cost_group == "Services" and matched:
        plain_ids = [ln.line_id for ln in matched if not ln.rate_item_id]
        ri_ids = [ln.rate_item_id for ln in matched if ln.rate_item_id]
        if plain_ids:
            for r in db.execute(
                select(
                    DailyCostServiceLine.id,
                    DailyCostServiceLine.quantity,
                    DailyCostServiceLine.quantity_unit,
                    func.coalesce(DailyCostServiceLine.override_rate, DailyCostServiceLine.captured_rate),
                    DailyCostServiceLine.currency,
                    DailyCostServiceLine.amount,
                    DailyCostServiceLine.remarks,
                ).where(DailyCostServiceLine.id.in_(plain_ids))
            ).all():
                line_extra[r[0]] = (money(r[1]), r[2] or "", money(r[3]), (r[4] or std_cur).upper(), money(r[5]), r[6] or "")
        if ri_ids:
            for r in db.execute(
                select(
                    DailyCostServiceRateItem.service_line_id,
                    DailyCostServiceRateItem.id,
                    DailyCostServiceRateItem.quantity,
                    DailyCostServiceRateItem.quantity_unit,
                    func.coalesce(DailyCostServiceRateItem.override_rate, DailyCostServiceRateItem.captured_rate),
                    DailyCostServiceRateItem.currency,
                    DailyCostServiceRateItem.amount,
                    DailyCostServiceLine.remarks,
                )
                .join(DailyCostServiceLine, DailyCostServiceRateItem.service_line_id == DailyCostServiceLine.id)
                .where(DailyCostServiceRateItem.id.in_(ri_ids))
            ).all():
                line_extra[f"{r[0]}:{r[1]}"] = (
                    money(r[2]), r[3] or "", money(r[4]), (r[5] or std_cur).upper(), money(r[6]), r[7] or ""
                )
    elif cost_group == "Consumables" and matched:
        c_ids = [ln.line_id for ln in matched]
        for r in db.execute(
            select(
                DailyCostConsumableLine.id,
                DailyCostConsumableLine.quantity,
                DailyCostConsumableLine.uom,
                func.coalesce(DailyCostConsumableLine.override_rate, DailyCostConsumableLine.captured_rate),
                DailyCostConsumableLine.currency,
                DailyCostConsumableLine.amount,
                DailyCostConsumableLine.remarks,
            ).where(DailyCostConsumableLine.id.in_(c_ids))
        ).all():
            line_extra[r[0]] = (money(r[1]), r[2] or "", money(r[3]), (r[4] or std_cur).upper(), money(r[5]), r[6] or "")

    existing = db.scalar(
        select(CostReconciliation).where(
            CostReconciliation.organization_id == org_id,
            CostReconciliation.afe_id == afe.id,
            CostReconciliation.target_signature == sig,
            CostReconciliation.is_deleted.is_(False),
        )
    )
    existing_out = _serialize_reconciliation(existing, recorded_lines) if existing else None
    dl_by_date_total: dict[date, CostReconciliationDateLineOut] = {}
    dl_by_date_line: dict[tuple[date, str], CostReconciliationDateLineOut] = {}
    if existing_out and existing_out.reconciliation_mode == "date_wise":
        for dl in existing_out.date_lines:
            if not dl.source_line_key:
                dl_by_date_total[dl.cost_date] = dl
            else:
                dl_by_date_line[(dl.cost_date, dl.source_line_key)] = dl

    by_date: dict[date, list[RecordedLineFact]] = defaultdict(list)
    for ln in matched:
        by_date[ln.cost_date].append(ln)
    all_dates = sorted(set(by_date.keys()) | set(dl_by_date_total.keys()) | {d for d, _ in dl_by_date_line.keys()})

    date_groups: list[ItemDateGroupOut] = []
    rec_total = ZERO
    rec_usd_total = ZERO
    eff_total = ZERO

    for dt in all_dates:
        day_lines = by_date.get(dt, [])
        day_rec = money(sum((ln.standard_amount for ln in day_lines), ZERO))
        day_rec_usd = money(sum((ln.usd_amount for ln in day_lines), ZERO))
        rec_total = money(rec_total + day_rec)
        rec_usd_total = money(rec_usd_total + day_rec_usd)

        rep = day_lines[0] if day_lines else None
        e_code, _, e_status = entry_meta.get(rep.entry_id, ("", dt, "submitted")) if rep else ("", dt, "submitted")
        sec_labels = sorted({_label_pair(ln.section_code, ln.section_name) for ln in day_lines if ln.section_code or ln.section_name})

        date_total_dl = dl_by_date_total.get(dt)
        line_items_out: list[ItemRecordedLineOut] = []
        any_line_dl = False
        day_eff = ZERO

        for ln in day_lines:
            lkey = build_source_line_key(ln.line_id, ln.rate_item_id or None)
            extra = line_extra.get(lkey, (ZERO, ln.uom, ZERO, std_cur, ln.standard_amount, ""))
            ldl = dl_by_date_line.get((dt, lkey))
            if ldl:
                any_line_dl = True
                day_eff = money(day_eff + money(ldl.reconciled_standard_amount))
            else:
                day_eff = money(day_eff + ln.standard_amount)
            line_items_out.append(
                ItemRecordedLineOut(
                    line_id=ln.line_id,
                    rate_item_id=ln.rate_item_id,
                    source_line_key=lkey,
                    activity_label=_label_pair(ln.activity_code, ln.activity_name),
                    sub_activity_label=_label_pair(ln.sub_activity_code, ln.sub_activity_name),
                    section_label=_label_pair(ln.section_code, ln.section_name),
                    phase_label=_label_pair(ln.phase_code, ln.phase_name),
                    classification=ln.classification or "Planned",
                    charge_category=ln.charge_category or "",
                    charging_basis=ln.charging_basis or "",
                    quantity=extra[0],
                    quantity_unit=extra[1],
                    unit_rate=extra[2],
                    native_currency=extra[3],
                    native_amount=extra[4],
                    standard_amount=ln.standard_amount,
                    usd_amount=ln.usd_amount,
                    vendor_name=_label_pair(ln.vendor_code, ln.vendor_name) or ln.party_name,
                    remarks=extra[5],
                    existing_date_line=ldl,
                )
            )

        if date_total_dl is not None:
            override_kind = "date_total"
            day_eff = money(date_total_dl.reconciled_standard_amount)
        elif any_line_dl:
            override_kind = "line_level"
        else:
            override_kind = "none"
            day_eff = day_rec

        eff_total = money(eff_total + day_eff)
        date_groups.append(
            ItemDateGroupOut(
                entry_id=rep.entry_id if rep else None,
                daily_cost_code=e_code,
                cost_date=dt,
                entry_status=e_status,
                section_summary=", ".join(sec_labels) if sec_labels else "Whole well",
                recorded_day_total=day_rec,
                recorded_day_usd=day_rec_usd,
                effective_day_total=day_eff,
                adjustment_day_total=money(day_eff - day_rec),
                is_overridden=override_kind != "none",
                override_kind=override_kind,
                existing_date_line=date_total_dl,
                lines=line_items_out,
            )
        )

    return CostReconciliationItemDatesOut(
        well_id=well.id,
        afe_id=afe.id,
        standard_currency=std_cur,
        latest_usd_exchange_rate=usd_fx,
        target_signature=sig,
        recorded_total=rec_total,
        recorded_usd=rec_usd_total,
        effective_total=eff_total,
        adjustment_total=money(eff_total - rec_total),
        existing_reconciliation_id=existing.id if existing else None,
        existing_mode=existing.reconciliation_mode if existing else None,
        dates=date_groups,
    )


def list_entries(
    db: Session,
    user: User,
    *,
    rig_id: str | None = None,
    well_id: str | None = None,
    afe_id: str | None = None,
    scope: str | None = None,
    cost_group: str | None = None,
    mode: str | None = None,
    status_filter: str | None = None,
    invoice_stage: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    deleted: bool = False,
    include_draft_sheets: bool = True,
) -> list[CostReconciliationOut]:
    stmt = select(CostReconciliation).where(
        CostReconciliation.organization_id == user.organization_id,
        CostReconciliation.is_deleted.is_(deleted),
    )
    if rig_id:
        stmt = stmt.where(CostReconciliation.rig_id == rig_id)
    if well_id:
        stmt = stmt.where(CostReconciliation.well_id == well_id)
    if afe_id:
        stmt = stmt.where(CostReconciliation.afe_id == afe_id)
    if scope:
        stmt = stmt.where(CostReconciliation.scope == scope)
    if cost_group:
        stmt = stmt.where(CostReconciliation.cost_group == cost_group)
    if mode:
        stmt = stmt.where(CostReconciliation.reconciliation_mode == mode)
    if status_filter:
        stmt = stmt.where(CostReconciliation.status == status_filter)
    if invoice_stage:
        stmt = stmt.where(CostReconciliation.invoice_stage == invoice_stage)
    if date_from is not None:
        stmt = stmt.where(CostReconciliation.effective_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(CostReconciliation.effective_date <= date_to)

    order = (
        CostReconciliation.deleted_at.desc()
        if deleted
        else CostReconciliation.updated_at.desc()
    )
    rows = list(db.scalars(stmt.order_by(order, CostReconciliation.reconciliation_code.desc())).all())
    if not rows:
        return []
    recorded_lines = (
        _load_recorded_lines(db, user.organization_id, afe_ids={r.afe_id for r in rows}, include_draft=include_draft_sheets)
        if not deleted
        else None
    )
    return [_serialize_reconciliation(r, recorded_lines, include_events=False) for r in rows]


def list_date_ledger(
    db: Session,
    user: User,
    *,
    rig_id: str | None = None,
    well_id: str | None = None,
    afe_id: str | None = None,
    scope: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[CostReconciliationLedgerRow]:
    stmt = (
        select(CostReconciliationDateLine, CostReconciliation)
        .join(CostReconciliation, CostReconciliationDateLine.reconciliation_id == CostReconciliation.id)
        .where(
            CostReconciliation.organization_id == user.organization_id,
            CostReconciliation.is_deleted.is_(False),
            CostReconciliation.reconciliation_mode == "date_wise",
        )
    )
    if rig_id:
        stmt = stmt.where(CostReconciliation.rig_id == rig_id)
    if well_id:
        stmt = stmt.where(CostReconciliation.well_id == well_id)
    if afe_id:
        stmt = stmt.where(CostReconciliation.afe_id == afe_id)
    if scope:
        stmt = stmt.where(CostReconciliation.scope == scope)
    if date_from is not None:
        stmt = stmt.where(CostReconciliationDateLine.cost_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(CostReconciliationDateLine.cost_date <= date_to)

    pairs = db.execute(
        stmt.order_by(CostReconciliationDateLine.cost_date.desc(), CostReconciliation.reconciliation_code.asc())
    ).all()
    if not pairs:
        return []
    afe_ids = {rec.afe_id for _, rec in pairs}
    recorded_lines = _load_recorded_lines(db, user.organization_id, afe_ids=afe_ids, include_draft=True)
    lines_by_afe: dict[str, list[RecordedLineFact]] = defaultdict(list)
    for ln in recorded_lines:
        lines_by_afe[ln.afe_id].append(ln)

    out: list[CostReconciliationLedgerRow] = []
    for dl, rec in pairs:
        t = _model_to_target(rec)
        day_lines = [
            ln for ln in lines_by_afe.get(rec.afe_id, ())
            if ln.cost_date == dl.cost_date and line_matches_target(ln, t)
        ]
        if dl.source_line_id:
            day_lines = [
                ln for ln in day_lines
                if ln.line_id == dl.source_line_id
                and (not dl.source_rate_item_id or ln.rate_item_id == dl.source_rate_item_id)
            ]
        live_rec = money(sum((ln.standard_amount for ln in day_lines), ZERO))
        rec_std = money(dl.reconciled_standard_amount)
        out.append(
            CostReconciliationLedgerRow(
                id=dl.id,
                reconciliation_id=rec.id,
                reconciliation_code=rec.reconciliation_code,
                status=rec.status,
                well_id=rec.well_id,
                well_code=rec.well_code_snapshot,
                well_name=rec.well_name_snapshot,
                afe_id=rec.afe_id,
                afe_code=rec.afe_code_snapshot,
                scope=rec.scope,
                cost_group=rec.cost_group,
                item_code=rec.item_code_snapshot,
                item_name=rec.item_name_snapshot,
                consumable_category=rec.consumable_category or "",
                section_label=_label_pair(rec.section_code_snapshot, rec.section_name_snapshot) or "Whole AFE",
                is_unplanned_section=bool(rec.is_unplanned_section),
                cost_date=dl.cost_date,
                source_line_label=dl.source_line_label_snapshot or "Whole date",
                classification=dl.classification_snapshot or "",
                charge_category=dl.charge_category_snapshot or "",
                standard_currency=rec.standard_currency,
                recorded_standard=live_rec,
                reconciled_standard=rec_std,
                adjustment_standard=money(rec_std - live_rec),
                input_currency=dl.input_currency,
                exchange_rate=money(dl.exchange_rate),
                reconciled_native=money(dl.reconciled_native_amount),
                invoice_stage=dl.invoice_stage or rec.invoice_stage,
                invoice_number=dl.invoice_number or rec.invoice_number,
                invoice_date=dl.invoice_date or rec.invoice_date,
                remarks=dl.remarks or rec.remarks,
            )
        )
    return out


def get_entry(db: Session, user: User, entry_id: str) -> CostReconciliationOut:
    row = db.scalar(
        select(CostReconciliation).where(
            CostReconciliation.organization_id == user.organization_id,
            CostReconciliation.id == entry_id,
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Cost reconciliation record not found.")
    recorded_lines = (
        _load_recorded_lines(db, user.organization_id, afe_ids=[row.afe_id], include_draft=True)
        if not row.is_deleted
        else None
    )
    return _serialize_reconciliation(row, recorded_lines, include_events=True)


def preview_entry(db: Session, user: User, payload: CostReconciliationPreviewIn) -> CostReconciliationPreviewOut:
    """Side-effect-free calculation preview for the reconciliation editor dialog."""
    org_id = user.organization_id
    well, _rig, afe, scope = _resolve_afe_and_well(db, org_id, payload.well_id, payload.afe_id)
    bl = _latest_baseline_for_afe(db, org_id, afe.id)
    std_cur, default_usd_fx, fx_map, latest_afe_dt = _afe_currency_and_usd_fx(db, org_id, afe, bl)
    meta = _resolve_target_metadata(
        db,
        org_id,
        well,
        afe,
        scope,
        cost_group=payload.cost_group,
        target_kind=payload.target_kind,
        service_id=payload.service_id,
        consumable_category=payload.consumable_category,
        item_kind=payload.item_kind,
        unplanned_mud_type=payload.unplanned_mud_type,
        item_id=payload.item_id,
        unplanned_section_id=payload.unplanned_section_id,
        hole_section_id=payload.hole_section_id,
        charge_category=payload.charge_category,
        target_budget_key=payload.target_budget_key,
        vendor_id=payload.vendor_id,
        baseline=bl,
    )
    conflict = _check_overlaps(
        db, org_id, afe.id, meta["target"], exclude_id=payload.exclude_reconciliation_id
    )
    fx = _resolve_input_fx(payload.input_currency, std_cur, payload.exchange_rate, fx_map)
    usd_fx = Decimal("1.000") if std_cur == "USD" else money(payload.usd_exchange_rate or default_usd_fx)

    recorded_lines = _load_recorded_lines(db, org_id, afe_ids=[afe.id], include_draft=payload.include_draft)
    matched = [ln for ln in recorded_lines if line_matches_target(ln, meta["target"])]
    rec_std = money(sum((ln.standard_amount for ln in matched), ZERO))
    rec_usd = money(sum((ln.usd_amount for ln in matched), ZERO))
    eff_date = _default_effective_date(
        payload.reconciliation_mode, payload.effective_date, matched, payload.date_lines, latest_afe_dt, well, scope
    )

    warnings: list[str] = []
    if len(matched) == 0:
        warnings.append("No recorded daily cost lines match this target yet (will be flagged as invoice-only).")

    if payload.reconciliation_mode == "lump_sum":
        ls_native = money(payload.lump_sum_native_amount)
        ls_std = ls_native if payload.input_currency == std_cur else convert_amount(ls_native, fx)
        ls_usd = ls_std if std_cur == "USD" else convert_amount(ls_std, usd_fx)
        reconciled_std = ls_std
        reconciled_usd = ls_usd
        dl_specs: tuple[DateLineSpec, ...] = ()
    else:
        _, dl_list, adj_std_sum, adj_usd_sum = _build_date_line_models(
            org_id,
            "preview",
            payload.date_lines,
            matched,
            default_input_currency=payload.input_currency,
            default_fx=fx,
            default_usd_fx=usd_fx,
            standard_currency=std_cur,
            fx_map=fx_map,
        )
        ls_std = ZERO
        ls_usd = ZERO
        reconciled_std = money(rec_std + adj_std_sum)
        reconciled_usd = money(rec_usd + adj_usd_sum)
        dl_specs = tuple(dl_list)

    spec = ReconciliationRecordSpec(
        id="preview",
        reconciliation_code="PREVIEW",
        well_id=well.id,
        afe_id=afe.id,
        scope=scope,
        status="draft",
        mode=payload.reconciliation_mode,
        allocation_method=payload.allocation_method,
        effective_date=eff_date,
        standard_currency=std_cur,
        usd_exchange_rate=usd_fx,
        target=meta["target"],
        is_afe_planned=meta["is_afe_planned"],
        is_unplanned_section=meta["is_unplanned_section"],
        is_invoice_only=len(matched) == 0,
        item_code=meta["item_code"],
        item_name=meta["item_name"],
        service_group=meta["service_group"],
        section_code=meta["section_code"],
        section_name=meta["section_name"],
        uom=meta["uom"],
        vendor_id=meta["vendor_id"] or "",
        vendor_code=meta["vendor_code"],
        vendor_name=meta["vendor_name"],
        recorded_standard_snapshot=rec_std,
        lump_sum_standard_amount=ls_std,
        lump_sum_usd_amount=ls_usd,
        date_lines=dl_specs,
    )
    resolved = resolve_reconciliation_deltas([spec], matched)
    allocs = [
        AllocationPreviewRow(
            cost_date=f.cost_date,
            section_label=_label_pair(f.section_code, f.section_name) or "Whole well",
            phase_label=_label_pair(f.phase_code, f.phase_name),
            activity_label=_label_pair(f.activity_code, f.activity_name),
            classification=f.classification,
            vendor_name=_label_pair(f.vendor_code, f.vendor_name) or f.party_name,
            budget_key=f.budget_key,
            delta_standard=f.delta_standard,
            delta_usd=f.delta_usd,
        )
        for f in resolved.facts
    ]

    return CostReconciliationPreviewOut(
        valid=conflict is None,
        conflict_error=conflict or "",
        standard_currency=std_cur,
        exchange_rate=fx,
        usd_exchange_rate=usd_fx,
        effective_date=eff_date,
        recorded_standard_total=rec_std,
        recorded_usd_total=rec_usd,
        reconciled_standard_total=reconciled_std,
        reconciled_usd_total=reconciled_usd,
        adjustment_standard=money(reconciled_std - rec_std),
        adjustment_usd=money(reconciled_usd - rec_usd),
        is_invoice_only=len(matched) == 0,
        allocations=allocs,
        warnings=warnings,
    )


# ── Write Endpoints ─────────────────────────────────────────────────────────


def create_entry(
    db: Session,
    user: User,
    payload: CostReconciliationCreate,
    *,
    can_finalize: bool = False,
    can_read_invoices: bool = False,
    request: Request | None = None,
    action_label: str = "create",
    auto_commit: bool = True,
) -> CostReconciliationOut:
    org_id = user.organization_id
    if payload.finalize and not can_finalize:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied. Finalizing requires daily-cost:reconcile-finalize.",
        )

    well, rig, afe, scope = _resolve_afe_and_well(db, org_id, payload.well_id, payload.afe_id)
    if payload.item_kind == "mud_section":
        db.execute(select(Afe.id).where(Afe.organization_id == org_id, Afe.id == afe.id).with_for_update())
    if payload.additional_mud_sections:
        # Validate every share under the AFE lock. One transaction and one audited
        # settlement per section, without an extra adjustment for the invoice.
        available = {ln.item_id: ln for ln in _load_recorded_lines(
            db, org_id, afe_ids=[afe.id], include_draft=False
        ) if ln.item_kind == "mud_section"}
        base = payload.model_copy(update={"additional_mud_sections": [], "mud_invoice_total": None})
        parts = [base]
        for share in payload.additional_mud_sections:
            line = available.get(share.item_id)
            if not line:
                raise HTTPException(status_code=409, detail="Mud invoice scope changed. Reload the submitted sections.")
            parts.append(base.model_copy(update={
                "item_id": line.item_id, "lump_sum_native_amount": share.amount,
                "unplanned_section_id": line.unplanned_section_id or None,
                "hole_section_id": None if line.unplanned_section_id else line.hole_section_id,
                "expected_technical": share.expected_technical, "unplanned_mud_type": None,
            }))
        saved = [create_entry(db, user, part, can_finalize=can_finalize, can_read_invoices=can_read_invoices,
                              request=request, action_label=action_label, auto_commit=False) for part in parts]
        if auto_commit:
            db.commit()
        return saved[0]
    blocker = well_lifecycle.reconciliation_blocker(well, scope, "creating a cost reconciliation")
    if blocker:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=blocker)

    bl = _latest_baseline_for_afe(db, org_id, afe.id)
    std_cur, default_usd_fx, fx_map, latest_afe_dt = _afe_currency_and_usd_fx(db, org_id, afe, bl)
    meta = _resolve_target_metadata(
        db,
        org_id,
        well,
        afe,
        scope,
        cost_group=payload.cost_group,
        target_kind=payload.target_kind,
        service_id=payload.service_id,
        consumable_category=payload.consumable_category,
        item_kind=payload.item_kind,
        unplanned_mud_type=payload.unplanned_mud_type,
        item_id=payload.item_id,
        unplanned_section_id=payload.unplanned_section_id,
        hole_section_id=payload.hole_section_id,
        charge_category=payload.charge_category,
        target_budget_key=payload.target_budget_key,
        vendor_id=payload.vendor_id,
        baseline=bl,
    )
    conflict = _check_overlaps(db, org_id, afe.id, meta["target"])
    if conflict:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=conflict)

    linked_id, linked_num = _resolve_linked_invoice(
        db, org_id, well.id, payload.linked_invoice_id, can_read_invoices=can_read_invoices
    )
    fx = _resolve_input_fx(payload.input_currency, std_cur, payload.exchange_rate, fx_map)
    usd_fx = Decimal("1.000") if std_cur == "USD" else money(payload.usd_exchange_rate or default_usd_fx)

    recorded_lines = _load_recorded_lines(db, org_id, afe_ids=[afe.id], include_draft=True)
    matched = [ln for ln in recorded_lines if line_matches_target(ln, meta["target"])]
    rec_std = money(sum((ln.standard_amount for ln in matched), ZERO))
    rec_usd = money(sum((ln.usd_amount for ln in matched), ZERO))
    eff_date = _default_effective_date(
        payload.reconciliation_mode, payload.effective_date, matched, payload.date_lines, latest_afe_dt, well, scope
    )

    # Inherit predominant vendor from recorded lines if caller didn't pick one explicitly
    v_id, v_code, v_name = meta["vendor_id"], meta["vendor_code"], meta["vendor_name"]
    if not v_id and matched:
        for ln in matched:
            if ln.vendor_id:
                v_id, v_code, v_name = ln.vendor_id, ln.vendor_code, ln.vendor_name
                break

    code = _next_code(db, org_id, well.well_code)
    now_ts = _now()
    actor = _actor_name(user)

    row = CostReconciliation(
        organization_id=org_id,
        reconciliation_code=code,
        rig_id=rig.id,
        rig_code_snapshot=rig.rig_code,
        rig_name_snapshot=rig.rig_name,
        well_id=well.id,
        well_code_snapshot=well.well_code,
        well_name_snapshot=well.well_name,
        afe_id=afe.id,
        afe_code_snapshot=afe.afe_code,
        afe_name_snapshot=afe.afe_name,
        scope=scope,
        cost_group=payload.cost_group,
        target_kind=payload.target_kind,
        target_signature=meta["target_signature"],
        service_id=meta["service_id"],
        consumable_category=meta["consumable_category"],
        item_kind=meta["item_kind"],
        item_id=meta["item_id"],
        is_unplanned_section=meta["is_unplanned_section"],
        unplanned_section_id=meta["unplanned_section_id"],
        hole_section_id=meta["hole_section_id"],
        charge_category=meta["charge_category"],
        target_budget_key=meta["target_budget_key"],
        is_afe_planned=meta["is_afe_planned"],
        is_invoice_only=len(matched) == 0,
        item_code_snapshot=meta["item_code"],
        item_name_snapshot=meta["item_name"],
        service_group_snapshot=meta["service_group"],
        section_code_snapshot=meta["section_code"],
        section_name_snapshot=meta["section_name"],
        uom_snapshot=meta["uom"],
        vendor_id=v_id,
        vendor_code_snapshot=v_code,
        vendor_name_snapshot=v_name,
        reconciliation_mode=payload.reconciliation_mode,
        allocation_method=payload.allocation_method,
        effective_date=eff_date,
        status="finalized" if payload.finalize else "draft",
        standard_currency=std_cur,
        input_currency=payload.input_currency,
        exchange_rate=fx,
        usd_exchange_rate=usd_fx,
        recorded_standard_snapshot=rec_std,
        invoice_stage=payload.invoice_stage,
        proforma_reference=payload.proforma_reference,
        proforma_amount=money(payload.proforma_amount) if payload.proforma_amount is not None else None,
        invoice_number=payload.invoice_number,
        invoice_date=payload.invoice_date,
        linked_invoice_id=linked_id,
        linked_invoice_number_snapshot=linked_num,
        remarks=payload.remarks,
        revision=1,
        finalized_at=now_ts if payload.finalize else None,
        finalized_by=actor if payload.finalize else "",
        created_by=actor,
        updated_by=actor,
        created_at=now_ts,
        updated_at=now_ts,
    )
    db.add(row)
    _flush(db, operation="creating cost reconciliation")
    if row.item_kind == "mud_section":
        if payload.expected_technical is not None and payload.expected_technical != rec_std:
            raise HTTPException(status_code=409, detail="Technical cost changed. Refresh and review the new amount.")
        if not matched:
            raise HTTPException(status_code=409, detail="Mud consumption changed. Refresh the workspace.")
        db.add_all(MudSettlementSource(reconciliation_id=row.id, line_id=ln.line_id,
                                       mud_type=row.item_code_snapshot, path_id=ln.path_id or None) for ln in matched)

    if payload.reconciliation_mode == "lump_sum":
        ls_native = money(payload.lump_sum_native_amount)
        ls_std = ls_native if payload.input_currency == std_cur else convert_amount(ls_native, fx)
        ls_usd = ls_std if std_cur == "USD" else convert_amount(ls_std, usd_fx)
        row.lump_sum_native_amount = ls_native
        row.lump_sum_standard_amount = ls_std
        row.reconciled_standard_total = ls_std
        row.adjustment_standard_snapshot = money(ls_std - rec_std)
        row.reconciled_usd_total = ls_usd
        row.adjustment_usd_snapshot = money(ls_usd - rec_usd)
        row.date_line_count = 0
    else:
        dl_models, _, adj_std, adj_usd = _build_date_line_models(
            org_id,
            row.id,
            payload.date_lines,
            matched,
            default_input_currency=payload.input_currency,
            default_fx=fx,
            default_usd_fx=usd_fx,
            standard_currency=std_cur,
            fx_map=fx_map,
        )
        row.date_lines = dl_models
        row.lump_sum_native_amount = None
        row.lump_sum_standard_amount = None
        row.reconciled_standard_total = money(rec_std + adj_std)
        row.adjustment_standard_snapshot = adj_std
        row.reconciled_usd_total = money(rec_usd + adj_usd)
        row.adjustment_usd_snapshot = adj_usd
        row.date_line_count = len(dl_models)

    _flush(db, operation="saving cost reconciliation lines")
    _add_event(
        db,
        rec=row,
        action=action_label,
        previous_total=rec_std,
        new_total=row.reconciled_standard_total,
        remarks=payload.remarks,
        user=user,
    )
    if payload.finalize:
        _add_event(
            db,
            rec=row,
            action="finalize",
            previous_total=row.reconciled_standard_total,
            new_total=row.reconciled_standard_total,
            remarks="Finalized on save.",
            user=user,
        )

    sign = "+" if row.adjustment_standard_snapshot > 0 else ""
    audit.record(
        db,
        organization_id=org_id,
        action="create_and_finalize" if payload.finalize else action_label,
        entity_type="cost_reconciliation",
        actor=user,
        entity_id=row.id,
        entity_label=row.reconciliation_code,
        summary=(
            f"{row.reconciliation_mode} reconciliation for {row.item_code_snapshot} ({row.well_code_snapshot} / "
            f"{row.afe_code_snapshot}): recorded {rec_std} → reconciled {row.reconciled_standard_total} "
            f"{std_cur} ({sign}{row.adjustment_standard_snapshot}). Stage: {row.invoice_stage}. {row.remarks}"
        ),
        request=request,
    )
    if auto_commit:
        db.commit()
        db.refresh(row)
    return _serialize_reconciliation(row, recorded_lines, include_events=True)


def update_entry(
    db: Session,
    user: User,
    entry_id: str,
    payload: CostReconciliationUpdate,
    *,
    can_finalize: bool = False,
    can_read_invoices: bool = False,
    request: Request | None = None,
) -> CostReconciliationOut:
    org_id = user.organization_id
    row = db.scalar(
        select(CostReconciliation).where(
            CostReconciliation.organization_id == org_id,
            CostReconciliation.id == entry_id,
            CostReconciliation.is_deleted.is_(False),
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Cost reconciliation record not found.")
    if row.status == "finalized":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Reconciliation {row.reconciliation_code} is Finalized. "
                "Reopen it first (with a reason) before editing."
            ),
        )
    if row.revision != payload.expected_revision:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Reconciliation {row.reconciliation_code} was modified by someone else "
                f"(expected revision {payload.expected_revision}, current is {row.revision}). Reload and retry."
            ),
        )
    if payload.finalize and not can_finalize:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied. Finalizing requires daily-cost:reconcile-finalize.",
        )

    well, _rig, afe, scope = _resolve_afe_and_well(db, org_id, row.well_id, row.afe_id)
    blocker = well_lifecycle.reconciliation_blocker(well, scope, "editing a cost reconciliation")
    if blocker:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=blocker)

    mode_switched = row.reconciliation_mode != payload.reconciliation_mode
    if mode_switched and not payload.confirm_mode_switch:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Switching mode from '{row.reconciliation_mode}' to '{payload.reconciliation_mode}' "
                "replaces the existing reconciled figures. Confirm mode switch to proceed."
            ),
        )

    # Preserve existing linked invoice if user didn't change it and lacks invoice-processing:read
    if payload.linked_invoice_id == row.linked_invoice_id:
        linked_id, linked_num = row.linked_invoice_id, row.linked_invoice_number_snapshot
    else:
        linked_id, linked_num = _resolve_linked_invoice(
            db, org_id, well.id, payload.linked_invoice_id, can_read_invoices=can_read_invoices
        )

    if payload.vendor_id and payload.vendor_id != row.vendor_id:
        vendor = db.scalar(
            select(Vendor).where(Vendor.organization_id == org_id, Vendor.id == payload.vendor_id)
        )
        if not vendor:
            raise HTTPException(status_code=404, detail="Vendor not found.")
        row.vendor_id = vendor.id
        row.vendor_code_snapshot = vendor.vendor_code
        row.vendor_name_snapshot = vendor.vendor_name
    elif payload.vendor_id is None:
        row.vendor_id = None
        row.vendor_code_snapshot = ""
        row.vendor_name_snapshot = ""

    bl = _latest_baseline_for_afe(db, org_id, afe.id)
    std_cur, default_usd_fx, fx_map, latest_afe_dt = _afe_currency_and_usd_fx(db, org_id, afe, bl)
    fx = _resolve_input_fx(payload.input_currency, std_cur, payload.exchange_rate, fx_map)
    usd_fx = Decimal("1.000") if std_cur == "USD" else money(payload.usd_exchange_rate or default_usd_fx)

    recorded_lines = _load_recorded_lines(db, org_id, afe_ids=[afe.id], include_draft=True)
    target = _model_to_target(row)
    matched = [ln for ln in recorded_lines if line_matches_target(ln, target)]
    rec_std = money(sum((ln.standard_amount for ln in matched), ZERO))
    rec_usd = money(sum((ln.usd_amount for ln in matched), ZERO))
    prev_total = money(row.reconciled_standard_total)

    row.reconciliation_mode = payload.reconciliation_mode
    row.allocation_method = payload.allocation_method
    row.effective_date = _default_effective_date(
        payload.reconciliation_mode, payload.effective_date, matched, payload.date_lines, latest_afe_dt, well, scope
    )
    row.input_currency = payload.input_currency
    row.exchange_rate = fx
    row.usd_exchange_rate = usd_fx
    row.recorded_standard_snapshot = rec_std
    row.is_invoice_only = len(matched) == 0
    row.invoice_stage = payload.invoice_stage
    row.proforma_reference = payload.proforma_reference
    row.proforma_amount = money(payload.proforma_amount) if payload.proforma_amount is not None else None
    row.invoice_number = payload.invoice_number
    row.invoice_date = payload.invoice_date
    row.linked_invoice_id = linked_id
    row.linked_invoice_number_snapshot = linked_num
    row.remarks = payload.remarks
    row.revision += 1
    row.updated_by = _actor_name(user)
    row.updated_at = _now()

    # Clear prior date lines atomically before attaching replacement rows
    row.date_lines.clear()
    _flush(db, operation="clearing prior cost reconciliation date lines")

    if payload.reconciliation_mode == "lump_sum":
        ls_native = money(payload.lump_sum_native_amount)
        ls_std = ls_native if payload.input_currency == std_cur else convert_amount(ls_native, fx)
        ls_usd = ls_std if std_cur == "USD" else convert_amount(ls_std, usd_fx)
        row.lump_sum_native_amount = ls_native
        row.lump_sum_standard_amount = ls_std
        row.reconciled_standard_total = ls_std
        row.adjustment_standard_snapshot = money(ls_std - rec_std)
        row.reconciled_usd_total = ls_usd
        row.adjustment_usd_snapshot = money(ls_usd - rec_usd)
        row.date_line_count = 0
    else:
        dl_models, _, adj_std, adj_usd = _build_date_line_models(
            org_id,
            row.id,
            payload.date_lines,
            matched,
            default_input_currency=payload.input_currency,
            default_fx=fx,
            default_usd_fx=usd_fx,
            standard_currency=std_cur,
            fx_map=fx_map,
        )
        row.date_lines.extend(dl_models)
        row.lump_sum_native_amount = None
        row.lump_sum_standard_amount = None
        row.reconciled_standard_total = money(rec_std + adj_std)
        row.adjustment_standard_snapshot = adj_std
        row.reconciled_usd_total = money(rec_usd + adj_usd)
        row.adjustment_usd_snapshot = adj_usd
        row.date_line_count = len(dl_models)

    if payload.finalize:
        row.status = "finalized"
        row.finalized_at = _now()
        row.finalized_by = _actor_name(user)

    _flush(db, operation="updating cost reconciliation")
    ev_action = "mode_switch" if mode_switched else "update"
    _add_event(
        db,
        rec=row,
        action=ev_action,
        previous_total=prev_total,
        new_total=row.reconciled_standard_total,
        remarks=payload.remarks,
        user=user,
    )
    if payload.finalize:
        _add_event(
            db,
            rec=row,
            action="finalize",
            previous_total=row.reconciled_standard_total,
            new_total=row.reconciled_standard_total,
            remarks="Finalized on save.",
            user=user,
        )

    audit.record(
        db,
        organization_id=org_id,
        action="update_and_finalize" if payload.finalize else ev_action,
        entity_type="cost_reconciliation",
        actor=user,
        entity_id=row.id,
        entity_label=row.reconciliation_code,
        summary=(
            f"Updated {row.item_code_snapshot} ({row.reconciliation_mode}, rev {row.revision}): "
            f"{prev_total} → {row.reconciled_standard_total} {std_cur} (stage: {row.invoice_stage}). {row.remarks}"
        ),
        request=request,
    )
    db.commit()
    db.refresh(row)
    return _serialize_reconciliation(row, recorded_lines, include_events=True)


def finalize_entry(
    db: Session,
    user: User,
    entry_id: str,
    *,
    remarks: str = "",
    expected_revision: int | None = None,
    request: Request | None = None,
    auto_commit: bool = True,
) -> CostReconciliationOut:
    org_id = user.organization_id
    row = db.scalar(
        select(CostReconciliation).where(
            CostReconciliation.organization_id == org_id,
            CostReconciliation.id == entry_id,
            CostReconciliation.is_deleted.is_(False),
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Cost reconciliation record not found.")
    if row.status == "finalized":
        raise HTTPException(status_code=409, detail=f"{row.reconciliation_code} is already finalized.")
    if expected_revision is not None and row.revision != expected_revision:
        raise HTTPException(
            status_code=409,
            detail=f"{row.reconciliation_code} revision mismatch (reload before finalizing).",
        )
    well, _rig, _afe, scope = _resolve_afe_and_well(db, org_id, row.well_id, row.afe_id)
    blocker = well_lifecycle.reconciliation_blocker(well, scope, "finalizing a cost reconciliation")
    if blocker:
        raise HTTPException(status_code=409, detail=blocker)

    # Refresh live recorded snapshot on finalization so drift starts clean from sign-off
    recorded_lines = _load_recorded_lines(db, org_id, afe_ids=[row.afe_id], include_draft=True)
    target = _model_to_target(row)
    matched = [ln for ln in recorded_lines if line_matches_target(ln, target)]
    rec_std = money(sum((ln.standard_amount for ln in matched), ZERO))
    rec_usd = money(sum((ln.usd_amount for ln in matched), ZERO))
    if row.item_kind == "mud_section" and (not matched or rec_std != row.recorded_standard_snapshot):
        raise HTTPException(status_code=409, detail="Technical mud cost changed. Review and save the agreement again.")
    row.recorded_standard_snapshot = rec_std
    if row.reconciliation_mode == "lump_sum":
        ls_std = money(row.lump_sum_standard_amount)
        ls_usd = ls_std if row.standard_currency.upper() == "USD" else convert_amount(ls_std, money(row.usd_exchange_rate))
        row.reconciled_standard_total = ls_std
        row.adjustment_standard_snapshot = money(ls_std - rec_std)
        row.reconciled_usd_total = ls_usd
        row.adjustment_usd_snapshot = money(ls_usd - rec_usd)
    else:
        by_date: dict[date, list[RecordedLineFact]] = defaultdict(list)
        for ln in matched:
            by_date[ln.cost_date].append(ln)
        adj_s = ZERO
        adj_u = ZERO
        for dl in row.date_lines:
            dlines = by_date.get(dl.cost_date, [])
            if dl.source_line_id:
                dlines = [
                    ln for ln in dlines
                    if ln.line_id == dl.source_line_id
                    and (not dl.source_rate_item_id or ln.rate_item_id == dl.source_rate_item_id)
                ]
            ls = money(sum((ln.standard_amount for ln in dlines), ZERO))
            lu = money(sum((ln.usd_amount for ln in dlines), ZERO))
            dl.recorded_standard_snapshot = ls
            dl.adjustment_standard_snapshot = money(money(dl.reconciled_standard_amount) - ls)
            adj_s = money(adj_s + dl.adjustment_standard_snapshot)
            ru = money(dl.reconciled_standard_amount) if row.standard_currency.upper() == "USD" else money(dl.reconciled_usd_amount)
            adj_u = money(adj_u + money(ru - lu))
        row.reconciled_standard_total = money(rec_std + adj_s)
        row.adjustment_standard_snapshot = adj_s
        row.reconciled_usd_total = money(rec_usd + adj_u)
        row.adjustment_usd_snapshot = adj_u

    now_ts = _now()
    row.status = "finalized"
    row.finalized_at = now_ts
    row.finalized_by = _actor_name(user)
    row.status_remarks = remarks[:500]
    row.revision += 1
    row.updated_by = _actor_name(user)
    row.updated_at = now_ts

    _add_event(
        db,
        rec=row,
        action="finalize",
        previous_total=row.reconciled_standard_total,
        new_total=row.reconciled_standard_total,
        remarks=remarks or "Finalized.",
        user=user,
    )
    audit.record(
        db,
        organization_id=org_id,
        action="finalize",
        entity_type="cost_reconciliation",
        actor=user,
        entity_id=row.id,
        entity_label=row.reconciliation_code,
        summary=f"Finalized {row.reconciliation_code} ({row.item_code_snapshot}): {row.reconciled_standard_total} {row.standard_currency}. {remarks}",
        request=request,
    )
    if auto_commit:
        db.commit()
        db.refresh(row)
    return _serialize_reconciliation(row, recorded_lines, include_events=True)


def reopen_entry(
    db: Session,
    user: User,
    entry_id: str,
    *,
    remarks: str,
    expected_revision: int | None = None,
    request: Request | None = None,
) -> CostReconciliationOut:
    org_id = user.organization_id
    row = db.scalar(
        select(CostReconciliation).where(
            CostReconciliation.organization_id == org_id,
            CostReconciliation.id == entry_id,
            CostReconciliation.is_deleted.is_(False),
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Cost reconciliation record not found.")
    if row.status != "finalized":
        raise HTTPException(status_code=409, detail=f"{row.reconciliation_code} is already in Draft.")
    if expected_revision is not None and row.revision != expected_revision:
        raise HTTPException(status_code=409, detail=f"{row.reconciliation_code} revision mismatch.")

    well, _rig, _afe, scope = _resolve_afe_and_well(db, org_id, row.well_id, row.afe_id)
    blocker = well_lifecycle.reconciliation_blocker(well, scope, "reopening a cost reconciliation")
    if blocker:
        raise HTTPException(status_code=409, detail=blocker)

    row.status = "draft"
    row.status_remarks = remarks[:500]
    row.revision += 1
    row.updated_by = _actor_name(user)
    row.updated_at = _now()

    _add_event(
        db,
        rec=row,
        action="reopen",
        previous_total=row.reconciled_standard_total,
        new_total=row.reconciled_standard_total,
        remarks=remarks,
        user=user,
    )
    audit.record(
        db,
        organization_id=org_id,
        action="reopen",
        entity_type="cost_reconciliation",
        actor=user,
        entity_id=row.id,
        entity_label=row.reconciliation_code,
        summary=f"Reopened {row.reconciliation_code} ({row.item_code_snapshot}). Reason: {remarks}",
        request=request,
    )
    db.commit()
    db.refresh(row)
    recorded_lines = _load_recorded_lines(db, org_id, afe_ids=[row.afe_id], include_draft=True)
    return _serialize_reconciliation(row, recorded_lines, include_events=True)


def bulk_finalize(
    db: Session,
    user: User,
    ids: list[str],
    *,
    remarks: str = "",
    request: Request | None = None,
) -> CostReconciliationBulkResult:
    unique_ids = list(dict.fromkeys(ids))
    for eid in unique_ids:
        finalize_entry(db, user, eid, remarks=remarks, request=request, auto_commit=False)
    db.commit()
    return CostReconciliationBulkResult(processed=len(unique_ids), ids=unique_ids)


def soft_delete_entry(
    db: Session,
    user: User,
    entry_id: str,
    *,
    request: Request | None = None,
    auto_commit: bool = True,
) -> None:
    org_id = user.organization_id
    row = db.scalar(
        select(CostReconciliation).where(
            CostReconciliation.organization_id == org_id,
            CostReconciliation.id == entry_id,
            CostReconciliation.is_deleted.is_(False),
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Cost reconciliation record not found.")
    if row.status == "finalized":
        raise HTTPException(
            status_code=409,
            detail=f"{row.reconciliation_code} is Finalized. Reopen it before moving to Deleted Entries.",
        )
    well = db.scalar(select(Well).where(Well.organization_id == org_id, Well.id == row.well_id))
    if well and well.scope_value(row.scope, "status") == "completed":
        raise HTTPException(
            status_code=409,
            detail=well_lifecycle.reconciliation_blocker(well, row.scope, "deleting a cost reconciliation"),
        )
    row.is_deleted = True
    row.deleted_at = _now()
    row.revision += 1
    row.updated_by = _actor_name(user)
    row.updated_at = _now()
    _add_event(
        db,
        rec=row,
        action="delete",
        previous_total=row.reconciled_standard_total,
        new_total=row.recorded_standard_snapshot,
        remarks="Moved to Deleted Entries.",
        user=user,
    )
    audit.record(
        db,
        organization_id=org_id,
        action="delete",
        entity_type="cost_reconciliation",
        actor=user,
        entity_id=row.id,
        entity_label=row.reconciliation_code,
        summary=f"Soft-deleted {row.reconciliation_code} ({row.item_code_snapshot}).",
        request=request,
    )
    if auto_commit:
        db.commit()


def bulk_soft_delete(
    db: Session, user: User, ids: list[str], *, request: Request | None = None
) -> CostReconciliationBulkResult:
    unique_ids = list(dict.fromkeys(ids))
    for eid in unique_ids:
        soft_delete_entry(db, user, eid, request=request, auto_commit=False)
    db.commit()
    return CostReconciliationBulkResult(processed=len(unique_ids), ids=unique_ids)


def restore_entry(
    db: Session,
    user: User,
    entry_id: str,
    *,
    request: Request | None = None,
    auto_commit: bool = True,
) -> CostReconciliationOut:
    org_id = user.organization_id
    row = db.scalar(
        select(CostReconciliation).where(
            CostReconciliation.organization_id == org_id,
            CostReconciliation.id == entry_id,
            CostReconciliation.is_deleted.is_(True),
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Deleted cost reconciliation record not found.")
    well = db.scalar(select(Well).where(Well.organization_id == org_id, Well.id == row.well_id))
    if well:
        blocker = well_lifecycle.reconciliation_blocker(well, row.scope, "restoring a cost reconciliation")
        if blocker:
            raise HTTPException(status_code=409, detail=blocker)
    conflict = _check_overlaps(db, org_id, row.afe_id, _model_to_target(row), exclude_id=row.id)
    if conflict:
        raise HTTPException(status_code=409, detail=f"Cannot restore {row.reconciliation_code}: {conflict}")

    if row.item_kind == "mud_section":
        db.execute(select(Afe.id).where(Afe.organization_id == org_id, Afe.id == row.afe_id).with_for_update())
        sources = select(MudSettlementSource.line_id).where(MudSettlementSource.reconciliation_id == row.id)
        if db.scalar(select(MudSettlementSource.line_id)
                     .join(CostReconciliation, CostReconciliation.id == MudSettlementSource.reconciliation_id)
                     .where(CostReconciliation.organization_id == org_id, CostReconciliation.is_deleted.is_(False),
                            MudSettlementSource.line_id.in_(sources)).limit(1)):
            raise HTTPException(status_code=409, detail="Another mud agreement already covers these lines.")
    row.is_deleted = False
    row.deleted_at = None
    row.status = "draft"
    row.revision += 1
    row.updated_by = _actor_name(user)
    row.updated_at = _now()
    _flush(db, operation="restoring cost reconciliation")
    _add_event(
        db,
        rec=row,
        action="restore",
        previous_total=row.recorded_standard_snapshot,
        new_total=row.reconciled_standard_total,
        remarks="Restored from Deleted Entries as Draft.",
        user=user,
    )
    audit.record(
        db,
        organization_id=org_id,
        action="restore",
        entity_type="cost_reconciliation",
        actor=user,
        entity_id=row.id,
        entity_label=row.reconciliation_code,
        summary=f"Restored {row.reconciliation_code} ({row.item_code_snapshot}) as Draft.",
        request=request,
    )
    if auto_commit:
        db.commit()
        db.refresh(row)
    recorded_lines = _load_recorded_lines(db, org_id, afe_ids=[row.afe_id], include_draft=True)
    return _serialize_reconciliation(row, recorded_lines, include_events=True)


def bulk_restore(
    db: Session, user: User, ids: list[str], *, request: Request | None = None
) -> CostReconciliationBulkResult:
    unique_ids = list(dict.fromkeys(ids))
    for eid in unique_ids:
        restore_entry(db, user, eid, request=request, auto_commit=False)
    db.commit()
    return CostReconciliationBulkResult(processed=len(unique_ids), ids=unique_ids)


def permanent_delete_entry(
    db: Session,
    user: User,
    entry_id: str,
    *,
    request: Request | None = None,
    auto_commit: bool = True,
) -> None:
    org_id = user.organization_id
    row = db.scalar(
        select(CostReconciliation).where(
            CostReconciliation.organization_id == org_id,
            CostReconciliation.id == entry_id,
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Cost reconciliation record not found.")
    if not row.is_deleted:
        raise HTTPException(
            status_code=409,
            detail=f"Move {row.reconciliation_code} to Deleted Entries before permanently deleting it.",
        )
    code = row.reconciliation_code
    item_code = row.item_code_snapshot
    db.delete(row)
    _flush(db, operation="permanently deleting cost reconciliation")
    audit.record(
        db,
        organization_id=org_id,
        action="permanent_delete",
        entity_type="cost_reconciliation",
        actor=user,
        entity_id=entry_id,
        entity_label=code,
        summary=f"Permanently deleted {code} ({item_code}).",
        request=request,
    )
    if auto_commit:
        db.commit()


def bulk_permanent_delete(
    db: Session, user: User, ids: list[str], *, request: Request | None = None
) -> CostReconciliationBulkResult:
    unique_ids = list(dict.fromkeys(ids))
    for eid in unique_ids:
        permanent_delete_entry(db, user, eid, request=request, auto_commit=False)
    db.commit()
    return CostReconciliationBulkResult(processed=len(unique_ids), ids=unique_ids)


# ── Bulk Import & Export Audit ──────────────────────────────────────────────


def import_rows(
    db: Session,
    user: User,
    payload: CostReconciliationImportRequest,
    *,
    can_finalize: bool = False,
    request: Request | None = None,
) -> CostReconciliationImportResponse:
    """Atomic bulk import supporting both lump-sum rows and grouped date-wise rows."""
    org_id = user.organization_id
    if payload.finalize and not can_finalize:
        raise HTTPException(
            status_code=403,
            detail="Permission denied. Importing directly as finalized requires daily-cost:reconcile-finalize.",
        )

    errors: list[CostReconciliationImportError] = []
    wells_by_code = {
        w.well_code.strip().upper(): w
        for w in db.scalars(
            select(Well).where(Well.organization_id == org_id, Well.is_deleted.is_(False))
        ).all()
    }
    afes_by_key = {
        (a.well_id, a.afe_code.strip().upper()): a
        for a in db.scalars(
            select(Afe).where(Afe.organization_id == org_id, Afe.is_deleted.is_(False))
        ).all()
    }
    services_by_code = {
        s.service_code.strip().upper(): s
        for s in db.scalars(
            select(Service).where(Service.organization_id == org_id, Service.is_deleted.is_(False))
        ).all()
    }
    hsec_by_code = {
        h.section_code.strip().upper(): h
        for h in db.scalars(
            select(HoleSection).where(HoleSection.organization_id == org_id, HoleSection.is_deleted.is_(False))
        ).all()
    }
    usec_by_key = {
        (u.well_id, u.scope, u.section_code_snapshot.strip().upper()): u
        for u in db.scalars(
            select(DailyCostUnplannedSection).where(
                DailyCostUnplannedSection.organization_id == org_id,
                DailyCostUnplannedSection.is_deleted.is_(False),
            )
        ).all()
    }
    consumables_by_key: dict[tuple[str, str], tuple[str, str]] = {}
    for ca in db.scalars(select(CementAdditive).where(CementAdditive.organization_id == org_id, CementAdditive.is_deleted.is_(False))).all():
        consumables_by_key[("Cement Additives", ca.additive_code.strip().upper())] = ("cement_additive", ca.id)
    for ft in db.scalars(select(FuelType).where(FuelType.organization_id == org_id, FuelType.is_deleted.is_(False))).all():
        consumables_by_key[("Fuel", ft.fuel_code.strip().upper())] = ("fuel", ft.id)
    for bit in db.scalars(select(DrillBit).where(DrillBit.organization_id == org_id, DrillBit.is_deleted.is_(False))).all():
        consumables_by_key[("Drill Bits", bit.bit_code.strip().upper())] = ("drill_bit", bit.id)

    valid_stages = {v for v, _, _ in INVOICE_STAGE_OPTIONS}

    # Group parsed rows by (well_id, afe_id, target_signature) so multi-date rows assemble cleanly
    grouped: dict[tuple[str, str, str], list[tuple[int, dict[str, Any]]]] = defaultdict(list)

    for idx, r in enumerate(payload.rows, start=1):
        well = wells_by_code.get(r.well_code.upper())
        if not well:
            errors.append(CostReconciliationImportError(row=idx, field="well_code", message=f"Well '{r.well_code}' not found."))
            continue
        afe = afes_by_key.get((well.id, r.afe_code.upper()))
        if not afe:
            errors.append(CostReconciliationImportError(row=idx, field="afe_code", message=f"AFE '{r.afe_code}' not found on well '{r.well_code}'."))
            continue
        scope = (afe.configuration_scope or "drilling").lower()
        blocker = well_lifecycle.reconciliation_blocker(well, scope, "importing reconciliations")
        if blocker:
            errors.append(CostReconciliationImportError(row=idx, field="well_code", message=blocker))
            continue

        cg_raw = r.cost_group.strip().lower()
        if cg_raw in ("service", "services"):
            cost_group = "Services"
        elif cg_raw in ("consumable", "consumables"):
            cost_group = "Consumables"
        else:
            errors.append(CostReconciliationImportError(row=idx, field="cost_group", message="cost_group must be 'Services' or 'Consumables'."))
            continue

        if is_mud_chemical_target(r.consumable_category, r.target_kind):
            errors.append(CostReconciliationImportError(row=idx, field="consumable_category", message=MUD_EXCLUSION_MESSAGE))
            continue

        mode = r.reconciliation_mode.strip().lower().replace("-", "_").replace(" ", "_")
        if mode not in ALLOWED_MODES:
            errors.append(CostReconciliationImportError(row=idx, field="reconciliation_mode", message="Mode must be 'lump_sum' or 'date_wise'."))
            continue
        if mode == "date_wise" and r.cost_date is None:
            errors.append(CostReconciliationImportError(row=idx, field="cost_date", message="cost_date is required for date_wise rows."))
            continue

        alloc = (r.allocation_method or "proportional").strip().lower()
        if alloc not in ALLOWED_ALLOCATION_METHODS:
            errors.append(CostReconciliationImportError(row=idx, field="allocation_method", message="allocation_method must be 'proportional' or 'planned_only'."))
            continue

        stage = (r.invoice_stage or "actual_invoice").strip().lower()
        if stage not in valid_stages:
            errors.append(CostReconciliationImportError(row=idx, field="invoice_stage", message=f"Unknown invoice_stage '{r.invoice_stage}'."))
            continue

        unplanned_section_id: str | None = None
        hole_section_id: str | None = None
        if r.unplanned_section_code and r.hole_section_code:
            errors.append(CostReconciliationImportError(row=idx, field="unplanned_section_code", message="Specify either unplanned_section_code or hole_section_code, not both."))
            continue
        if r.unplanned_section_code:
            usec = usec_by_key.get((well.id, scope, r.unplanned_section_code.upper()))
            if not usec:
                errors.append(CostReconciliationImportError(row=idx, field="unplanned_section_code", message=f"Unplanned section '{r.unplanned_section_code}' not found for {well.well_code} ({scope})."))
                continue
            unplanned_section_id = usec.id
        elif r.hole_section_code:
            hsec = hsec_by_code.get(r.hole_section_code.upper())
            if not hsec:
                errors.append(CostReconciliationImportError(row=idx, field="hole_section_code", message=f"Hole section '{r.hole_section_code}' not found."))
                continue
            hole_section_id = hsec.id

        service_id = None
        item_kind = ""
        item_id = None
        cat = ""
        if cost_group == "Services":
            target_kind = "service"
            svc = services_by_code.get(r.item_code.upper())
            if not svc:
                errors.append(CostReconciliationImportError(row=idx, field="item_code", message=f"Service code '{r.item_code}' not found."))
                continue
            service_id = svc.id
        else:
            cat_map = {c.lower(): c for c in ALLOWED_CONSUMABLE_CATEGORIES}
            cat = cat_map.get(r.consumable_category.strip().lower(), "")
            if not cat:
                errors.append(CostReconciliationImportError(row=idx, field="consumable_category", message="consumable_category must be 'Cement Additives', 'Fuel', or 'Drill Bits'. For mud, select a submitted section in Cost Reconciliation."))
                continue
            tk = r.target_kind.strip().lower()
            if tk == "consumable_category" or (not tk and not r.item_code):
                target_kind = "consumable_category"
                item_kind = CATEGORY_TO_ITEM_KIND[cat]
            else:
                target_kind = "consumable_item"
                found = consumables_by_key.get((cat, r.item_code.upper()))
                if not found:
                    errors.append(CostReconciliationImportError(row=idx, field="item_code", message=f"{cat} item code '{r.item_code}' not found."))
                    continue
                item_kind, item_id = found

        std_cur, _, _, _ = _afe_currency_and_usd_fx(db, org_id, afe)
        sig = build_target_signature(
            cost_group=cost_group,
            target_kind=target_kind,
            service_id=service_id,
            consumable_category=cat,
            item_kind=item_kind,
            item_id=item_id,
            unplanned_section_id=unplanned_section_id,
            hole_section_id=hole_section_id,
            charge_category=r.charge_category,
        )
        grouped[(well.id, afe.id, sig)].append(
            (
                idx,
                {
                    "row": r,
                    "well": well,
                    "afe": afe,
                    "cost_group": cost_group,
                    "target_kind": target_kind,
                    "service_id": service_id,
                    "consumable_category": cat,
                    "item_kind": item_kind,
                    "item_id": item_id,
                    "unplanned_section_id": unplanned_section_id,
                    "hole_section_id": hole_section_id,
                    "mode": mode,
                    "alloc": alloc,
                    "stage": stage,
                    "input_currency": (r.input_currency or std_cur).upper(),
                },
            )
        )

    if errors:
        return CostReconciliationImportResponse(errors=errors)

    # Second pass: verify each target group has consistent mode & no lump-sum duplicates
    for (_, _, _), items in grouped.items():
        modes = {item["mode"] for _, item in items}
        if len(modes) > 1:
            row_num = items[0][0]
            errors.append(
                CostReconciliationImportError(
                    row=row_num,
                    field="reconciliation_mode",
                    message="Cannot mix lump_sum and date_wise rows for the same service/consumable in one import.",
                )
            )
        elif next(iter(modes)) == "lump_sum" and len(items) > 1:
            row_num = items[1][0]
            errors.append(
                CostReconciliationImportError(
                    row=row_num,
                    field="item_code",
                    message="Duplicate lump_sum row for the same target and AFE in import file.",
                )
            )

    if errors:
        return CostReconciliationImportResponse(errors=errors)

    created = 0
    date_lines_total = 0
    try:
        for (wid, aid, _sig), items in grouped.items():
            first_row_num, first = items[0]
            fr = first["row"]
            mode = first["mode"]
            if mode == "lump_sum":
                create_payload = CostReconciliationCreate(
                    well_id=wid,
                    afe_id=aid,
                    cost_group=first["cost_group"],
                    target_kind=first["target_kind"],
                    service_id=first["service_id"],
                    consumable_category=first["consumable_category"],
                    item_kind=first["item_kind"],
                    item_id=first["item_id"],
                    unplanned_section_id=first["unplanned_section_id"],
                    hole_section_id=first["hole_section_id"],
                    charge_category=fr.charge_category,
                    reconciliation_mode="lump_sum",
                    allocation_method=first["alloc"],
                    effective_date=fr.effective_date,
                    input_currency=first["input_currency"],
                    exchange_rate=fr.exchange_rate,
                    usd_exchange_rate=fr.usd_exchange_rate,
                    lump_sum_native_amount=fr.reconciled_amount,
                    invoice_stage=first["stage"],
                    proforma_reference=fr.proforma_reference,
                    proforma_amount=fr.proforma_amount,
                    invoice_number=fr.invoice_number,
                    invoice_date=fr.invoice_date,
                    remarks=fr.remarks,
                    finalize=payload.finalize,
                )
            else:
                dls = [
                    CostReconciliationDateLineIn(
                        cost_date=it["row"].cost_date,
                        input_currency=it["input_currency"],
                        exchange_rate=it["row"].exchange_rate,
                        usd_exchange_rate=it["row"].usd_exchange_rate,
                        reconciled_native_amount=it["row"].reconciled_amount,
                        invoice_stage=it["stage"],
                        invoice_number=it["row"].invoice_number,
                        invoice_date=it["row"].invoice_date,
                        remarks=it["row"].remarks,
                    )
                    for _, it in items
                ]
                date_lines_total += len(dls)
                create_payload = CostReconciliationCreate(
                    well_id=wid,
                    afe_id=aid,
                    cost_group=first["cost_group"],
                    target_kind=first["target_kind"],
                    service_id=first["service_id"],
                    consumable_category=first["consumable_category"],
                    item_kind=first["item_kind"],
                    item_id=first["item_id"],
                    unplanned_section_id=first["unplanned_section_id"],
                    hole_section_id=first["hole_section_id"],
                    charge_category=fr.charge_category,
                    reconciliation_mode="date_wise",
                    allocation_method=first["alloc"],
                    effective_date=fr.effective_date,
                    input_currency=first["input_currency"],
                    exchange_rate=fr.exchange_rate,
                    usd_exchange_rate=fr.usd_exchange_rate,
                    date_lines=dls,
                    invoice_stage=first["stage"],
                    proforma_reference=fr.proforma_reference,
                    proforma_amount=fr.proforma_amount,
                    invoice_number=fr.invoice_number,
                    invoice_date=fr.invoice_date,
                    remarks=fr.remarks,
                    finalize=payload.finalize,
                )
            try:
                create_entry(
                    db,
                    user,
                    create_payload,
                    can_finalize=can_finalize,
                    can_read_invoices=False,
                    request=request,
                    action_label="import",
                    auto_commit=False,
                )
                created += 1
            except HTTPException as exc:
                errors.append(CostReconciliationImportError(row=first_row_num, message=str(exc.detail)))
        if errors:
            db.rollback()
            return CostReconciliationImportResponse(errors=errors)

        audit.record(
            db,
            organization_id=org_id,
            action="import",
            entity_type="cost_reconciliation_import",
            actor=user,
            entity_label=f"{len(payload.rows)} rows",
            summary=f"Imported {created} cost reconciliation record(s) from {len(payload.rows)} spreadsheet row(s).",
            request=request,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return CostReconciliationImportResponse(
        imported=len(payload.rows),
        created_records=created,
        updated_records=0,
        date_lines_imported=date_lines_total,
        errors=[],
    )


def record_export_audit(
    db: Session,
    user: User,
    payload: CostReconciliationExportAudit,
    *,
    request: Request | None = None,
) -> None:
    audit.record(
        db,
        organization_id=user.organization_id,
        action="export",
        entity_type="cost_reconciliation_export",
        actor=user,
        entity_id=payload.well_id or payload.afe_id,
        entity_label=f"{payload.view}.{payload.format}",
        summary=payload.summary or f"Exported {payload.row_count} row(s) from cost reconciliation ({payload.view}) as {payload.format.upper()}.",
        request=request,
    )
    db.commit()
