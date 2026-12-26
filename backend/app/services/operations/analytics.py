"""Operations-only metrics. Register counts include drafts; performance requires submission."""

import itertools
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.time import as_wat
from app.domain.operations.accounting import (
    TimeBreakdown,
    day_unit_label,
    days_float,
    hour_unit_label,
    hours_float,
    is_npt_either,
    pct_float,
    summarise_blocks,
)
from app.domain.operations.durations import utc
from app.domain.operations import schedule, sequence
from app.domain.operations.metrics import compute_rop, penetration, period_balance
from app.models.operations import (
    OpsActivityBlock,
    OpsDailyReport,
    OpsPlanItem,
    OpsPlanVersion,
    OpsSettings,
)
from app.models.rig_well import Well
from app.services.operations.plans import active_plan
from app.services.operations.scope import available

VERIFIED = ("submitted", "approved")


def _blocks(db, org, reports):
    by_report = defaultdict(list)
    for b in db.scalars(
        select(OpsActivityBlock)
        .where(
            OpsActivityBlock.organization_id == org,
            OpsActivityBlock.report_id.in_([r.id for r in reports]),
            OpsActivityBlock.is_deleted.is_(False),
        )
        .order_by(OpsActivityBlock.sequence_no)
    ):
        by_report[b.report_id].append(b)
    return by_report


def report_hours(rows, report_type, period_minutes):
    """Hours and reconciled days for one report via ``accounting.TimeBreakdown``.

    Both axes are returned separately so they can never disagree with the
    Operation Summary or Elapsed Time pages:
      * Activity type: ``planned_hours``, ``upa_hours``, ``npt_hours`` (sum to ``logged_hours``).
      * Allocation: ``pt_hours``, ``alloc_upa_hours``, ``alloc_npt_hours`` (sum to ``logged_hours``;
        legacy ``allocation='SP'`` folds into ``pt_hours`` and appears in ``legacy_sp_hours``).
      * ``sp_hours`` is a strictly non-additive subset of ``pt_hours``.
    """
    raw_logged = sum(int(b.duration_minutes or 0) for b in rows)
    tb = summarise_blocks(rows, unaccounted_minutes=period_balance(report_type, period_minutes, raw_logged))
    tot_h_act, act_h = tb.activity_hours_reconciled()
    tot_h_alloc, alloc_h = tb.allocation_hours_reconciled()
    tot_d, alloc_d = tb.allocation_days_reconciled()
    return {
        "logged_hours": float(tot_h_act),
        "logged_days": float(tot_d),
        "planned_hours": float(act_h["Planned"]),
        "upa_hours": float(act_h["UPA"]),
        "npt_hours": float(act_h["NPT"]),
        "pt_hours": float(alloc_h["PT"]),
        "alloc_upa_hours": float(alloc_h["UPA"]),
        "alloc_npt_hours": float(alloc_h["NPT"]),
        "pt_days": float(alloc_d["PT"]),
        "alloc_upa_days": float(alloc_d["UPA"]),
        "alloc_npt_days": float(alloc_d["NPT"]),
        "sp_hours": hours_float(tb.sp_minutes),
        "sp_days": days_float(tb.sp_minutes),
        "legacy_sp_hours": hours_float(tb.legacy_sp_minutes),
        "productive_hours": hours_float(tb.productive_minutes),
        "unaccounted_hours": hours_float(tb.unaccounted_minutes),
    }


