"""Pure, deterministic domain arithmetic for Services & Consumables Cost Reconciliation.

Zero SQLAlchemy, zero FastAPI, zero clock reads, standard-library only (plus
shared ``app.core.precision`` constants). Every monetary value and rate uses
``Decimal`` quantized with ``ROUND_HALF_UP`` to ``DECIMAL_PLACES`` (3).

Mud settlement deltas use the technical section amount as their base.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from typing import Iterable, Sequence

from app.core.precision import DECIMAL_PLACES, DECIMAL_QUANT

ZERO = Decimal("0.000")
ONE = Decimal("1.000")
_UNIT_SCALE = Decimal(10) ** DECIMAL_PLACES

ALLOWED_COST_GROUPS: frozenset[str] = frozenset({"Services", "Consumables"})
ALLOWED_TARGET_KINDS: frozenset[str] = frozenset({"service", "consumable_item", "consumable_category"})
ALLOWED_CONSUMABLE_CATEGORIES: frozenset[str] = frozenset({"Cement Additives", "Fuel", "Drill Bits"})
ALLOWED_ITEM_KINDS: frozenset[str] = frozenset({"cement_additive", "fuel", "drill_bit"})
EXCLUDED_MUD_CATEGORY = "Mud Chemicals"
EXCLUDED_MUD_ITEM_KIND = "mud_chemical"
ALLOWED_MODES: frozenset[str] = frozenset({"lump_sum", "date_wise"})
ALLOWED_ALLOCATION_METHODS: frozenset[str] = frozenset({"proportional", "planned_only"})

CATEGORY_TO_ITEM_KIND: dict[str, str] = {
    "Cement Additives": "cement_additive",
    "Fuel": "fuel",
    "Drill Bits": "drill_bit",
}
ITEM_KIND_TO_CATEGORY: dict[str, str] = {v: k for k, v in CATEGORY_TO_ITEM_KIND.items()}


def money(value: Decimal | int | float | str | None) -> Decimal:
    """Quantize a monetary figure to ``DECIMAL_PLACES`` (3) with ``ROUND_HALF_UP``."""
    if value is None:
        return ZERO
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    out = dec.quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)
    return ZERO if out == 0 else out


def convert_amount(native_amount: Decimal, rate: Decimal) -> Decimal:
    """Convert ``native_amount`` using ``rate`` (1 native = ``rate`` target)."""
    if rate <= 0:
        raise ValueError("Exchange rate must be greater than zero.")
    return money(native_amount * rate)


def is_mud_chemical_target(consumable_category: str | None, item_kind: str | None = None) -> bool:
    """True when the target refers to Mud Chemicals."""
    cat = (consumable_category or "").strip().lower()
    kind = (item_kind or "").strip().lower()
    return cat in {"mud chemicals", "mud chemical", "mud"} or kind in {"mud_chemical", "mud_chemicals"}


def build_target_signature(
    *,
    cost_group: str,
    target_kind: str,
    service_id: str | None = None,
    consumable_category: str = "",
    item_kind: str = "",
    item_id: str | None = None,
    unplanned_section_id: str | None = None,
    hole_section_id: str | None = None,
    charge_category: str = "",
) -> str:
    """Canonical composite key uniquely identifying one reconcilable target on an AFE."""
    us = (unplanned_section_id or "").strip()
    hs = (hole_section_id or "").strip()
    if cost_group == "Services" and target_kind == "service":
        sid = (service_id or "").strip()
        cc = (charge_category or "").strip().lower()
        return f"svc:{sid}|us:{us}|hs:{hs}|cc:{cc}"
    cat = (consumable_category or "").strip()
    if cost_group == "Consumables" and target_kind == "consumable_item":
        ik = (item_kind or CATEGORY_TO_ITEM_KIND.get(cat, "")).strip()
        iid = (item_id or "").strip()
        return f"ci:{cat}|ik:{ik}|id:{iid}|us:{us}|hs:{hs}"
    if cost_group == "Consumables" and target_kind == "consumable_category":
        return f"ccat:{cat}|us:{us}|hs:{hs}"
    raise ValueError(f"Invalid reconciliation target shape: cost_group={cost_group!r}, target_kind={target_kind!r}")


def build_source_line_key(
    source_line_id: str | None,
    source_rate_item_id: str | None = None,
) -> str:
    """NULL-safe uniqueness key for ``cost_reconciliation_date_lines``."""
    lid = (source_line_id or "").strip()
    rid = (source_rate_item_id or "").strip()
    if not lid:
        return ""
    return f"{lid}:{rid}" if rid else lid


def default_budget_key(
    *,
    cost_group: str,
    target_kind: str,
    service_id: str | None = None,
    consumable_category: str = "",
    item_kind: str = "",
    item_id: str | None = None,
    unplanned_section_id: str | None = None,
    explicit_budget_key: str = "",
) -> str:
    """Fallback ``budget_key`` for zero-line (invoice-only) adjustment facts."""
    cleaned = (explicit_budget_key or "").strip()
    if cleaned:
        return cleaned
    us = (unplanned_section_id or "").strip()
    if cost_group == "Services":
        suffix = f"service:{(service_id or '').strip()}"
        return f"unplanned:section:{us}:{suffix}" if us else f"unplanned:{suffix}"
    if target_kind == "consumable_item" and item_id:
        ik = (item_kind or CATEGORY_TO_ITEM_KIND.get(consumable_category, "consumable")).strip()
        suffix = f"{ik}:{item_id.strip()}"
        return f"unplanned:section:{us}:{suffix}" if us else f"unplanned:{suffix}"
    cat = (consumable_category or "").strip()
    suffix = f"consumable_category:{cat}"
    return f"unplanned:section:{us}:{suffix}" if us else f"unplanned:{suffix}"


@dataclass(frozen=True)
class TargetSpec:
    cost_group: str
    target_kind: str
    service_id: str = ""
    consumable_category: str = ""
    item_kind: str = ""
    item_id: str = ""
    unplanned_section_id: str = ""
    hole_section_id: str = ""
    charge_category: str = ""
    target_budget_key: str = ""
    label: str = ""
    code: str = ""

    @property
    def signature(self) -> str:
        return build_target_signature(
            cost_group=self.cost_group,
            target_kind=self.target_kind,
            service_id=self.service_id or None,
            consumable_category=self.consumable_category,
            item_kind=self.item_kind,
            item_id=self.item_id or None,
            unplanned_section_id=self.unplanned_section_id or None,
            hole_section_id=self.hole_section_id or None,
            charge_category=self.charge_category,
        )


def _axis_overlaps(left: str, right: str) -> bool:
    a = (left or "").strip().lower()
    b = (right or "").strip().lower()
    return a == "" or b == "" or a == b


def targets_overlap(candidate: TargetSpec, existing: TargetSpec) -> str | None:
    """Return a human-readable conflict reason if two targets on the same AFE overlap.

    Returns ``None`` when they are disjoint (including planned vs unplanned
    section buckets of the same service or consumable).
    """
    if candidate.cost_group != existing.cost_group:
        return None
    if (candidate.unplanned_section_id or "") != (existing.unplanned_section_id or ""):
        return None

    ref = existing.code or existing.label or "an existing reconciliation"

    if candidate.cost_group == "Services":
        if (candidate.service_id or "") != (existing.service_id or ""):
            return None
        if candidate.signature == existing.signature:
            return (
                f"A reconciliation already exists for this exact service scope ({ref}). "
                "Edit that record instead of creating a duplicate."
            )
        if _axis_overlaps(candidate.hole_section_id, existing.hole_section_id) and _axis_overlaps(
            candidate.charge_category, existing.charge_category
        ):
            return (
                f"This service reconciliation overlaps with {ref} on the same AFE and section bucket. "
                "You cannot mix a whole-service reconciliation with a narrower section or charge-category "
                "reconciliation for the same service."
            )
        return None

    # Consumables
    if (candidate.consumable_category or "") != (existing.consumable_category or ""):
        return None
    if not _axis_overlaps(candidate.hole_section_id, existing.hole_section_id):
        return None
    if candidate.signature == existing.signature:
        return (
            f"A reconciliation already exists for this exact consumable scope ({ref}). "
            "Edit that record instead of creating a duplicate."
        )
    if candidate.target_kind == "consumable_category" or existing.target_kind == "consumable_category":
        return (
            f"Cannot mix a {candidate.consumable_category} category-level reconciliation with an "
            f"item-level reconciliation in the same AFE/section bucket (conflicts with {ref})."
        )
    if (candidate.item_id or "") == (existing.item_id or ""):
        return (
            f"This consumable item reconciliation overlaps with {ref} on the same AFE and section bucket."
        )
    return None


def allocate_largest_remainder(
    total: Decimal,
    weights: Sequence[Decimal],
    *,
    places: int = DECIMAL_PLACES,
) -> list[Decimal]:
    """Split ``total`` across ``weights`` at ``places`` decimal digits with zero rounding drift.

    Guarantees ``sum(result) == money(total)`` for positive, negative, and zero totals.
    Deterministic tie-break: largest fractional remainder, then largest weight, then lowest index.
    """
    n = len(weights)
    if n == 0:
        return []
    quant = Decimal(10) ** (-places)
    scale = Decimal(10) ** places
    q_total = (total if isinstance(total, Decimal) else Decimal(str(total))).quantize(
        quant, rounding=ROUND_HALF_UP
    )
    if q_total == 0:
        return [Decimal(0).quantize(quant) for _ in range(n)]

    sign = -1 if q_total < 0 else 1
    total_units = int(abs(q_total) * scale)
    clean_weights = [max(Decimal(0), w if isinstance(w, Decimal) else Decimal(str(w))) for w in weights]
    weight_sum = sum(clean_weights, Decimal(0))

    if weight_sum <= 0:
        out = [Decimal(0).quantize(quant) for _ in range(n)]
        out[0] = q_total
        return out

    floors: list[int] = []
    remainders: list[tuple[Decimal, Decimal, int]] = []
    used_units = 0
    for idx, w in enumerate(clean_weights):
        exact = (Decimal(total_units) * w) / weight_sum
        floored = int(exact.to_integral_value(rounding=ROUND_FLOOR))
        floors.append(floored)
        used_units += floored
        remainders.append((exact - Decimal(floored), w, -idx))

    leftover = total_units - used_units
    if leftover > 0:
        order = sorted(range(n), key=lambda i: remainders[i], reverse=True)
        for i in order[:leftover]:
            floors[i] += 1

    return [
        (Decimal(sign * units) / scale).quantize(quant, rounding=ROUND_HALF_UP)
        if units != 0
        else Decimal(0).quantize(quant)
        for units in floors
    ]


@dataclass(frozen=True)
class RecordedLineFact:
    """Minimal read-only projection of one recorded daily service/rate-item or consumable line."""

    entry_id: str
    well_id: str
    afe_id: str
    scope: str
    cost_date: date
    entry_status: str
    standard_currency: str
    cost_group: str  # 'Services' | 'Consumables'
    line_id: str
    raw_mud_amount: Decimal | None = None
    section_instance_id: str = ""
    path_id: str = ""
    usd_fx: Decimal = Decimal("1")
    rate_item_id: str = ""
    service_id: str = ""
    consumable_category: str = ""
    item_kind: str = ""
    item_id: str = ""
    item_code: str = ""
    item_name: str = ""
    service_group: str = ""
    uom: str = ""
    budget_key: str = ""
    unplanned_section_id: str = ""
    hole_section_id: str = ""
    section_code: str = ""
    section_name: str = ""
    phase_id: str = ""
    phase_code: str = ""
    phase_name: str = ""
    activity_id: str = ""
    activity_code: str = ""
    activity_name: str = ""
    sub_activity_id: str = ""
    sub_activity_code: str = ""
    sub_activity_name: str = ""
    classification: str = "Planned"
    vendor_id: str = ""
    vendor_code: str = ""
    vendor_name: str = ""
    party_name: str = ""
    charging_basis: str = ""
    charge_category: str = ""
    standard_amount: Decimal = ZERO
    usd_amount: Decimal = ZERO


@dataclass(frozen=True)
class DateLineSpec:
    cost_date: date
    reconciled_standard_amount: Decimal
    reconciled_usd_amount: Decimal
    recorded_standard_snapshot: Decimal = ZERO
    source_line_id: str = ""
    source_rate_item_id: str = ""
    hole_section_id: str = ""
    phase_id: str = ""
    activity_id: str = ""
    classification_snapshot: str = ""
    charge_category_snapshot: str = ""
    invoice_number: str = ""
    invoice_stage: str = ""
    remarks: str = ""


@dataclass(frozen=True)
class ReconciliationRecordSpec:
    id: str
    reconciliation_code: str
    well_id: str
    afe_id: str
    scope: str
    status: str  # 'draft' | 'finalized'
    mode: str  # 'lump_sum' | 'date_wise'
    allocation_method: str  # 'proportional' | 'planned_only'
    effective_date: date
    standard_currency: str
    usd_exchange_rate: Decimal
    target: TargetSpec
    is_afe_planned: bool = True
    is_unplanned_section: bool = False
    is_invoice_only: bool = False
    item_code: str = ""
    item_name: str = ""
    service_group: str = ""
    section_code: str = ""
    section_name: str = ""
    uom: str = ""
    vendor_id: str = ""
    vendor_code: str = ""
    vendor_name: str = ""
    recorded_standard_snapshot: Decimal = ZERO
    lump_sum_standard_amount: Decimal = ZERO
    lump_sum_usd_amount: Decimal = ZERO
    invoice_stage: str = "actual_invoice"
    proforma_reference: str = ""
    invoice_number: str = ""
    invoice_date: date | None = None
    remarks: str = ""
    date_lines: tuple[DateLineSpec, ...] = ()


@dataclass(frozen=True)
class AdjustmentFact:
    """One signed monetary delta generated by a reconciliation rule.

    Adding ``delta_standard`` / ``delta_usd`` to recorded daily lines yields
    reconciled figures across every breakdown (budget key, day, section, phase,
    activity, sub-activity, classification, vendor, cost group, AFE, well).
    """

    reconciliation_id: str
    reconciliation_code: str
    mode: str
    status: str
    well_id: str
    afe_id: str
    scope: str
    cost_date: date
    standard_currency: str
    cost_group: str
    consumable_category: str
    service_id: str
    item_kind: str
    item_id: str
    item_code: str
    item_name: str
    service_group: str
    uom: str
    budget_key: str
    is_unplanned_section: bool
    unplanned_section_id: str
    is_afe_planned: bool
    hole_section_id: str
    section_code: str
    section_name: str
    phase_id: str
    phase_code: str
    phase_name: str
    activity_id: str
    activity_code: str
    activity_name: str
    sub_activity_id: str
    sub_activity_code: str
    sub_activity_name: str
    classification: str
    vendor_id: str
    vendor_code: str
    vendor_name: str
    party_name: str
    charging_basis: str
    charge_category: str
    delta_standard: Decimal
    delta_usd: Decimal
    is_lump_sum: bool
    source_line_id: str = ""
    source_rate_item_id: str = ""


@dataclass(frozen=True)
class ResolvedRecordSummary:
    reconciliation_id: str
    reconciliation_code: str
    well_id: str
    afe_id: str
    scope: str
    cost_group: str
    target_kind: str
    target_signature: str
    mode: str
    status: str
    effective_date: date
    standard_currency: str
    item_code: str
    item_name: str
    consumable_category: str
    service_group: str
    section_label: str
    is_afe_planned: bool
    is_unplanned_section: bool
    is_invoice_only: bool
    invoice_stage: str
    invoice_number: str
    proforma_reference: str
    remarks: str
    recorded_full_standard: Decimal
    reconciled_full_standard: Decimal
    adjustment_full_standard: Decimal
    recorded_window_standard: Decimal
    adjustment_window_standard: Decimal
    reconciled_window_standard: Decimal
    adjustment_window_usd: Decimal
    recorded_standard_snapshot: Decimal
    recorded_changed: bool
    recorded_drift: Decimal
    date_line_count: int
    first_recorded_date: date | None
    last_recorded_date: date | None


@dataclass
class ResolutionOutput:
    facts: list[AdjustmentFact] = field(default_factory=list)
    summaries: list[ResolvedRecordSummary] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    total_delta_standard: Decimal = ZERO
    total_delta_usd: Decimal = ZERO
    services_delta_standard: Decimal = ZERO
    consumables_delta_standard: Decimal = ZERO
    services_delta_usd: Decimal = ZERO
    consumables_delta_usd: Decimal = ZERO
    drift_count: int = 0


def line_matches_target(line: RecordedLineFact, target: TargetSpec) -> bool:
    """True when ``line`` belongs to ``target``'s bucket on the same AFE."""
    if line.cost_group != target.cost_group:
        return False
    if (line.unplanned_section_id or "") != (target.unplanned_section_id or ""):
        return False
    if target.hole_section_id and (line.hole_section_id or "") != target.hole_section_id:
        return False
    if target.cost_group == "Services":
        if (line.service_id or "") != (target.service_id or ""):
            return False
        if target.charge_category and (line.charge_category or "").strip().lower() != target.charge_category.strip().lower():
            return False
        return True
    if is_mud_chemical_target(line.consumable_category, line.item_kind) and not (
        target.target_kind == "consumable_item" and line.item_kind == target.item_kind == "mud_section"
        and target.item_id and (target.hole_section_id or target.unplanned_section_id)
    ):
        return False
    if (line.consumable_category or "") != (target.consumable_category or ""):
        return False
    if target.target_kind == "consumable_item":
        if (line.item_id or "") != (target.item_id or ""):
            return False
        if target.item_kind and line.item_kind and line.item_kind != target.item_kind:
            return False
    return True


