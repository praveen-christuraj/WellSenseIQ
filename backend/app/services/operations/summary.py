"""Multi-day Well Operation Summary across all daily drilling & completion reports."""

from collections import defaultdict
from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.precision import rounded
from app.core.time import WAT_LABEL, WAT_TZ_NAME, format_wat, wat_now
from app.domain.operations.accounting import (
    TimeBreakdown,
    day_unit_label,
    days_float,
    hour_unit_label,
    hours_float,
    pct_float,
    reconcile_days,
    reconcile_hours,
    reconcile_pcts,
    report_included_statuses,
    summarise_blocks,
)
from app.domain.operations.durations import utc
from app.services.operations import scope as ops_scope
from app.services.operations.report_labels import report_labels
from app.domain.operations.metrics import compute_rop, penetration, period_balance
from app.models.rig_well import Block, Rig, Well
from app.models.vendor_master import Vendor
from app.models.operations import (
    OpsActivityBlock,
    OpsDailyReport,
    OpsPlanVersion,
    OpsSurvey,
)


def _num(value: Decimal | float | int | None) -> float | None:
    return round(float(value), 3) if value is not None else None


def _hrs(minutes: int | float) -> float:
    return hours_float(int(round(minutes)))


def _block_endpoint(blocks, field):
    return next((value for b in blocks if (value := getattr(b, field)) is not None), None)


def _block_sum(blocks, field):
    known = [value for b in blocks if (value := getattr(b, field)) is not None and value >= 0]
    return sum(known, Decimal(0)) if known else None