def _gaps(db, org, wells, reports, scope, date_from, date_to):
    """Only expect time logs during dated active programmes, not every configured well's lifetime."""
    cfg = db.scalar(select(OpsSettings).where(OpsSettings.organization_id == org))
    zone = ZoneInfo(cfg.operating_timezone if cfg else "Africa/Lagos")
    boundary = timedelta(hours=cfg.day_boundary_hour if cfg else 0)
    last = min(date_to or datetime.now(zone).date(), (datetime.now(zone) - boundary).date() - timedelta(days=1))
    first = max(date_from or last - timedelta(days=6), last - timedelta(days=30))
    seen = {(r.well_id, r.scope, r.report_date) for r in reports if r.report_type != "DMR"}
    lookup = {w.id: w for w in wells}
    gaps = []
    plans = db.scalars(
        select(OpsPlanVersion).where(
            OpsPlanVersion.organization_id == org,
            OpsPlanVersion.well_id.in_(lookup),
            OpsPlanVersion.is_deleted.is_(False),
            OpsPlanVersion.status == "active",
            OpsPlanVersion.planned_start_at.is_not(None),
        )
    )
    for p in plans:
        if (scope and p.scope != scope) or not available(lookup[p.well_id], p.scope) or not p.planned_days:
            continue
        a = utc(p.planned_start_at).astimezone(zone) - boundary
        current = max(first, a.date())
        while current <= last and (current - a.date()).days < float(p.planned_days):
            if (p.well_id, p.scope, current) not in seen:
                gaps.append(
                    {
                        "well_code": lookup[p.well_id].well_code,
                        "scope": p.scope,
                        "date": str(current),
                        "reason": "No daily log in active programme",
                    }
                )
            current += timedelta(days=1)
    return sorted(gaps, key=lambda g: (g["date"], g["well_code"]), reverse=True)[:100]