def _in_window(d: date, date_from: date | None, date_to: date | None) -> bool:
    if date_from is not None and d < date_from:
        return False
    if date_to is not None and d > date_to:
        return False
    return True


def _make_fact_from_line(
    rec: ReconciliationRecordSpec,
    line: RecordedLineFact,
    *,
    cost_date: date,
    delta_std: Decimal,
    delta_usd: Decimal,
    force_planned: bool = False,
    is_lump_sum: bool = False,
) -> AdjustmentFact:
    return AdjustmentFact(
        reconciliation_id=rec.id,
        reconciliation_code=rec.reconciliation_code,
        mode=rec.mode,
        status=rec.status,
        well_id=rec.well_id,
        afe_id=rec.afe_id,
        scope=rec.scope,
        cost_date=cost_date,
        standard_currency=rec.standard_currency,
        cost_group=rec.target.cost_group,
        consumable_category=line.consumable_category or rec.target.consumable_category,
        service_id=line.service_id or rec.target.service_id,
        item_kind=line.item_kind or rec.target.item_kind,
        item_id=line.item_id or rec.target.item_id,
        item_code=line.item_code or rec.item_code,
        item_name=line.item_name or rec.item_name,
        service_group=line.service_group or rec.service_group,
        uom=line.uom or rec.uom,
        budget_key=line.budget_key or default_budget_key(
            cost_group=rec.target.cost_group,
            target_kind=rec.target.target_kind,
            service_id=rec.target.service_id,
            consumable_category=rec.target.consumable_category,
            item_kind=rec.target.item_kind,
            item_id=rec.target.item_id,
            unplanned_section_id=rec.target.unplanned_section_id,
            explicit_budget_key=rec.target.target_budget_key,
        ),
        is_unplanned_section=bool(rec.target.unplanned_section_id),
        unplanned_section_id=rec.target.unplanned_section_id,
        is_afe_planned=rec.is_afe_planned,
        hole_section_id=line.hole_section_id or rec.target.hole_section_id,
        section_code=line.section_code or rec.section_code,
        section_name=line.section_name or rec.section_name,
        phase_id=line.phase_id,
        phase_code=line.phase_code,
        phase_name=line.phase_name,
        activity_id=line.activity_id,
        activity_code=line.activity_code,
        activity_name=line.activity_name,
        sub_activity_id=line.sub_activity_id,
        sub_activity_code=line.sub_activity_code,
        sub_activity_name=line.sub_activity_name,
        classification="Planned" if force_planned else (line.classification or "Planned"),
        vendor_id=line.vendor_id or rec.vendor_id,
        vendor_code=line.vendor_code or rec.vendor_code,
        vendor_name=line.vendor_name or rec.vendor_name,
        party_name=line.party_name or rec.vendor_name,
        charging_basis=line.charging_basis,
        charge_category=line.charge_category or rec.target.charge_category,
        delta_standard=delta_std,
        delta_usd=delta_usd,
        is_lump_sum=is_lump_sum,
        source_line_id=line.line_id,
        source_rate_item_id=line.rate_item_id,
    )