def well_operation_summary(
    db: Session,
    organization_id: str,
    well_id: str,
    *,
    scope: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_drafts: bool = False,
    current_only: bool = True,
    path_id: str | None = None,
    section_instance_id: str | None = None,
) -> dict:
    """Compile one well history, optionally aggregating only matching activity lines.

    Daily header narratives and signatures describe the original report, not a
    slice. Whole-day gaps and programme comparisons have no branch attribution.
    """
    well = db.scalar(
        select(Well).where(
            Well.id == well_id,
            Well.organization_id == organization_id,
            Well.is_deleted.is_(False),
        )
    )
    if not well:
        raise HTTPException(404, "Well not found in this workspace.")
    attributed_selection = path_id is not None or section_instance_id is not None
    if attributed_selection:
        ops_scope.validate_activity_attribution(db, organization_id, well_id, scope, path_id, section_instance_id)
        scope = "drilling"

    rig = db.get(Rig, well.rig_id) if getattr(well, "rig_id", None) else None
    block_row = db.get(Block, well.block_id) if getattr(well, "block_id", None) else None

    base_filters = [
        OpsDailyReport.organization_id == organization_id,
        OpsDailyReport.well_id == well_id,
        OpsDailyReport.is_deleted.is_(False),
    ]
    if scope:
        base_filters.append(OpsDailyReport.scope == scope)
    if current_only:
        base_filters.append(OpsDailyReport.is_current.is_(True))
    if date_from:
        base_filters.append(OpsDailyReport.report_date >= date_from)
    if date_to:
        base_filters.append(OpsDailyReport.report_date <= date_to)
    if attributed_selection:
        base_filters.append(ops_scope.report_has_attributed_activity(organization_id, path_id, section_instance_id))

    # Count rejected reports separately so they never fold into draft totals.
    rejected_by_scope: dict[str, int] = defaultdict(int)
    for r_scope, cnt in db.execute(
        select(OpsDailyReport.scope, func.count(OpsDailyReport.id))
        .where(*base_filters, OpsDailyReport.status == "rejected")
        .group_by(OpsDailyReport.scope)
    ).all():
        rejected_by_scope[r_scope] = int(cnt)
    total_rejected = sum(rejected_by_scope.values())

    included_statuses = report_included_statuses(include_drafts)
    q = select(OpsDailyReport).where(*base_filters, OpsDailyReport.status.in_(included_statuses))

    reports = list(
        db.scalars(
            q.order_by(OpsDailyReport.report_date.asc(), OpsDailyReport.scope.asc(), OpsDailyReport.created_at.asc())
        ).all()
    )
    from app.services.operations import analytics, reports as reports_svc

    if not attributed_selection:
        reports_svc._attach_milestone_context(db, reports, with_lead_lag=False)
    report_ids = [r.id for r in reports]

    # Reference maps for clean labels without N+1 queries.
    labels = report_labels(db, organization_id)
    vendor_map = {
        v.id: v.vendor_name
        for v in db.scalars(select(Vendor).where(Vendor.organization_id == organization_id)).all()
    }
    # Keep schedule position and the per-report Actual Days lead/lag separate;
    # preload baseline ledger contexts once per scope to avoid N+1 DB queries.
    lag_by_report = {}
    lead_lag_by_report = {}
    ledger_contexts: dict[str, dict] = {}
    comparison_reports = [] if attributed_selection else reports
    for report_scope in sorted({r.scope for r in comparison_reports}):
        readings, ctxs = analytics.time_depth(
            db, organization_id, well_id, report_scope, _return_contexts=True
        )
        ledger_contexts.update(ctxs)
        lag_by_report.update({row["report_id"]: row for row in readings["lag_series"]})
        lead_lag_by_report.update({row["report_id"]: row for row in readings.get("lead_lag_series", [])})
    # A draft may show its own as-of value as a clearly provisional reading,
    # reusing the preloaded baseline ledger context when available.
    baseline_cache: dict[str, OpsPlanVersion | None] = {}
    for report in comparison_reports:
        if report.status not in ("submitted", "approved"):
            bkey = report.baseline_plan_id or f"active:{report.scope}"
            if bkey not in baseline_cache:
                baseline_cache[bkey] = reports_svc._baseline_for(db, report)
            baseline = baseline_cache[bkey]
            if baseline is not None:
                if baseline.id not in ledger_contexts:
                    ledger_contexts[baseline.id] = reports_svc.preload_ledger_context(db, baseline)
                origin, _, _ = reports_svc._well_origin(db, organization_id, well_id, report.scope)
                draft_ledger = reports_svc._ledger(
                    db,
                    baseline,
                    confirmed_only=False,
                    on_report_id=report.id,
                    as_of=report.period_end_at,
                    as_of_report_id=report.id,
                    provisional_report_id=report.id,
                    **ledger_contexts[baseline.id],
                )
                reading = reports_svc.milestone.compute_lead_lag(
                    draft_ledger, origin=origin, period_end=report.period_end_at
                )
            else:
                reading = reports_svc._lead_lag_for_report(db, report)
            lead_lag_by_report[report.id] = reading.as_dict() | {
                "provisional": True,
                "baseline": f"{baseline.label} v{baseline.version_no}" if baseline else "",
            }

    blocks_by_report: dict[str, list[OpsActivityBlock]] = defaultdict(list)
    if report_ids:
        for blk in db.scalars(
            select(OpsActivityBlock)
            .where(
                OpsActivityBlock.organization_id == organization_id,
                OpsActivityBlock.report_id.in_(report_ids),
                OpsActivityBlock.is_deleted.is_(False),
                *ops_scope.attribution_predicates(OpsActivityBlock, path_id, section_instance_id),
            )
            .order_by(OpsActivityBlock.started_at.asc(), OpsActivityBlock.sequence_no.asc())
        ).all():
            blocks_by_report[blk.report_id].append(blk)

    report_date_map = {r.id: r.report_date for r in reports}
    surveys_raw = (
        list(
            db.scalars(
                select(OpsSurvey)
                .where(
                    OpsSurvey.organization_id == organization_id,
                    OpsSurvey.well_id == well_id,
                    OpsSurvey.report_id.in_(report_ids),
                    OpsSurvey.is_deleted.is_(False),
                    *ops_scope.attribution_predicates(OpsSurvey, path_id, section_instance_id),
                )
            ).all()
        )
        if report_ids
        else []
    )
    surveys_raw.sort(
        key=lambda s: (
            float(s.md_m) if s.md_m is not None else 1e12,
            str(report_date_map.get(s.report_id or "", "")),
            s.station_no or 0,
        )
    )

    # Active baseline plan(s).
    plan_q = select(OpsPlanVersion).where(
        OpsPlanVersion.organization_id == organization_id,
        OpsPlanVersion.well_id == well_id,
        OpsPlanVersion.status == "active",
        OpsPlanVersion.is_deleted.is_(False),
    )
    if scope:
        plan_q = plan_q.where(OpsPlanVersion.scope == scope)
    active_plans = [] if attributed_selection else list(db.scalars(plan_q).all())
    planned_days_total = (
        round(sum(float(p.planned_days or 0) for p in active_plans), 3)
        if any(p.planned_days is not None for p in active_plans)
        else None
    )

    # Well header attributes drawn from workspace master data + latest populated report fields.
    rig_code = (rig.rig_code if rig else "") or next(
        (r.rig_code_snapshot for r in reversed(reports) if r.rig_code_snapshot), ""
    )
    rig_name = (rig.rig_name if rig else "") or next(
        (r.rig_name_snapshot for r in reversed(reports) if r.rig_name_snapshot), ""
    )
    block_text = (
        (getattr(block_row, "block_code", "") or getattr(block_row, "block_name", "")) if block_row else ""
    ) or next((r.block_text for r in reversed(reports) if r.block_text), "")
    field_site = (
        getattr(well, "field_name", "")
        or next((r.site for r in reversed(reports) if r.site), "")
        or next((r.project for r in reversed(reports) if r.project), "")
    )
    customer = next((r.customer for r in reversed(reports) if r.customer), "")
    uwi = next((r.uwi for r in reversed(reports) if r.uwi), "")
    datum = next((r.datum for r in reversed(reports) if r.datum), "")
    milestone_scopes = [scope] if scope else ["drilling", "completion"]
    milestone_origins = []
    for milestone_scope in milestone_scopes:
        origin = getattr(well, f"{milestone_scope}_spud_at", None)
        label = getattr(well, f"{milestone_scope}_milestone_label", "") or (
            "Completion start date & time" if milestone_scope == "completion" else "Spud date & time"
        )
        latest_scope_report = next((r for r in reversed(reports) if r.scope == milestone_scope), None)
        as_of = latest_scope_report.period_end_at if latest_scope_report else None
        actual_days = None if attributed_selection else reports_svc.milestone.actual_days(origin, as_of)
        finding = ""
        if origin is None:
            finding = f"Enter the {label} on the first report to calculate Actual Days."
        elif as_of is not None and reports_svc.milestone.origin_to_utc(origin) > utc(as_of):
            finding = "The milestone origin is after the latest report end; Actual Days are unavailable."
        milestone_origins.append({
            "scope": milestone_scope,
            "label": label,
            "origin_at": origin,
            "as_of": as_of,
            "actual_days": _num(actual_days),
            "date_only_legacy": "date-only legacy" in label.lower(),
            "finding": finding,
        })
    latest_status = next((r.current_status for r in reversed(reports) if r.current_status), "")
    latest_section = next((labels["hole_section"][b.hole_section_id] for r in reversed(reports) for b in reversed(blocks_by_report[r.id]) if b.hole_section_id in labels["hole_section"]), "")
    latest_bha = next((r.bha_summary for r in reversed(reports) if r.bha_summary), "")
    latest_csg_r = next(
        (r for r in reversed(reports) if r.last_casing_depth_m is not None or r.last_casing_size_in is not None), None
    )
    last_casing = ""
    if latest_csg_r:
        parts = []
        if latest_csg_r.last_casing_size_in is not None:
            parts.append(f'{rounded(latest_csg_r.last_casing_size_in)}"')
        if latest_csg_r.last_casing_depth_m is not None:
            parts.append(f"@ {rounded(latest_csg_r.last_casing_depth_m)} m MD")
        last_casing = " ".join(parts)
    latest_mud_r = next((r for r in reversed(reports) if r.mud_weight_ppg is not None or r.mud_type), None)
    latest_mud = ""
    if latest_mud_r:
        mp = []
        if latest_mud_r.mud_type:
            mp.append(latest_mud_r.mud_type)
        if latest_mud_r.mud_weight_ppg is not None:
            mp.append(f"{rounded(latest_mud_r.mud_weight_ppg)} ppg")
        if latest_mud_r.mud_viscosity_sec is not None:
            mp.append(f"FV {rounded(latest_mud_r.mud_viscosity_sec)} s/qt")
        if latest_mud_r.mud_pv_cp is not None and latest_mud_r.mud_yp_lbf is not None:
            mp.append(f"PV/YP {rounded(latest_mud_r.mud_pv_cp)}/{rounded(latest_mud_r.mud_yp_lbf)}")
        latest_mud = " · ".join(mp)

    # Accumulators (single source of truth via accounting.TimeBreakdown).
    activities: list[dict] = []
    daily_rollup: list[dict] = []
    pt_npt_groups: dict[tuple, dict] = {}
    phase_groups: dict[tuple, dict] = {}

    total_tb = TimeBreakdown()
    scope_tb: dict[str, TimeBreakdown] = defaultdict(TimeBreakdown)
    path_logged_minutes: dict[tuple[str, str | None], int] = defaultdict(int)
    scope_cum_minutes: dict[str, int] = defaultdict(int)
    scope_report_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    total_footage = Decimal(0)
    has_footage = False
    rop_footage = Decimal(0)
    rop_rot_hours = Decimal(0)
    total_rot_hours = Decimal(0)
    latest_position: dict | None = None

    for r in reports:
        r_blocks = blocks_by_report.get(r.id, [])
        r_raw_logged = sum(int(b.duration_minutes or 0) for b in r_blocks)
        # Activity on another path is not a gap in the selected path.
        r_unacc = 0 if attributed_selection else period_balance(r.report_type, r.period_minutes, r_raw_logged)
        r_tb = summarise_blocks(r_blocks, unaccounted_minutes=r_unacc)
        total_tb.merge(r_tb)
        scope_tb[r.scope].merge(r_tb)
        scope_report_counts[r.scope]["total"] += 1
        if r.status in ("submitted", "approved"):
            scope_report_counts[r.scope]["confirmed"] += 1
        elif r.status in ("draft", "in_review"):
            scope_report_counts[r.scope]["draft"] += 1

        if attributed_selection:
            pairs = [(b.footage_m, b.rotating_hours) for b in r_blocks
                     if b.footage_m is not None and b.footage_m >= 0 and (b.rotating_hours or 0) > 0]
            r_foot = sum(foot for foot, _ in pairs) if pairs else None
            r_rot = sum(rot for _, rot in pairs) if pairs else None
            day_progress = _block_sum(r_blocks, "footage_m")
            day_rotation = _block_sum(r_blocks, "rotating_hours")
        else:
            r_foot, r_rot = penetration(r, r_blocks)
            day_progress = r_foot
            if day_progress is None and r.progress_m is not None and r.progress_m >= 0:
                day_progress = r.progress_m
            elif (
                day_progress is None
                and r.depth_start_m is not None
                and r.depth_end_m is not None
                and r.depth_end_m >= r.depth_start_m
            ):
                day_progress = r.depth_end_m - r.depth_start_m
            day_rotation = r_rot if r_rot is not None and r_rot > 0 else r.rotating_hours
        r_rop = compute_rop(r_foot, r_rot, scope=r.scope)
        if day_progress is not None and day_progress > 0:
            total_footage += day_progress
            has_footage = True
        if r.scope != "completion":
            if day_rotation is not None and day_rotation > 0:
                total_rot_hours += day_rotation
            if r_foot is not None and r_rot is not None and r_rot > 0:
                rop_footage += r_foot
                rop_rot_hours += r_rot

        if attributed_selection:
            day_md_start = _block_endpoint(r_blocks, "depth_from_m")
            day_md_end = _block_endpoint(reversed(r_blocks), "depth_to_m")
            day_tvd_start = _block_endpoint(r_blocks, "tvd_from_m")
            day_tvd_end = _block_endpoint(reversed(r_blocks), "tvd_to_m")
            day_bit_depth = _block_endpoint(reversed(r_blocks), "bit_depth_m")
        else:
            day_md_start, day_md_end = r.depth_start_m, r.depth_end_m
            day_tvd_start, day_tvd_end, day_bit_depth = r.tvd_start_m, r.tvd_m, r.bit_depth_m

        day_position = lag_by_report.get(r.id)
        day_lag = day_position["lag_days"] if day_position else None
        if r.scope == "completion" and r.status in analytics.VERIFIED and day_position is None:
            latest_position = None
        if day_position is not None:
            latest_position = {**day_position, "scope": r.scope}

        # A master size can recur on multiple paths (or on the same path).
        # Whole-day readings belong to a group only on an unsliced, single-group day.
        grouped_blocks = defaultdict(list)
        for block in r_blocks:
            grouped_blocks[(block.path_id, block.section_instance_id, block.hole_section_id, block.phase_id)].append(block)
        if not grouped_blocks:
            grouped_blocks[(None, None, None, None)] = []
        section_key = ", ".join(dict.fromkeys(
            labels["hole_section"][section_id] for _, _, section_id, _ in grouped_blocks
            if section_id in labels["hole_section"]
        ))
        for group, members in grouped_blocks.items():
            group_path, instance, section_id, phase_id = group
            pg = phase_groups.setdefault((r.scope, *group), {
                "scope": r.scope, "phase": labels["phase"].get(phase_id, ""),
                "path_id": group_path, "section_instance_id": instance,
                "hole_section": labels["hole_section"].get(section_id, ""),
                "reports": 0, "events": 0, "tb": TimeBreakdown(), "start_md_m": None, "end_md_m": None,
                "end_tvd_m": None, "footage_m": Decimal(0), "rot_hours": Decimal(0),
                "rop_foot": Decimal(0), "rop_rot": Decimal(0),
            })
            pg["reports"] += 1
            pg["events"] += len(members)
            for block in members:
                pg["tb"].add_block(block)
            if len(grouped_blocks) == 1 and not attributed_selection:
                start, end, tvd = r.depth_start_m, r.depth_end_m, r.tvd_m
                footage, rot, paired_foot = day_progress, r_rot, r_foot
            else:
                start = min((b.depth_from_m for b in members if b.depth_from_m is not None), default=None)
                end = max((b.depth_to_m for b in members if b.depth_to_m is not None), default=None)
                tvd = max((b.tvd_to_m for b in members if b.tvd_to_m is not None), default=None)
                footage = sum(b.footage_m for b in members if b.footage_m and b.footage_m > 0)
                paired = [b for b in members if b.footage_m is not None and b.footage_m >= 0
                          and b.rotating_hours and b.rotating_hours > 0 and r.scope != "completion"]
                paired_foot = sum(b.footage_m for b in paired)
                rot = sum(b.rotating_hours for b in paired)
            for field, value, extremum in (("start_md_m", start, min), ("end_md_m", end, max), ("end_tvd_m", tvd, max)):
                if value is not None:
                    pg[field] = value if pg[field] is None else extremum(pg[field], value)
            if footage and footage > 0:
                pg["footage_m"] += footage
            if rot and rot > 0:
                pg["rot_hours"] += rot
                if paired_foot is not None:
                    pg["rop_foot"] += paired_foot
                    pg["rop_rot"] += rot

        for b in r_blocks:
            scope_cum_minutes[r.scope] += b.duration_minutes
            b_tb = summarise_blocks([b])
            path_logged_minutes[(r.scope, b.path_id)] += b_tb.logged_minutes
            dur_h = hours_float(b_tb.logged_minutes)
            cum_d = days_float(scope_cum_minutes[r.scope])

            operation_name = op_label = labels["operation"].get(b.operation_id, "")
            operation_code = labels["operation_code"].get(b.operation_id, "")
            act_label = labels["activity"].get(b.activity_id, "")
            section_label = labels["hole_section"].get(b.hole_section_id, "")
            sub_phase_label = labels["sub_phase"].get(b.sub_phase_id, "")
            # The responsible agency label is its own criterion beside the vendor.
            agency_label = labels["agency"].get(b.responsible_agency_id or "") or ""
            agency = (
                labels["agency"].get(b.responsible_agency_id or "")
                or b.responsible_party
                or vendor_map.get(b.vendor_id or "", "")
                or customer
                or "Unassigned"
            )
            phase_label = labels["phase"].get(b.phase_id, "")
            cause_label = labels["cause"].get((b.cause_code or "").strip().upper(), "")
            b_mw = b.mud_weight_ppg if b.mud_weight_ppg is not None else r.mud_weight_ppg
            b_foot = (
                b.footage_m
                if b.footage_m is not None
                else (
                    b.depth_to_m - b.depth_from_m
                    if b.depth_from_m is not None and b.depth_to_m is not None and b.depth_to_m >= b.depth_from_m
                    else None
                )
            )
            b_rop = (
                None
                if r.scope == "completion"
                else (b.rop_m_per_hr if b.rop_m_per_hr is not None else compute_rop(b_foot, b.rotating_hours))
            )
            pt_h = hours_float(b_tb.pt_minutes)
            alloc_upa_h = hours_float(b_tb.alloc_upa_minutes)
            npt_h = hours_float(b_tb.alloc_npt_minutes)
            sp_h = hours_float(b_tb.sp_minutes)

            activities.append(
                {
                    "id": b.id,
                    "line_no": len(activities) + 1,
                    "report_id": r.id,
                    "block": r.block_text or block_text,
                    "field": r.site or field_site,
                    "rig_name": r.rig_code_snapshot or rig_code,
                    "well_code": r.well_code_snapshot or well.well_code,
                    "well_name": r.well_name_snapshot or well.well_name,
                    "scope": r.scope,
                    "report_date": str(r.report_date),
                    "report_no": r.report_no_text,
                    "report_type": r.report_type,
                    "report_status": r.status,
                    "sequence_no": b.sequence_no,
                    "day_number": r.day_number,
                    "path_id": b.path_id,
                    "section_instance_id": b.section_instance_id,
                    "hole_section": section_label,
                    "hole_section_label": section_label,
                    "sub_phase": sub_phase_label,
                    "sub_phase_label": sub_phase_label,
                    "activity_type": b.classification,
                    "start_wat": format_wat(b.started_at, "%Y-%m-%d %H:%M"),
                    "end_wat": format_wat(b.ended_at, "%Y-%m-%d %H:%M"),
                    "duration_minutes": b.duration_minutes,
                    "cum_hours": hours_float(scope_cum_minutes[r.scope]),
                    "phase": phase_label,
                    "phase_code": labels["phase_code"].get(b.phase_id, ""),
                    "phase_label": phase_label,
                    "operation": op_label,
                    "operation_code": operation_code,
                    "operation_name": operation_name,
                    "operation_label": op_label,
                    "activity": act_label,
                    "activity_code": labels["activity_code"].get(b.activity_id, ""),
                    "activity_label": act_label,
                    "classification": b.classification,
                    "allocation": b.allocation,
                    "is_productive": bool(b.is_productive),
                    "narrative": b.narrative,
                    "mud_weight_ppg": _num(b_mw),
                    "depth_from_m": _num(b.depth_from_m),
                    "depth_to_m": _num(b.depth_to_m),
                    "tvd_from_m": _num(b.tvd_from_m),
                    "tvd_to_m": _num(b.tvd_to_m if attributed_selection or b.tvd_to_m is not None else (r.tvd_m if b.depth_to_m == r.depth_end_m and b.depth_to_m is not None else None)),
                    "bit_depth_m": _num(b.bit_depth_m),
                    "footage_m": _num(b_foot),
                    "duration_hours": dur_h,
                    "cum_days": cum_d,
                    "pt_hours": pt_h,
                    "upa_hours": alloc_upa_h,
                    "npt_hours": npt_h,
                    "sp_hours": sp_h,
                    "planned_hours": hours_float(b_tb.planned_minutes),
                    "act_upa_hours": hours_float(b_tb.upa_minutes),
                    "act_npt_hours": hours_float(b_tb.npt_minutes),
                    "rotating_hours": _num(b.rotating_hours),
                    "rop_m_per_hr": _num(b_rop),
                    "agency": "" if agency == "Unassigned" else agency,
                    "responsible_party": "" if agency == "Unassigned" else agency,
                    "agency_label": agency_label,
                    "responsible_agency_label": agency_label,
                    "operations": operation_name,
                    "cause": cause_label,
                    "cause_code": b.cause_code if cause_label else "",
                    "reason": b.reason,
                    "review_state": b.review_state,
                }
            )

            gkey = (r.scope, agency, b.phase_id, b.operation_id, cause_label, b.classification, b.allocation)
            grp = pt_npt_groups.setdefault(
                gkey,
                {
                    "scope": r.scope,
                    "agency": agency,
                    "phase": phase_label,
                    "operation": op_label or "General",
                    "cause": cause_label,
                    "cause_code": b.cause_code if cause_label else "",
                    # The NPT breakdown retains both workspace code and name.
                    "npt_code": labels["npt"].get(b.operation_id, "") if "NPT" in (b.allocation, b.classification) else op_label,
                    "operation_code": operation_code,
                    "classification": b.classification,
                    "allocation": b.allocation,
                    "sample_reason": "",
                    "tb": TimeBreakdown(),
                    "events": 0,
                },
            )
            if not grp["sample_reason"] and (b.reason or b.narrative):
                grp["sample_reason"] = (b.reason or b.narrative)[:200]
            grp["events"] += 1
            grp["tb"].add_block(b)

        r_casing = (
            f'{r.last_casing_size_in}" @ {r.last_casing_depth_m} m'
            if r.last_casing_size_in is not None and r.last_casing_depth_m is not None
            else (f'{r.last_casing_size_in}"' if r.last_casing_size_in is not None else "")
        )
        lead_row = lead_lag_by_report.get(r.id, {})
        schedule_row = lag_by_report.get(r.id, {})
        r_tot_h, r_act_h = r_tb.activity_hours_reconciled()
        _, r_alloc_h = r_tb.allocation_hours_reconciled()
        r_tot_d, r_alloc_d = r_tb.allocation_days_reconciled()
        daily_rollup.append(
            {
                "id": r.id,
                "report_id": r.id,
                "report_date": str(r.report_date),
                "period_start_at": r.period_start_at.isoformat() if r.period_start_at else None,
                "period_end_at": r.period_end_at.isoformat() if r.period_end_at else None,
                "report_no": r.report_no_text,
                "day_number": r.day_number,
                "actual_days": None if attributed_selection else _num(getattr(r, "_actual_days", None)),
                "actual_hours": None if attributed_selection else _num(getattr(r, "_actual_hours", None)),
                "lead_days": lead_row.get("lead_days"),
                "lead_hours": lead_row.get("lead_hours"),
                "planned_considered_hours": lead_row.get("planned_considered_hours"),
                "planned_adjusted_hours": lead_row.get("planned_adjusted_hours"),
                "slow_progress_hours": lead_row.get("slow_progress_hours"),
                "lead_comparison": lead_row.get("comparison", "on"),
                "lead_basis": lead_row.get("basis", ""),
                "lead_provisional": bool(lead_row.get("provisional", r.status not in ("submitted", "approved"))),
                "lead_logged_hours": lead_row.get("logged_hours"),
                "lead_unaccounted_hours": lead_row.get("unaccounted_hours"),
                "lead_unplanned_hours": lead_row.get("unplanned_hours"),
                "lead_planned_overrun_hours": lead_row.get("planned_overrun_hours"),
                "schedule_position_days": schedule_row.get("schedule_position_days"),
                "scope": r.scope,
                "report_type": r.report_type,
                "status": r.status,
                "reopened": bool(r.reopened_at),
                "extraction_status": r.extraction_status,
                "rig_code": r.rig_code_snapshot or rig_code,
                "hole_section": section_key,
                "depth_start_m": _num(day_md_start),
                "depth_end_m": _num(day_md_end),
                "tvd_start_m": _num(day_tvd_start),
                "tvd_m": _num(day_tvd_end),
                "tvd_source": "" if attributed_selection else r.tvd_source,
                "bit_depth_m": _num(day_bit_depth),
                "progress_m": _num(day_progress),
                "mud_type": r.mud_type,
                "mud_weight_ppg": _num(r.mud_weight_ppg),
                "mud_viscosity_sec": _num(r.mud_viscosity_sec),
                "last_casing": r_casing,
                "rotating_hours": _num(day_rotation),
                "rop_m_per_hr": _num(r_rop),
                "blocks_count": len(r_blocks),
                "block_count": len(r_blocks),
                "survey_count": sum(1 for s in surveys_raw if s.report_id == r.id),
                "logged_hours": float(r_tot_h),
                "logged_days": float(r_tot_d),
                "cum_days": days_float(scope_cum_minutes[r.scope]),
                "planned_hours": float(r_act_h["Planned"]),
                "upa_hours": float(r_act_h["UPA"]),
                "npt_hours": float(r_act_h["NPT"]),
                "pt_hours": float(r_alloc_h["PT"]),
                "alloc_upa_hours": float(r_alloc_h["UPA"]),
                "alloc_npt_hours": float(r_alloc_h["NPT"]),
                "pt_days": float(r_alloc_d["PT"]),
                "alloc_upa_days": float(r_alloc_d["UPA"]),
                "alloc_npt_days": float(r_alloc_d["NPT"]),
                "sp_hours": hours_float(r_tb.sp_minutes),
                "sp_days": days_float(r_tb.sp_minutes),
                "legacy_sp_hours": hours_float(r_tb.legacy_sp_minutes),
                "productive_pct": pct_float(r_tb.productive_minutes, r_tb.logged_minutes, places=2),
                "unaccounted_hours": hours_float(r_tb.unaccounted_minutes),
                "lag_days": day_lag,
                "pob_count": r.pob_count,
                "current_status": r.current_status,
                "operation_summary": r.operation_summary,
                "forward_plan": r.forward_plan,
                "hse_summary": r.hse_summary,
            }
        )

    cum_minutes = total_tb.logged_minutes
    path_keys = sorted(path_logged_minutes, key=lambda key: (key[0], key[1] is None, key[1] or ""))
    path_minutes = {str(i): path_logged_minutes[key] for i, key in enumerate(path_keys)}
    _, path_days = reconcile_days(path_minutes, list(path_minutes), total_minutes=cum_minutes)
    _, path_hours = reconcile_hours(path_minutes, list(path_minutes), total_minutes=cum_minutes)
    path_breakdown = [
        {
            "scope": sc,
            "path_id": branch,
            "logged_minutes": path_minutes[str(i)],
            "logged_hours": float(path_hours[str(i)]),
            "logged_days": float(path_days[str(i)]),
        }
        for i, (sc, branch) in enumerate(path_keys)
    ]
    total_logged_h_dec, tot_act_h = total_tb.activity_hours_reconciled()
    total_logged_h = float(total_logged_h_dec)
    ordered_ptnpt = sorted(
        pt_npt_groups.values(),
        key=lambda g: (-g["tb"].alloc_npt_minutes, -g["tb"].alloc_upa_minutes, -g["tb"].logged_minutes),
    )
    ptnpt_keys = [str(i) for i in range(len(ordered_ptnpt))]
    ptnpt_min_map = {str(i): g["tb"].logged_minutes for i, g in enumerate(ordered_ptnpt)}
    _, ptnpt_days_map = reconcile_days(ptnpt_min_map, ptnpt_keys, total_minutes=cum_minutes)
    _, ptnpt_hours_map = reconcile_hours(ptnpt_min_map, ptnpt_keys, total_minutes=cum_minutes)
    ptnpt_shares_map = reconcile_pcts(ptnpt_min_map, ptnpt_keys, places=2)
    pt_npt_rows = []
    for idx, grp in enumerate(ordered_ptnpt, 1):
        gk = str(idx - 1)
        gtb: TimeBreakdown = grp["tb"]
        tot_h = float(ptnpt_hours_map[gk])
        tot_d = float(ptnpt_days_map[gk])
        _, g_alloc_h = reconcile_hours(gtb.allocation_map, ("PT", "UPA", "NPT"), target_total_hours=ptnpt_hours_map[gk])
        _, g_alloc_d = reconcile_days(gtb.allocation_map, ("PT", "UPA", "NPT"), target_total_days=ptnpt_days_map[gk])
        share = float(ptnpt_shares_map[gk])
        # Consistent allocation-axis denominator (alloc_npt_minutes), matching row numerator.
        npt_share = (
            pct_float(gtb.alloc_npt_minutes, total_tb.alloc_npt_minutes, places=2)
            if total_tb.alloc_npt_minutes and gtb.alloc_npt_minutes
            else 0.0
        )
        pt_npt_rows.append(
            {
                "id": f"ptnpt-{idx}",
                "scope": grp["scope"],
                "classification": grp["classification"],
                "allocation": grp["allocation"],
                "agency": grp["agency"],
                "responsible_party": grp["agency"],
                "phase": grp["phase"],
                "operation": grp["operation"],
                "code": grp["npt_code"],
                "cause": grp["cause"],
                "cause_code": grp["cause_code"],
                "pt_hours": float(g_alloc_h["PT"]),
                "upa_hours": float(g_alloc_h["UPA"]),
                "npt_hours": float(g_alloc_h["NPT"]),
                "pt_days": float(g_alloc_d["PT"]),
                "upa_days": float(g_alloc_d["UPA"]),
                "npt_days": float(g_alloc_d["NPT"]),
                "sp_hours": hours_float(gtb.sp_minutes),
                "sp_days": days_float(gtb.sp_minutes),
                "legacy_sp_hours": hours_float(gtb.legacy_sp_minutes),
                "hours": tot_h,
                "days": tot_d,
                "total_hours": tot_h,
                "share_pct": share,
                "pct_of_total": share,
                "pct_of_npt": npt_share,
                "events": grp["events"],
                "sample_reason": grp["sample_reason"],
            }
        )

    ordered_phases = list(phase_groups.values())
    phase_keys = [str(i) for i in range(len(ordered_phases))]
    phase_min_map = {str(i): pg["tb"].logged_minutes for i, pg in enumerate(ordered_phases)}
    _, phase_days_map = reconcile_days(phase_min_map, phase_keys, total_minutes=cum_minutes)
    _, phase_hours_map = reconcile_hours(phase_min_map, phase_keys, total_minutes=cum_minutes)
    phase_rows = []
    for idx, pg in enumerate(ordered_phases, 1):
        pk = str(idx - 1)
        ptb: TimeBreakdown = pg["tb"]
        p_rop = compute_rop(pg["rop_foot"], pg["rop_rot"]) if pg["rop_rot"] > 0 else None
        p_days = float(phase_days_map[pk])
        p_hours = float(phase_hours_map[pk])
        _, p_act_h = reconcile_hours(ptb.activity_map, ("Planned", "UPA", "NPT"), target_total_hours=phase_hours_map[pk])
        _, p_alloc_h = reconcile_hours(ptb.allocation_map, ("PT", "UPA", "NPT"), target_total_hours=phase_hours_map[pk])
        _, p_alloc_d = reconcile_days(ptb.allocation_map, ("PT", "UPA", "NPT"), target_total_days=phase_days_map[pk])
        phase_rows.append(
            {
                "id": f"phase-{idx}",
                "phase": pg["phase"],
                "hole_section": pg["hole_section"],
                "scope": pg["scope"],
                "path_id": pg["path_id"],
                "section_instance_id": pg["section_instance_id"],
                "reports": pg["reports"],
                "events": pg["events"],
                "start_md_m": _num(pg["start_md_m"]),
                "end_md_m": _num(pg["end_md_m"]),
                "max_md_m": _num(pg["end_md_m"]),
                "end_tvd_m": _num(pg["end_tvd_m"]),
                "max_tvd_m": _num(pg["end_tvd_m"]),
                "footage_m": _num(pg["footage_m"]) or 0.0,
                "logged_hours": p_hours,
                "total_hours": p_hours,
                "days": p_days,
                "total_days": p_days,
                # Activity type axis
                "planned_hours": float(p_act_h["Planned"]),
                "upa_hours": float(p_act_h["UPA"]),
                "npt_hours": float(p_act_h["NPT"]),
                # Allocation axis (PT + alloc_upa + alloc_npt == logged; SP subset of PT)
                "pt_hours": float(p_alloc_h["PT"]),
                "alloc_upa_hours": float(p_alloc_h["UPA"]),
                "alloc_npt_hours": float(p_alloc_h["NPT"]),
                "pt_days": float(p_alloc_d["PT"]),
                "alloc_upa_days": float(p_alloc_d["UPA"]),
                "alloc_npt_days": float(p_alloc_d["NPT"]),
                "sp_hours": hours_float(ptb.sp_minutes),
                "sp_days": days_float(ptb.sp_minutes),
                "productive_hours": hours_float(ptb.productive_minutes),
                "productive_pct": pct_float(ptb.productive_minutes, ptb.logged_minutes, places=2),
                "npt_pct": pct_float(ptb.npt_minutes, ptb.logged_minutes, places=2),
                "rotating_hours": _num(pg["rot_hours"]) if pg["rot_hours"] > 0 else None,
                "rop_m_per_hr": _num(p_rop),
            }
        )

    report_no_map = {r.id: r.report_no_text or "" for r in reports}
    survey_rows = [
        {
            "id": s.id,
            "report_id": s.report_id or "",
            "station_no": idx,
            "report_date": str(report_date_map.get(s.report_id or "", "")),
            "report_no": report_no_map.get(s.report_id or "", ""),
            "scope": s.scope,
            "path_id": s.path_id,
            "section_instance_id": s.section_instance_id,
            "md_m": _num(s.md_m),
            "tvd_m": _num(s.tvd_m),
            "inc_deg": _num(s.inc_deg),
            "azi_deg": _num(s.azi_deg),
            "ns_m": _num(s.ns_m),
            "ew_m": _num(s.ew_m),
            "vsec_m": _num(s.vsec_m),
            "dls_deg_per_30m": _num(s.dls_deg_per_30m),
            "tool": s.tool,
            "source": s.source,
        }
        for idx, s in enumerate(surveys_raw, 1)
    ]

    if attributed_selection:
        selected_blocks = [b for r in reports for b in blocks_by_report.get(r.id, [])]
        start_mds = [b.depth_from_m for b in selected_blocks if b.depth_from_m is not None]
        end_mds = [b.depth_to_m for b in selected_blocks if b.depth_to_m is not None]
        tvds = [b.tvd_to_m for b in selected_blocks if b.tvd_to_m is not None]
        bits = [b.bit_depth_m for b in selected_blocks if b.bit_depth_m is not None]
        auth_mds = []
    else:
        start_mds = [r.depth_start_m for r in reports if r.depth_start_m is not None]
        end_mds = [r.depth_end_m for r in reports if r.depth_end_m is not None]
        tvds = [r.tvd_m for r in reports if r.tvd_m is not None]
        bits = [r.bit_depth_m for r in reports if r.bit_depth_m is not None]
        auth_mds = [r.md_auth_m for r in reports if r.md_auth_m is not None]
    survey_tvds = [s.tvd_m for s in surveys_raw if s.tvd_m is not None]
    mws = [r.mud_weight_ppg for r in reports if r.mud_weight_ppg is not None]
    incs = [s.inc_deg for s in surveys_raw if s.inc_deg is not None]
    dlss = [s.dls_deg_per_30m for s in surveys_raw if s.dls_deg_per_30m is not None]
    pobs = [r.pob_count for r in reports if r.pob_count is not None]
    overall_rop = compute_rop(rop_footage, rop_rot_hours) if rop_rot_hours > 0 else None
    tot_d_dec, tot_act_d = total_tb.activity_days_reconciled()
    _, tot_alloc_h = total_tb.allocation_hours_reconciled()
    _, tot_alloc_d = total_tb.allocation_days_reconciled()
    cum_days_val = float(tot_d_dec)
    opening_md_val = _num(start_mds[0]) if start_mds else None
    closing_md_val = _num(end_mds[-1]) if end_mds else None
    closing_tvd_val = _num(tvds[-1]) if tvds else (_num(survey_tvds[-1]) if survey_tvds else None)
    auth_md_val = _num(auth_mds[-1]) if auth_mds else None

    latest_lag = latest_position["lag_days"] if latest_position else None
    latest_report = max(
        comparison_reports,
        key=lambda r: (str(r.period_end_at or r.report_date), str(r.report_date), str(r.created_at or "")),
        default=None,
    )
    latest_lead = lead_lag_by_report.get(latest_report.id) if latest_report else None
    latest_verified = max(
        (r for r in comparison_reports if r.status in ("submitted", "approved")),
        key=lambda r: (str(r.period_end_at or r.report_date), str(r.report_date)),
        default=None,
    )
    scope_total_lead = None
    scope_total_as_of = None
    if latest_verified is not None:
        scope_total_lead, scope_total_as_of = reports_svc._scope_total_lead_lag(db, latest_verified)
    # Sequence outcome is the realised variance of finished codes (SP label only),
    # kept strictly separate from elapsed schedule position (``lag_days``).
    verified_scopes = {r.scope for r in reports if r.status in analytics.VERIFIED}
    outcomes = []
    for baseline in active_plans:
        if baseline.scope not in verified_scopes:
            continue
        ctx = ledger_contexts.get(baseline.id)
        if ctx is None:
            ctx = reports_svc.preload_ledger_context(db, baseline)
            ledger_contexts[baseline.id] = ctx
        ledger = reports_svc._ledger(db, baseline, **ctx)
        if ledger.totals.realised_variance_days is not None:
            outcomes.append(ledger.totals.realised_variance_days)
    outcome = _num(sum(outcomes)) if outcomes else None

    scopes_present = sorted({r.scope for r in reports} | set(rejected_by_scope.keys()))
    if scope:
        scopes_present = [scope] if (scope in scopes_present or reports) else []
    scope_count = max(1, len(scopes_present)) if not scope else 1
    unit_day = day_unit_label(1, scope_count)
    unit_hour = hour_unit_label(1, scope_count)

    # Separate per-scope sections so Drilling and Completion are never silently
    # merged when ``scope`` is omitted.
    scope_sections = []
    for sc in scopes_present:
        stb = scope_tb.get(sc, TimeBreakdown())
        s_h_dec, s_act_h = stb.activity_hours_reconciled()
        s_d_dec, s_act_d = stb.activity_days_reconciled()
        _, s_alloc_h = stb.allocation_hours_reconciled()
        _, s_alloc_d = stb.allocation_days_reconciled()
        sc_counts = scope_report_counts.get(sc, {})
        scope_sections.append(
            {
                "scope": sc,
                "time_unit_label": "days",
                "hour_unit_label": "hours",
                "rejected_reports": rejected_by_scope.get(sc, 0),
                "kpis": {
                    "total_reports": sc_counts.get("total", 0),
                    "confirmed_reports": sc_counts.get("confirmed", 0),
                    "draft_reports": sc_counts.get("draft", 0),
                    "rejected_reports": rejected_by_scope.get(sc, 0),
                    "total_logged_minutes": stb.logged_minutes,
                    "total_logged_hours": float(s_h_dec),
                    "total_logged_days": float(s_d_dec),
                    "planned_hours": float(s_act_h["Planned"]),
                    "upa_hours": float(s_act_h["UPA"]),
                    "npt_hours": float(s_act_h["NPT"]),
                    "planned_days": float(s_act_d["Planned"]),
                    "upa_days": float(s_act_d["UPA"]),
                    "npt_days": float(s_act_d["NPT"]),
                    "pt_hours": float(s_alloc_h["PT"]),
                    "alloc_upa_hours": float(s_alloc_h["UPA"]),
                    "alloc_npt_hours": float(s_alloc_h["NPT"]),
                    "pt_days": float(s_alloc_d["PT"]),
                    "alloc_upa_days": float(s_alloc_d["UPA"]),
                    "alloc_npt_days": float(s_alloc_d["NPT"]),
                    "sp_hours": hours_float(stb.sp_minutes),
                    "sp_days": days_float(stb.sp_minutes),
                    "legacy_sp_hours": hours_float(stb.legacy_sp_minutes),
                    "unaccounted_hours": hours_float(stb.unaccounted_minutes),
                    "productive_pct": pct_float(stb.productive_minutes, stb.logged_minutes, places=2),
                    "npt_pct": pct_float(stb.npt_minutes, stb.logged_minutes, places=2),
                },
                "daily_rollup": [row for row in daily_rollup if row["scope"] == sc],
                "phase_breakdown": [row for row in phase_rows if row["scope"] == sc],
                "pt_npt_breakdown": [row for row in pt_npt_rows if row["scope"] == sc],
            }
        )

    kpis = {
        "total_reports": len(reports),
        "drilling_reports": sum(1 for r in reports if r.scope == "drilling"),
        "completion_reports": sum(1 for r in reports if r.scope == "completion"),
        "draft_reports": sum(1 for r in reports if r.status in ("draft", "in_review")),
        "rejected_reports": total_rejected,
        "submitted_reports": sum(1 for r in reports if r.status == "submitted"),
        "approved_reports": sum(1 for r in reports if r.status == "approved"),
        "reopened_reports": sum(1 for r in reports if r.reopened_at is not None),
        "awaiting_review": sum(1 for r in reports if r.extraction_status == "needs_review"),
        "total_blocks": len(activities),
        "total_logged_minutes": cum_minutes,
        "total_logged_hours": total_logged_h,
        "total_logged_days": cum_days_val,
        "cum_logged_days": cum_days_val,
        "planned_hours": float(tot_act_h["Planned"]),
        "upa_hours": float(tot_act_h["UPA"]),
        "npt_hours": float(tot_act_h["NPT"]),
        "planned_days_logged": float(tot_act_d["Planned"]),
        "upa_days_logged": float(tot_act_d["UPA"]),
        "npt_days_logged": float(tot_act_d["NPT"]),
        "productive_hours": hours_float(total_tb.productive_minutes),
        "nonproductive_hours": hours_float(total_tb.nonproductive_minutes),
        "productive_pct": pct_float(total_tb.productive_minutes, cum_minutes, places=2),
        "npt_pct": pct_float(total_tb.npt_minutes, cum_minutes, places=2),
        "upa_pct": pct_float(total_tb.upa_minutes, cum_minutes, places=2),
        "sp_pct": pct_float(total_tb.sp_minutes, cum_minutes, places=2),
        "sp_share_of_pt_pct": pct_float(total_tb.sp_minutes, total_tb.pt_minutes, places=2),
        "pt_hours": float(tot_alloc_h["PT"]),
        "alloc_upa_hours": float(tot_alloc_h["UPA"]),
        "alloc_npt_hours": float(tot_alloc_h["NPT"]),
        "pt_days": float(tot_alloc_d["PT"]),
        "alloc_upa_days": float(tot_alloc_d["UPA"]),
        "alloc_npt_days": float(tot_alloc_d["NPT"]),
        "sp_hours": hours_float(total_tb.sp_minutes),
        "sp_days": days_float(total_tb.sp_minutes),
        "legacy_sp_hours": hours_float(total_tb.legacy_sp_minutes),
        "unaccounted_hours": hours_float(total_tb.unaccounted_minutes),
        "time_unit_label": unit_day,
        "hour_unit_label": unit_hour,
        "opening_md_m": opening_md_val,
        "start_md_m": opening_md_val,
        "closing_md_m": closing_md_val,
        "current_md_m": closing_md_val,
        "max_md_m": _num(max(end_mds)) if end_mds else None,
        "closing_tvd_m": closing_tvd_val,
        "current_tvd_m": closing_tvd_val,
        "max_tvd_m": _num(max([*tvds, *survey_tvds])) if (tvds or survey_tvds) else None,
        "md_auth_m": auth_md_val,
        "authorized_md_m": auth_md_val,
        "latest_bit_depth_m": _num(bits[-1]) if bits else None,
        "latest_mud_weight_ppg": _num(mws[-1]) if mws else None,
        "total_footage_m": _num(total_footage) if has_footage else 0.0,
        "total_rotating_hours": _num(total_rot_hours) if total_rot_hours > 0 else 0.0,
        "avg_rop_m_per_hr": _num(overall_rop),
        "planned_days": planned_days_total,
        # Schedule position stays distinct from realised sequence variance (never overwritten).
        "lag_days": latest_lag,
        "schedule_position_days": latest_lag,
        "schedule_position_basis": latest_position.get("elapsed_basis", "") if latest_position else "",
        "schedule_position_source":
            (f"{latest_position['scope']} · " if not scope else "") + latest_position.get("source", "")
            if latest_position else "",
        "lead_lag_hours": latest_lead.get("lead_hours") if latest_lead else None,
        "lead_lag_days": latest_lead.get("lead_days") if latest_lead else None,
        "lead_lag_comparison": latest_lead.get("comparison", "on") if latest_lead else "on",
        "lead_lag_basis": latest_lead.get("basis", "") if latest_lead else "",
        "lead_lag_provisional": bool(latest_lead.get("provisional", False)) if latest_lead else False,
        "lead_lag_report_id": latest_report.id if latest_report else None,
        "lead_lag_report_status": latest_report.status if latest_report else "",
        "lead_lag_scope": latest_report.scope if latest_report else "",
        "lead_lag_as_of": latest_report.period_end_at.isoformat() if latest_report and latest_report.period_end_at else None,
        "actual_days": latest_lead.get("actual_days") if latest_lead else None,
        "actual_hours": latest_lead.get("actual_hours") if latest_lead else None,
        "planned_considered_hours": latest_lead.get("planned_considered_hours") if latest_lead else None,
        "planned_adjusted_hours": latest_lead.get("planned_adjusted_hours") if latest_lead else None,
        "slow_progress_hours": latest_lead.get("slow_progress_hours") if latest_lead else None,
        "lead_logged_hours": latest_lead.get("logged_hours") if latest_lead else None,
        "lead_unaccounted_hours": latest_lead.get("unaccounted_hours") if latest_lead else None,
        "lead_unplanned_hours": latest_lead.get("unplanned_hours") if latest_lead else None,
        "lead_planned_overrun_hours": latest_lead.get("planned_overrun_hours") if latest_lead else None,
        "scope_lead_hours": _num(scope_total_lead.lead_hours) if scope_total_lead else None,
        "scope_lead_days": _num(scope_total_lead.lead_days) if scope_total_lead else None,
        "scope_actual_days": _num(scope_total_lead.actual_days) if scope_total_lead else None,
        "scope_slow_progress_hours": _num(scope_total_lead.slow_progress_hours) if scope_total_lead else None,
        "scope_lead_comparison": scope_total_lead.comparison if scope_total_lead else "on",
        "scope_lead_basis": scope_total_lead.basis if scope_total_lead else "",
        "scope_lead_scope": latest_verified.scope if latest_verified else "",
        "scope_lead_as_of": scope_total_as_of.isoformat() if scope_total_as_of else None,
        "sequence_variance_days": outcome,
        "sequence_variance_basis": "" if attributed_selection else "Finished codes · planned − confirmed hours ÷ 24 (SP label only)",
        "lag_basis": "" if attributed_selection else "schedule position · effective planned cumulative days at checkpoint − elapsed days",
        "survey_count": len(survey_rows),
        "max_inc_deg": _num(max(incs)) if incs else None,
        "max_dls_deg_per_30m": _num(max(dlss)) if dlss else None,
        "latest_pob": pobs[-1] if pobs else None,
    }

    scope_label = scope.title() if scope else ("Drilling & Completion (separate scopes)" if len(scopes_present) > 1 else (scopes_present[0].title() if scopes_present else "Drilling & Completion"))
    return {
        "generated_at": wat_now(),
        "timezone": WAT_TZ_NAME,
        "timezone_label": WAT_LABEL,
        "well_id": well.id,
        "well_code": well.well_code,
        "well_name": well.well_name,
        "rig_code": rig_code,
        "rig_name": rig_name,
        "block_text": block_text,
        "field_site": field_site,
        "customer": customer,
        "uwi": uwi,
        "datum": datum,
        "scope": scope or "",
        "scope_label": scope_label,
        "path_id": path_id,
        "section_instance_id": section_instance_id,
        "path_breakdown": path_breakdown,
        "scopes_present": scopes_present,
        "scope_sections": scope_sections,
        "include_drafts": include_drafts,
        "rejected_reports": total_rejected,
        "time_unit_label": unit_day,
        "hour_unit_label": unit_hour,
        "milestone_origins": milestone_origins,
        "first_report_date": reports[0].report_date if reports else None,
        "last_report_date": reports[-1].report_date if reports else None,
        "latest_status": latest_status,
        "latest_hole_section": latest_section,
        "last_casing": last_casing,
        "latest_mud": latest_mud,
        "latest_bha": latest_bha,
        "kpis": kpis,
        "activities": activities,
        "daily_rollup": daily_rollup,
        "pt_npt_breakdown": pt_npt_rows,
        "phase_breakdown": phase_rows,
        "surveys": survey_rows,
    }