def dashboard(db, organization_id, well_id=None, rig_id=None, date_from=None, date_to=None, scope=None):
    q = select(OpsDailyReport).where(
        OpsDailyReport.organization_id == organization_id,
        OpsDailyReport.is_deleted.is_(False),
        OpsDailyReport.is_current.is_(True),
    )
    well_q = select(Well).where(Well.organization_id == organization_id, Well.is_deleted.is_(False))
    if well_id:
        q = q.where(OpsDailyReport.well_id == well_id)
        well_q = well_q.where(Well.id == well_id)
    if rig_id:
        q = q.where(OpsDailyReport.rig_id == rig_id)
        well_q = well_q.where(Well.rig_id == rig_id)
    if scope:
        q = q.where(OpsDailyReport.scope == scope)
    if date_from:
        q = q.where(OpsDailyReport.report_date >= date_from)
    if date_to:
        q = q.where(OpsDailyReport.report_date <= date_to)
    reports = db.scalars(q.order_by(OpsDailyReport.report_date.desc(), OpsDailyReport.created_at.desc())).all()
    total_tb = TimeBreakdown()
    by_code = Counter()
    by_agency = Counter()
    trends: dict = defaultdict(TimeBreakdown)
    periods = unaccounted = gain = hours = 0
    verified_well_ids: set[str] = set()
    verified_scopes: set[str] = set()
    blocks = _blocks(db, organization_id, reports)
    for report in reports:
        rows = blocks[report.id]
        minutes = sum(b.duration_minutes for b in rows)
        report._blocks = rows
        report._total_block_minutes = minutes
        report._unaccounted_minutes = period_balance(report.report_type, report.period_minutes, minutes)
        if report.status not in VERIFIED or (report.report_type == "DMR" and not rows):
            continue
        verified_well_ids.add(report.well_id)
        verified_scopes.add(report.scope)
        periods += report.period_minutes
        unaccounted += report._unaccounted_minutes
        if report.scope != "completion":
            g, h = penetration(report, rows)
            if h:
                gain += g
                hours += h
        day_tb = summarise_blocks(rows)
        total_tb.merge(day_tb)
        trends[report.report_date].merge(day_tb)
        for b in rows:
            if is_npt_either(b):
                by_code[b.operation_snapshot or "Uncoded"] += b.duration_minutes
                by_agency[b.responsible_party or "Not assigned"] += b.duration_minutes
    total = total_tb.logged_minutes
    counts = Counter(r.status for r in reports)
    completion_progress = None
    lag = None
    lag_basis = ""
    lag_source = ""
    seq_var_days = None
    seq_var_basis = ""
    lead_lag = None
    scope_lead_lag = None
    if well_id and scope:
        # Single time_depth() call reused for both lag_series and lead_lag_series.
        td, td_contexts = time_depth(db, organization_id, well_id, scope, _return_contexts=True)
        report_id_set = {r.id for r in reports}
        recorded = {row["report_id"]: row for row in td["lag_series"] if row["report_id"] in report_id_set}
        ordered = [recorded[r.id] for r in reports if r.id in recorded]
        lag = ordered[0]["lag_days"] if ordered else None
        lag_basis = ordered[0].get("elapsed_basis", "") if ordered else ""
        lag_source = ordered[0].get("source", "") if ordered else ""
        if scope == "completion":
            latest = next((r for r in reports if r.status in VERIFIED), None)
            if latest:
                completion_progress = next((
                    snap for programme in td["completion_programmes"]
                    for snap in programme["snapshots"] if snap["report"] == latest.id
                ), None)
            row = recorded.get(latest.id) if latest else None
            point = next((a for a in td["actual"] if latest and a["report_id"] == latest.id), None)
            lag = row["lag_days"] if row else None
            lag_source = ""
            if not latest:
                lag_basis = "No submitted or approved completion report in selected dates"
            elif row:
                lag_basis = f"{latest.report_date} · {row['baseline']} · activity {point['activity_no']}"
                lag_source = f"{row['source']} · {row['elapsed_basis']}"
            elif not td["plan"] and not latest.baseline_plan_id:
                lag_basis = "Activate a completion programme"
            elif not point:
                lag_basis = "Check completion start against report cut-off"
            elif point["basis"] == schedule.BASIS_FIRST_REPORT:
                lag_basis = "Set completion start or programme start"
            else:
                lag_basis = "Confirm the completed activity or link its closure to a report"
        from app.services.operations import reports as reports_svc

        active_baseline = active_plan(db, organization_id, well_id, scope)
        if active_baseline is not None:
            ctx = td_contexts.get(active_baseline.id) or {}
            ledger = reports_svc._ledger(db, active_baseline, **ctx)
            if ledger.totals.realised_variance_days is not None:
                seq_var_days = float(ledger.totals.realised_variance_days)
                seq_var_basis = "Finished codes · planned − confirmed hours ÷ 24 (SP label only)"
        lead_rows = {row["report_id"]: row for row in td.get("lead_lag_series", []) if row["report_id"] in report_id_set}
        latest_report = next((r for r in reports if r.id in lead_rows), None)
        lead_lag = lead_rows.get(latest_report.id) if latest_report is not None else None
        if latest_report is not None:
            scope_reading, scope_as_of = reports_svc._scope_total_lead_lag(db, latest_report)
            if scope_reading is not None:
                scope_lead_lag = scope_reading.as_dict() | {
                    "as_of": scope_as_of.isoformat() if scope_as_of is not None else None,
                    "provisional": False,
                }
    wells = db.scalars(well_q).all()
    # The well picture on the dashboard: current depth from the latest report,
    # casing seats and surveys exactly as the Well Path page reads them.
    from app.services.operations import well_path as well_path_svc

    drawn_well = None
    if well_id and scope:
        drawn = well_path_svc.well_path(db, organization_id, well_id, scope)
        drawn_well = {
            "well_id": drawn["well_id"],
            "well_code": drawn["well_code"],
            "well_name": drawn["well_name"],
            "scope": drawn["scope"],
            "summary": drawn["summary"],
            "sections": drawn["sections"],
            "open_hole": drawn["open_hole"],
            "assumption": drawn["assumption"],
            "is_surveyed": drawn["is_surveyed"],
        }
        # The same numbers the card shows, taken from the drawing's own service so
        # a KPI and its picture can never disagree. ``date_reported`` is the last
        # day with a report inside the selected period, which tells a reader how
        # fresh the depth is.
        last_report = reports[0] if reports else None
        drawn_well["depth"] = {
            "current_md_m": drawn["summary"]["current_md_m"],
            "current_tvd_m": drawn["summary"]["current_tvd_m"],
            "tvd_basis": drawn["summary"]["current_tvd_basis"],
            "bit_depth_m": drawn["summary"]["bit_depth_m"],
            "date_reported": last_report.report_date.isoformat() if last_report else None,
            "report_no": last_report.report_no_text if last_report else None,
            "report_status": last_report.status if last_report else None,
            "basis": drawn["summary"]["depth_basis"],
        }
    tot_h_act, act_h = total_tb.activity_hours_reconciled()
    tot_d_act, act_d = total_tb.activity_days_reconciled()
    _, alloc_h = total_tb.allocation_hours_reconciled()
    _, alloc_d = total_tb.allocation_days_reconciled()
    unit_well_count = 1 if well_id else max(2 if not verified_well_ids else len(verified_well_ids), 1)
    unit_scope_count = 1 if scope else max(len(verified_scopes), 1)
    return {
        "kpis": {
            "completion_progress": completion_progress,
            "total_reports": len(reports),
            "draft_reports": counts["draft"],
            "in_review_reports": counts["in_review"],
            "rejected_reports": counts["rejected"],
            "submitted_reports": counts["submitted"],
            "approved_reports": counts["approved"],
            "reports_awaiting_review": sum(r.extraction_status == "needs_review" for r in reports),
            "total_logged_hours": float(tot_h_act),
            "total_logged_days": float(tot_d_act),
            "planned_hours": float(act_h["Planned"]),
            "planned_days_logged": float(act_d["Planned"]),
            "npt_hours": float(act_h["NPT"]),
            "npt_days_logged": float(act_d["NPT"]),
            "upa_hours": float(act_h["UPA"]),
            "upa_days_logged": float(act_d["UPA"]),
            "unaccounted_hours": hours_float(unaccounted),
            "productive_hours": hours_float(total_tb.productive_minutes),
            "nonproductive_hours": hours_float(total_tb.nonproductive_minutes),
            "allocation_hours": {
                "PT": float(alloc_h["PT"]),
                "UPA": float(alloc_h["UPA"]),
                "NPT": float(alloc_h["NPT"]),
                # Non-additive subset of PT (never added to PT + UPA + NPT).
                "SP": hours_float(total_tb.sp_minutes),
            },
            "allocation_days": {
                "PT": float(alloc_d["PT"]),
                "UPA": float(alloc_d["UPA"]),
                "NPT": float(alloc_d["NPT"]),
                "SP": days_float(total_tb.sp_minutes),
            },
            "legacy_sp_hours": hours_float(total_tb.legacy_sp_minutes),
            "sp_hours_of_pt": hours_float(total_tb.sp_minutes),
            "productive_pct": pct_float(total_tb.productive_minutes, total, places=1),
            "npt_pct": pct_float(total_tb.npt_minutes, total, places=1),
            # Only drilling contributes gain/hours above, so a completion-only view
            # naturally has no rate; the explicit scope check keeps the contract
            # obvious and stops a stray block from ever producing one.
            "avg_rop": None if scope == "completion" or not hours else round(float(gain) / float(hours), 3),
            "lag_days": lag,
            "schedule_position_basis": lag_basis,
            "schedule_position_source": lag_source,
            "sequence_variance_days": seq_var_days,
            "sequence_variance_basis": seq_var_basis,
            "time_unit_label": day_unit_label(unit_well_count, unit_scope_count),
            "hour_unit_label": hour_unit_label(unit_well_count, unit_scope_count),
            "lead_lag_hours": lead_lag.get("lead_hours") if lead_lag else None,
            "lead_lag_days": lead_lag.get("lead_days") if lead_lag else None,
            "lead_lag_comparison": lead_lag.get("comparison", "on") if lead_lag else "on",
            "lead_lag_basis": lead_lag.get("basis", "") if lead_lag else "",
            "lead_lag_provisional": bool(lead_lag.get("provisional", False)) if lead_lag else False,
            "actual_days": lead_lag.get("actual_days") if lead_lag else None,
            "actual_hours": lead_lag.get("actual_hours") if lead_lag else None,
            "planned_considered_hours": lead_lag.get("planned_considered_hours") if lead_lag else None,
            "planned_adjusted_hours": lead_lag.get("planned_adjusted_hours") if lead_lag else None,
            "slow_progress_hours": lead_lag.get("slow_progress_hours") if lead_lag else None,
            "lead_logged_hours": lead_lag.get("logged_hours") if lead_lag else None,
            "lead_unaccounted_hours": lead_lag.get("unaccounted_hours") if lead_lag else None,
            "lead_unplanned_hours": lead_lag.get("unplanned_hours") if lead_lag else None,
            "lead_planned_overrun_hours": lead_lag.get("planned_overrun_hours") if lead_lag else None,
            "lead_legacy_realised_variance_hours": lead_lag.get("legacy_realised_variance_hours") if lead_lag else None,
            "scope_lead_hours": scope_lead_lag.get("lead_hours") if scope_lead_lag else None,
            "scope_lead_days": scope_lead_lag.get("lead_days") if scope_lead_lag else None,
            "scope_actual_days": scope_lead_lag.get("actual_days") if scope_lead_lag else None,
            "scope_slow_progress_hours": scope_lead_lag.get("slow_progress_hours") if scope_lead_lag else None,
            "scope_lead_as_of": scope_lead_lag.get("as_of") if scope_lead_lag else None,
            "lead_lag_label": "per-report Actual Days lead/lag",
            # Retain the existing display meaning of legacy ``lag_days``.
            "label": "schedule position",
            "wells_covered": len({r.well_id for r in reports}),
            "wells_total": sum(
                any(available(w, s) for s in ((scope,) if scope else ("drilling", "completion"))) for w in wells
            ),
            "data_quality_score": round(100 * (periods - unaccounted) / periods, 1) if periods else 0,
        },
        "recent_reports": reports[:10],
        "missing_reports": _gaps(db, organization_id, wells, reports, scope, date_from, date_to),
        "well_visual": drawn_well,
        # The Operations code is what a downtime block is grouped by; ``code``/``name``
        # stay for the existing chart series.
        "npt_by_code": [
            {"code": k, "name": k, "minutes": v, "hours": hours_float(v)} for k, v in by_code.most_common(10)
        ],
        "npt_by_operation": [
            {"operation_code": k, "minutes": v, "hours": hours_float(v)} for k, v in by_code.most_common(10)
        ],
        "npt_by_agency": [
            {"agency": k, "minutes": v, "hours": hours_float(v)} for k, v in by_agency.most_common(10)
        ],
        "daily_trend": [
            {
                "date": d.isoformat(),
                "logged_hours": hours_float(day_tb.logged_minutes),
                "planned_hours": float(day_tb.activity_hours_reconciled()[1]["Planned"]),
                "npt_hours": float(day_tb.activity_hours_reconciled()[1]["NPT"]),
                "upa_hours": float(day_tb.activity_hours_reconciled()[1]["UPA"]),
                "pt_hours": float(day_tb.allocation_hours_reconciled()[1]["PT"]),
                "alloc_upa_hours": float(day_tb.allocation_hours_reconciled()[1]["UPA"]),
                "alloc_npt_hours": float(day_tb.allocation_hours_reconciled()[1]["NPT"]),
                "sp_hours": hours_float(day_tb.sp_minutes),
            }
            for d, day_tb in sorted(trends.items())
        ],
    }