def _make_standalone_fact(
    rec: ReconciliationRecordSpec,
    *,
    cost_date: date,
    delta_std: Decimal,
    delta_usd: Decimal,
    is_lump_sum: bool,
    dl: DateLineSpec | None = None,
) -> AdjustmentFact:
    bkey = default_budget_key(
        cost_group=rec.target.cost_group,
        target_kind=rec.target.target_kind,
        service_id=rec.target.service_id,
        consumable_category=rec.target.consumable_category,
        item_kind=rec.target.item_kind,
        item_id=rec.target.item_id,
        unplanned_section_id=rec.target.unplanned_section_id,
        explicit_budget_key=rec.target.target_budget_key,
    )
    return AdjustmentFact(
        reconciliation_id=rec.id,
        reconciliation_code=rec.reconciliation_code,
        mode=rec.mode,
        status=rec.status,
        well_id=rec.well_id,
        afe_id=rec.afe_id,
        scope=rec.scope,
        cost_date=cost_date,
        standard_currency=rec.standard_currency,
        cost_group=rec.target.cost_group,
        consumable_category=rec.target.consumable_category,
        service_id=rec.target.service_id,
        item_kind=rec.target.item_kind,
        item_id=rec.target.item_id,
        item_code=rec.item_code,
        item_name=rec.item_name,
        service_group=rec.service_group,
        uom=rec.uom,
        budget_key=bkey,
        is_unplanned_section=bool(rec.target.unplanned_section_id),
        unplanned_section_id=rec.target.unplanned_section_id,
        is_afe_planned=rec.is_afe_planned,
        hole_section_id=(dl.hole_section_id if dl and dl.hole_section_id else rec.target.hole_section_id),
        section_code=rec.section_code,
        section_name=rec.section_name,
        phase_id=(dl.phase_id if dl else ""),
        phase_code="",
        phase_name="",
        activity_id=(dl.activity_id if dl else ""),
        activity_code="",
        activity_name="",
        sub_activity_id="",
        sub_activity_code="",
        sub_activity_name="",
        classification=(dl.classification_snapshot if dl and dl.classification_snapshot else "Planned"),
        vendor_id=rec.vendor_id,
        vendor_code=rec.vendor_code,
        vendor_name=rec.vendor_name,
        party_name=rec.vendor_name,
        charging_basis="",
        charge_category=(dl.charge_category_snapshot if dl and dl.charge_category_snapshot else rec.target.charge_category),
        delta_standard=delta_std,
        delta_usd=delta_usd,
        is_lump_sum=is_lump_sum,
        source_line_id=(dl.source_line_id if dl else ""),
        source_rate_item_id=(dl.source_rate_item_id if dl else ""),
    )