def planned_at_depth(points, depth):
    """Interpolate between measured targets. A plateau has no unique inverse."""
    candidates = set()
    for point in points:
        if point["depth_m"] == depth:
            candidates.add(point["cum_days"])
    for a, b in itertools.pairwise(points):
        lo, hi = a["depth_m"], b["depth_m"]
        if lo is not None and hi is not None and min(lo, hi) < depth < max(lo, hi):
            candidates.add(a["cum_days"] + (b["cum_days"] - a["cum_days"]) * (depth - lo) / (hi - lo))
    return next(iter(candidates)) if len(candidates) == 1 else None


def _recorded_lag_from_time_depth(db, organization_id, well_id, scope, report_ids):
    """Schedule position per report, retained as a separately named secondary reading."""
    series = time_depth(db, organization_id, well_id, scope)["lag_series"]
    included = set(report_ids)
    return {row["report_id"]: row for row in series if row["report_id"] in included}


def _recorded_lead_lag_from_time_depth(db, organization_id, well_id, scope, report_ids):
    """Actual Days lead/lag per confirmed report, as-of each period end."""
    series = time_depth(db, organization_id, well_id, scope).get("lead_lag_series", [])
    included = set(report_ids)
    return {row["report_id"]: row for row in series if row["report_id"] in included}