def _distribute_across_lines(
    rec: ReconciliationRecordSpec,
    lines: Sequence[RecordedLineFact],
    *,
    cost_date: date,
    delta_std: Decimal,
    delta_usd: Decimal,
    force_planned: bool,
    is_lump_sum: bool,
) -> list[AdjustmentFact]:
    if delta_std == 0 and delta_usd == 0:
        return []
    if not lines:
        return [
            _make_standalone_fact(
                rec,
                cost_date=cost_date,
                delta_std=delta_std,
                delta_usd=delta_usd,
                is_lump_sum=is_lump_sum,
            )
        ]

    # When planned_only is chosen and the item has Planned lines, allocate across
    # Planned lines so section/phase/budget-key shares reflect Planned usage.
    pool = list(lines)
    if force_planned:
        planned_pool = [line for line in pool if (line.classification or "Planned") == "Planned"]
        if planned_pool:
            pool = planned_pool

    # Group identical reporting coordinates to keep fact count compact & deterministic.
    grouped: dict[tuple[str, ...], list[RecordedLineFact]] = defaultdict(list)
    for line in pool:
        coord = (
            line.budget_key,
            line.hole_section_id,
            line.phase_id,
            line.activity_id,
            line.sub_activity_id,
            "Planned" if force_planned else (line.classification or "Planned"),
            line.vendor_id,
            line.party_name,
            line.charge_category,
            line.charging_basis,
            line.item_id,
        )
        grouped[coord].append(line)

    ordered_keys = sorted(grouped.keys())
    reps = [grouped[k][0] for k in ordered_keys]
    weights = [sum((ln.standard_amount for ln in grouped[k]), ZERO) for k in ordered_keys]
    std_shares = allocate_largest_remainder(delta_std, weights)
    usd_shares = allocate_largest_remainder(delta_usd, weights)

    out: list[AdjustmentFact] = []
    for rep, d_std, d_usd in zip(reps, std_shares, usd_shares):
        if d_std == 0 and d_usd == 0:
            continue
        out.append(
            _make_fact_from_line(
                rec,
                rep,
                cost_date=cost_date,
                delta_std=d_std,
                delta_usd=d_usd,
                force_planned=force_planned,
                is_lump_sum=is_lump_sum,
            )
        )
    return out


def validate_date_lines_no_mix(date_lines: Sequence[DateLineSpec]) -> str | None:
    """Reject mixing a date-total override and line-level overrides on the same date."""
    by_date: dict[date, list[DateLineSpec]] = defaultdict(list)
    for dl in date_lines:
        by_date[dl.cost_date].append(dl)
    for d, items in sorted(by_date.items()):
        has_date_total = any(not item.source_line_id for item in items)
        has_line_level = any(bool(item.source_line_id) for item in items)
        if has_date_total and has_line_level:
            return (
                f"Date {d.isoformat()} mixes a whole-date override with line-level overrides. "
                "Use either a single reconciled amount for the entire date or individual line overrides."
            )
        seen_keys: set[str] = set()
        for item in items:
            key = build_source_line_key(item.source_line_id, item.source_rate_item_id)
            if key in seen_keys:
                return f"Duplicate date-wise reconciliation row for {d.isoformat()}."
            seen_keys.add(key)
    return None


def resolve_reconciliation_deltas(
    records: Iterable[ReconciliationRecordSpec],
    recorded_lines: Iterable[RecordedLineFact],
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> ResolutionOutput:
    """Resolve all active reconciliations into exact additive ``AdjustmentFact`` rows.

    ``recorded_lines`` MUST contain the full AFE history (unfiltered by date) for
    the included entry statuses so lump-sum deltas ``C(t) - R_full(t)`` stay exact.
    ``date_from`` / ``date_to`` filter which resulting adjustments fall into the
    requested reporting window (for cumulative ``as_of`` reports pass ``date_to=as_of``).
    """
    result = ResolutionOutput()
    record_list = list(records)
    if not record_list:
        return result

    lines_by_afe: dict[str, list[RecordedLineFact]] = defaultdict(list)
    for ln in recorded_lines:
        lines_by_afe[ln.afe_id].append(ln)

    for rec in record_list:
        # Only section-level mud settlements may enter the commercial overlay.
        if rec.target.cost_group == "Consumables" and is_mud_chemical_target(
            rec.target.consumable_category, rec.target.item_kind
        ) and not (rec.target.item_kind == "mud_section" and rec.target.target_kind == "consumable_item"
                   and rec.target.item_id and (rec.target.hole_section_id or rec.target.unplanned_section_id)):
            continue

        matched = [ln for ln in lines_by_afe.get(rec.afe_id, ()) if line_matches_target(ln, rec.target)]
        recorded_full_std = money(sum((ln.standard_amount for ln in matched), ZERO))
        recorded_full_usd = money(sum((ln.usd_amount for ln in matched), ZERO))
        recorded_win_std = money(
            sum((ln.standard_amount for ln in matched if _in_window(ln.cost_date, date_from, date_to)), ZERO)
        )
        dates = sorted({ln.cost_date for ln in matched})
        first_date = dates[0] if dates else None
        last_date = dates[-1] if dates else None

        rec_facts: list[AdjustmentFact] = []
        adj_full_std = ZERO
        drift_detected = False
        drift_amount = ZERO

        if rec.mode == "lump_sum":
            reconciled_full_std = money(rec.lump_sum_standard_amount)
            reconciled_full_usd = (
                money(rec.lump_sum_usd_amount)
                if rec.standard_currency.upper() != "USD"
                else reconciled_full_std
            )
            adj_full_std = money(reconciled_full_std - recorded_full_std)
            adj_full_usd = money(reconciled_full_usd - recorded_full_usd)

            drift_amount = money(recorded_full_std - money(rec.recorded_standard_snapshot))
            drift_detected = drift_amount != ZERO

            if _in_window(rec.effective_date, date_from, date_to):
                if date_from is not None and first_date is not None and first_date < date_from:
                    sign_txt = "+" if adj_full_std > 0 else ""
                    result.warnings.append(
                        f"Lump-sum reconciliation {rec.reconciliation_code} ({rec.item_code} · {rec.item_name}) "
                        f"covers daily costs from {first_date.isoformat()} to {(last_date or rec.effective_date).isoformat()}; "
                        f"its full adjustment ({sign_txt}{adj_full_std} {rec.standard_currency}) is anchored on "
                        f"{rec.effective_date.isoformat()}."
                    )
                rec_facts.extend(
                    _distribute_across_lines(
                        rec,
                        matched,
                        cost_date=rec.effective_date,
                        delta_std=adj_full_std,
                        delta_usd=adj_full_usd,
                        force_planned=(rec.allocation_method == "planned_only"),
                        is_lump_sum=True,
                    )
                )
        else:
            # Date-wise mode: each overridden date (or specific line) replaces only itself.
            by_date: dict[date, list[RecordedLineFact]] = defaultdict(list)
            for ln in matched:
                by_date[ln.cost_date].append(ln)

            total_drift = ZERO
            for dl in rec.date_lines:
                day_lines = by_date.get(dl.cost_date, [])
                if dl.source_line_id:
                    target_lines = [
                        ln
                        for ln in day_lines
                        if ln.line_id == dl.source_line_id
                        and (not dl.source_rate_item_id or ln.rate_item_id == dl.source_rate_item_id)
                    ]
                else:
                    target_lines = day_lines

                live_std = money(sum((ln.standard_amount for ln in target_lines), ZERO))
                live_usd = money(sum((ln.usd_amount for ln in target_lines), ZERO))
                rec_std = money(dl.reconciled_standard_amount)
                rec_usd = (
                    money(dl.reconciled_usd_amount)
                    if rec.standard_currency.upper() != "USD"
                    else rec_std
                )
                d_std = money(rec_std - live_std)
                d_usd = money(rec_usd - live_usd)
                adj_full_std = money(adj_full_std + d_std)

                line_drift = money(live_std - money(dl.recorded_standard_snapshot))
                if line_drift != ZERO:
                    drift_detected = True
                    total_drift = money(total_drift + line_drift)

                if _in_window(dl.cost_date, date_from, date_to) and (d_std != ZERO or d_usd != ZERO):
                    if target_lines:
                        rec_facts.extend(
                            _distribute_across_lines(
                                rec,
                                target_lines,
                                cost_date=dl.cost_date,
                                delta_std=d_std,
                                delta_usd=d_usd,
                                force_planned=False,
                                is_lump_sum=False,
                            )
                        )
                    else:
                        rec_facts.append(
                            _make_standalone_fact(
                                rec,
                                cost_date=dl.cost_date,
                                delta_std=d_std,
                                delta_usd=d_usd,
                                is_lump_sum=False,
                                dl=dl,
                            )
                        )

            drift_amount = total_drift
            reconciled_full_std = money(recorded_full_std + adj_full_std)

        adj_win_std = money(sum((f.delta_standard for f in rec_facts), ZERO))
        adj_win_usd = money(sum((f.delta_usd for f in rec_facts), ZERO))
        sec_label = " · ".join(p for p in (rec.section_code, rec.section_name) if p)

        result.facts.extend(rec_facts)
        result.total_delta_standard = money(result.total_delta_standard + adj_win_std)
        result.total_delta_usd = money(result.total_delta_usd + adj_win_usd)
        if rec.target.cost_group == "Services":
            result.services_delta_standard = money(result.services_delta_standard + adj_win_std)
            result.services_delta_usd = money(result.services_delta_usd + adj_win_usd)
        else:
            result.consumables_delta_standard = money(result.consumables_delta_standard + adj_win_std)
            result.consumables_delta_usd = money(result.consumables_delta_usd + adj_win_usd)
        if drift_detected:
            result.drift_count += 1

        result.summaries.append(
            ResolvedRecordSummary(
                reconciliation_id=rec.id,
                reconciliation_code=rec.reconciliation_code,
                well_id=rec.well_id,
                afe_id=rec.afe_id,
                scope=rec.scope,
                cost_group=rec.target.cost_group,
                target_kind=rec.target.target_kind,
                target_signature=rec.target.signature,
                mode=rec.mode,
                status=rec.status,
                effective_date=rec.effective_date,
                standard_currency=rec.standard_currency,
                item_code=rec.item_code,
                item_name=rec.item_name,
                consumable_category=rec.target.consumable_category,
                service_group=rec.service_group,
                section_label=sec_label,
                is_afe_planned=rec.is_afe_planned,
                is_unplanned_section=rec.is_unplanned_section,
                is_invoice_only=rec.is_invoice_only or (len(matched) == 0),
                invoice_stage=rec.invoice_stage,
                invoice_number=rec.invoice_number,
                proforma_reference=rec.proforma_reference,
                remarks=rec.remarks,
                recorded_full_standard=recorded_full_std,
                reconciled_full_standard=reconciled_full_std,
                adjustment_full_standard=adj_full_std,
                recorded_window_standard=recorded_win_std,
                adjustment_window_standard=adj_win_std,
                reconciled_window_standard=money(recorded_win_std + adj_win_std),
                adjustment_window_usd=adj_win_usd,
                recorded_standard_snapshot=money(rec.recorded_standard_snapshot),
                recorded_changed=drift_detected,
                recorded_drift=drift_amount,
                date_line_count=len(rec.date_lines),
                first_recorded_date=first_date,
                last_recorded_date=last_date,
            )
        )

    return result