def completion_checkpoints(reports, baseline, ledger):
    """Resolve one programme at verified report cut-offs, without editing signed reports.

    A reviewer can attribute a late close to a particular report. Never apply a
    linked close to an earlier report or to a withdrawn/superseded revision.
    """
    history = sorted(
        (r for r in reports if r.period_end_at and (
            r.baseline_plan_id == baseline.id or (not r.baseline_plan_id and baseline.status == "active")
        )),
        key=lambda r: (utc(r.period_end_at), r.report_date, r.id),
    )
    codes = {c.item_id: c for c in ledger.codes if c.state != sequence.SKIPPED}
    seen = set()
    result = {}
    last = None
    for report in history:
        seen.add(report.id)
        explicit = codes.get(report.completed_plan_item_id)
        if explicit is not None:
            last = explicit
        chosen = last
        source = schedule.CHECKPOINT_CONFIRMED if explicit else "previous confirmed completion activity"
        for code in codes.values():
            if code.closed_at is None or (chosen and code.sequence_no <= chosen.sequence_no):
                continue
            if code.closed_by_report_id:
                eligible = code.closed_by_report_id in seen
            else:
                eligible = utc(code.closed_at) <= utc(report.period_end_at) or (
                    code.close_source == sequence.CLOSE_SYSTEM_OVERRUN
                    and f"(report {report.id})" in (code.close_note or "")
                )
            if eligible:
                chosen = code
                source = "confirmed completion sequence"
        if chosen:
            result[report.id] = (chosen.item_id, source)
            last = chosen
    return result


def time_depth(db, organization_id, well_id, scope="drilling", *, _return_contexts: bool = False):
    reports = db.scalars(
        select(OpsDailyReport)
        .where(
            OpsDailyReport.organization_id == organization_id,
            OpsDailyReport.well_id == well_id,
            OpsDailyReport.scope == scope,
            OpsDailyReport.is_deleted.is_(False),
            OpsDailyReport.is_current.is_(True),
            OpsDailyReport.status.in_(VERIFIED),
        )
        .order_by(OpsDailyReport.report_date)
    ).all()
    version = active_plan(db, organization_id, well_id, scope)
    baseline_ids = {r.baseline_plan_id for r in reports if r.baseline_plan_id}
    if version:
        baseline_ids.add(version.id)
    versions = {
        v.id: v
        for v in db.scalars(
            select(OpsPlanVersion).where(
                OpsPlanVersion.id.in_(baseline_ids),
                OpsPlanVersion.organization_id == organization_id,
                OpsPlanVersion.well_id == well_id,
                OpsPlanVersion.scope == scope,
            )
        )
    }
    timelines = defaultdict(list)
    checkpoints = {}
    # The effective curve: the saved cumulative days with skipped activities
    # removed. A saving reaches the schedule here, once, without rewriting the
    # baseline a submitted month was signed against.
    effective = {}
    rows_by_version = defaultdict(list)
    items_by_version = defaultdict(list)
    activity_numbers: dict[str, int] = {}
    for item in db.scalars(
        select(OpsPlanItem)
        .where(OpsPlanItem.organization_id == organization_id, OpsPlanItem.plan_version_id.in_(versions))
        .order_by(OpsPlanItem.sequence_no)
    ):
        items_by_version[item.plan_version_id].append(item)
        days = float(item.cum_planned_days or 0)
        rows_by_version[item.plan_version_id].append(sequence.PlanRow(
            item_id=item.id, sequence_no=item.sequence_no,
            planned_hours=Decimal(str(item.planned_hours)) if item.planned_hours is not None else None,
            skipped=getattr(item, "state", "planned") == "skipped",
        ))
        checkpoints[item.id] = days
        # Completions have no meaningful depth axis: number activities 1..n per
        # plan version (never concatenated across superseded versions).
        activity_no = len(timelines[item.plan_version_id]) + 1
        activity_numbers[item.id] = activity_no
        timelines[item.plan_version_id].append(
            {
                "cum_days": days,
                "depth_m": float(item.target_depth_m) if item.target_depth_m is not None else None,
                "label": item.description,
                "activity_no": activity_no,
                "activity_id": item.id,
            }
        )
    for plan_rows in rows_by_version.values():
        effective.update({item_id: float(days) if days is not None else None
                          for item_id, days in sequence.effective_cum_days(plan_rows).items()})
    plan = timelines[version.id] if version else []
    actual = []
    lag = []
    npt = []
    projection = []
    blocks = _blocks(db, organization_id, reports)
    # Hours per verified report, on exactly the basis the Operation summary
    # prints for the same report (``summary.py``): NPT and UPA by the block's
    # classification, PT by its allocation, and SP as a line allocated SP in full
    # plus the slow-progress hours flagged on any other line. SP therefore sits
    # *inside* the other buckets and is never a fifth share of the day.
    time_allocation_series = [
        {
            "report_id": r.id,
            "report_date": str(r.report_date),
            "report_no": r.report_no_text,
            **report_hours(blocks[r.id], r.report_type, r.period_minutes),
        }
        for r in reports
    ]
    # Preload each version's ledger inputs once, then slice in memory per report
    # cut-off to avoid N+1 database queries.
    from app.domain.operations import milestone
    from app.services.operations import reports as reports_svc
    contexts = {key: reports_svc.preload_ledger_context(db, v) for key, v in versions.items()}
    ledgers = {key: reports_svc._ledger(db, v, **contexts[key]) for key, v in versions.items()}
    well = db.scalar(select(Well).where(Well.organization_id == organization_id, Well.id == well_id))
    completion = scope == "completion"
    progress = {}
    if completion:
        for key, baseline in versions.items():
            progress.update(completion_checkpoints(reports, baseline, ledgers[key]))
        # Keep the original activity numbers across skipped rows.
        plan = [dict(point, cum_days=effective[point["activity_id"]]) for point in plan]
    origin_at = getattr(well, f"{scope}_spud_at", None) if well is not None else None
    lead_lag_series = []
    for r in reports:
        for b in blocks[r.id]:
            if is_npt_either(b):
                npt.append(
                    {
                        "from": (as_wat(b.started_at) or b.started_at).isoformat(),
                        "to": (as_wat(b.ended_at) or b.ended_at).isoformat(),
                        "reason": b.reason or b.narrative[:100],
                    }
                )
        baseline = versions.get(r.baseline_plan_id) or version
        lead_ledger = (
            reports_svc._ledger(
                db,
                baseline,
                confirmed_only=True,
                on_report_id=r.id,
                as_of=r.period_end_at,
                as_of_report_id=r.id,
                **contexts[baseline.id],
            )
            if baseline is not None
            else sequence.build_ledger([], [], sequence.Policy())
        )
        lead_reading = milestone.compute_lead_lag(
            lead_ledger,
            origin=origin_at,
            period_end=r.period_end_at,
        )
        lead_data = lead_reading.as_dict()
        lead_lag_series.append(
            {
                "report_id": r.id,
                "report_date": str(r.report_date),
                **lead_data,
                "provisional": False,
                "baseline": f"{baseline.label} v{baseline.version_no}" if baseline else "",
            }
        )
        # Campaign days are never the sum of the reported time blocks: one basis
        # function owns the order (milestone origin → programme start → first period).
        elapsed_days, basis = schedule.elapsed_from(
            planned_start_at=baseline.planned_start_at if baseline else None,
            scope=r.scope,
            first_period_start=reports[0].period_start_at if reports else None,
            as_of=r.period_end_at,
            origin_at=origin_at,
        )
        if elapsed_days is None:
            continue
        elapsed = float(elapsed_days)
        depth = float(r.depth_end_m) if r.depth_end_m is not None else None
        # compute_rop() itself returns None for completion scope, so the page and
        # the export never render a drilling rate against completion work.
        rop = compute_rop(*penetration(r, blocks[r.id]), scope=r.scope)
        actual.append(
            {
                "cum_days": round(elapsed, 3),
                "depth_m": depth,
                "report_date": str(r.report_date),
                "label": r.report_no_text,
                "report_id": r.id,
                "rop": float(rop) if rop is not None else None,
                "basis": basis,
            }
        )
        checkpoint, source = progress.get(r.id, (None, "")) if completion else (r.completed_plan_item_id, "")
        planned = effective.get(checkpoint)
        shifted = planned is not None and round(checkpoints[checkpoint], 3) != planned
        actual[-1]["activity_no"] = activity_numbers.get(checkpoint)
        if completion and checkpoint:
            actual[-1]["activity_id"] = checkpoint
            point = timelines[baseline.id][activity_numbers[checkpoint] - 1]
            actual[-1]["label"] = point["label"]
        reading = None
        if baseline and basis != schedule.BASIS_FIRST_REPORT:
            depth_plan = None
            if not completion and depth is not None:
                depth_points = [
                    {**p, "cum_days": effective.get(p["activity_id"], p["cum_days"])}
                    for p in timelines[baseline.id]
                ]
                depth_plan = planned_at_depth(depth_points, depth)
            reading = schedule.position(
                rows_by_version[baseline.id],
                checkpoint_item_id=checkpoint,
                checkpoint_basis=source,
                ledger=None if completion else ledgers.get(baseline.id),
                as_of=r.period_end_at,
                confirmed_report_id=r.id,
                elapsed_days=elapsed_days,
                elapsed_basis=basis,
                planned_at_depth=Decimal(str(depth_plan)) if depth_plan is not None else None,
            )
        if reading is not None and reading.known:
            # Lead positive, lag negative — the same sign the UI and guide use, and
            # the same convention the summary and the register print, because the
            # sign comes from ``metrics.lag_days`` through ``schedule.position``.
            lag.append(
                {
                    "report_date": str(r.report_date),
                    "report_id": r.id,
                    # This is the *schedule position*: where the well is against the
                    # programme today, not the hours a finished activity overran.
                    "lag_days": float(reading.days),
                    "schedule_position_days": float(reading.days),
                    "source": reading.checkpoint_basis,
                    "planned_days": float(reading.planned_days) if reading.planned_days is not None else None,
                    "elapsed_days": float(reading.elapsed_days) if reading.elapsed_days is not None else None,
                    "depth_m": depth,
                    "basis": ("confirmed programme activity (skipped activities removed)" if shifted else "confirmed programme activity") if reading.checkpoint_basis == schedule.CHECKPOINT_CONFIRMED else reading.checkpoint_basis,
                    "elapsed_basis": basis,
                    "baseline": f"{baseline.label} v{baseline.version_no}",
                }
            )
    if (
        scope != "completion"
        and actual
        and actual[-1]["depth_m"] is not None
        and actual[-1]["rop"]
        and actual[-1]["rop"] > 0
    ):
        last = actual[-1]
        target = next((p for p in plan if p["depth_m"] is not None and p["depth_m"] > last["depth_m"]), None)
        if target:
            days = (target["depth_m"] - last["depth_m"]) / last["rop"] / 24
            projection = [
                last,
                {"cum_days": round(last["cum_days"] + days, 3), "depth_m": target["depth_m"], "label": "Next deeper target"},
            ]
    # A completion has no depth to plot: report the ordinal basis explicitly so the
    # chart labels activity numbers rather than inventing a depth column.
    if scope == "completion":
        mode = "activity"
    else:
        mode = "depth" if any(row["depth_m"] is not None for row in plan + actual) else "activity"
    result = {
        "mode": mode,
        "plan": plan,
        "actual": actual,
        "npt_bands": npt,
        "milestones": [],
        "lag_series": lag,
        "lead_lag_series": lead_lag_series,
        "time_allocation_series": time_allocation_series,
        "projection": projection,
    }
    if completion:
        from app.services.operations.completion import programmes

        result["completion_programmes"] = programmes(versions, items_by_version, reports, blocks, origin_at, version)
    return (result, contexts) if _return_contexts else result
