"""Completion work earned on verified evidence. Independent of elapsed lag and sequence variance."""
from collections import defaultdict
from decimal import Decimal

from app.core.precision import rounded
from app.domain.operations.durations import utc
from app.domain.operations.milestone import origin_to_utc
from app.domain.operations.sequence import CLOSE_SYSTEM_OVERRUN

ZERO = Decimal(0)
ONE = Decimal(1)


def _number(value):
    return float(rounded(value))


def programmes(versions, items, reports, blocks, origin, active):
    """Separate baselines, including superseded ones. Never join different denominators."""
    by_version = defaultdict(list)
    for report in reports:
        if report.period_end_at:
            key = report.baseline_plan_id or (active.id if active else None)
            by_version[key].append(report)
    result = []
    for key, version in versions.items():
        rows = [i for i in items[key] if i.state != "skipped"]
        hours = sum((i.planned_hours for i in rows), ZERO)
        if not hours:
            continue
        history = sorted(by_version[key], key=lambda r: (utc(r.period_end_at), r.id))
        start = origin_to_utc(origin)
        basis = "Completion start"
        if start is None and version.planned_start_at:
            start = utc(version.planned_start_at)
            basis = "Programme start"
        if start is None:
            basis = "Relative to first report"
            start = min((utc(r.period_start_at) for r in reports if r.period_start_at), default=None)
        result.append(_programme(version, rows, hours, history, blocks, start, basis))
    return sorted(result, key=lambda p: (p["active"], p["version"]), reverse=True)


def _programme(version, rows, hours, history, blocks, start, basis):
    def elapsed(t):
        return Decimal(str((utc(t) - start).total_seconds())) / 3600

    by_id = {i.id: i for i in rows}
    linked = defaultdict(list)
    timed = []
    tasks = []
    total = ZERO
    for item in rows:
        end = total + item.planned_hours
        tasks.append(dict(id=item.id, seq=item.sequence_no, label=item.description,
                          start=_number(total / 24), end=_number(end / 24),
                          weight=_number(item.planned_hours * 100 / hours), cumulative=_number(end * 100 / hours),
                          target=float(item.progress_target) if item.progress_target else None,
                          unit=item.progress_unit))
        total = end
        # A budget overrun may settle the hours ledger. It cannot prove physical completion.
        if item.close_source == CLOSE_SYSTEM_OVERRUN:
            continue
        if item.closed_at and item.closed_by_report_id:
            linked[item.closed_by_report_id].append(item)
        elif item.closed_at:
            timed.append(item)

    timed.sort(key=lambda i: utc(i.closed_at), reverse=True)
    intervals, events, snapshots = [], [], []
    # Observations are cumulative per activity, including when an operation spans reports.
    # A last completed item is evidence for that item only, never for an omitted predecessor.
    for report in history:
        if not start or elapsed(report.period_end_at) < 0:
            continue
        cutoff = elapsed(report.period_end_at)
        for block in blocks[report.id]:
            if not block.started_at or not block.ended_at or block.review_state == "rejected":
                continue
            a, b = elapsed(block.started_at), elapsed(block.ended_at)
            if b <= 0 or b > cutoff or b <= a:
                continue
            kinds = {block.classification, block.allocation}
            kind = "NPT" if "NPT" in kinds else "UPA" if "UPA" in kinds else "Work"
            split = block.timeline_split_state == "split"
            item = None if split else by_id.get(block.timeline_plan_item_id)
            intervals.append(dict(start=_number(max(ZERO, a) / 24), end=_number(b / 24), kind=kind,
                                  item=item.id if item else None, split=split, report=report.id))
            if item and item.progress_target and block.progress_reading is not None and kind == "Work":
                fraction = block.progress_reading / item.progress_target
                text = f"{float(block.progress_reading):g} / {float(item.progress_target):g} {item.progress_unit}"
                events.append((b, item, fraction, text, report))
        closed = list(linked[report.id])
        if report.completed_plan_item_id in by_id:
            closed.append(by_id[report.completed_plan_item_id])
        while timed and utc(timed[-1].closed_at) <= utc(report.period_end_at):
            closed.append(timed.pop())
        for item in closed:
            events.append((cutoff, item, ONE, "Confirmed by report cut-off", report))
        events.append((cutoff, None, None, "", report))

    earned = ZERO
    fractions = {}
    points = []
    current = None
    last = None
    for hour, item, fraction, text, report in sorted(events, key=lambda e: (e[0], e[1] is None)):
        if item is not None:
            previous = fractions.get(item.id, ZERO)
            if fraction < previous or (previous == ONE and fraction == ONE):
                continue
            current = f"{item.sequence_no} · {item.description} · {text}"
            earned += item.planned_hours * (fraction - previous)
            fractions[item.id] = fraction
            if points and last == hour:
                points.pop()
            points.append(dict(day=_number(hour / 24), pct=_number(earned * 100 / hours),
                               label=current, report=report.id))
            last = hour
        else:
            planned = min(hours, hour)
            snapshots.append(dict(report=report.id, date=str(report.report_date), day=_number(hour / 24),
                                  planned=_number(planned * 100 / hours), total=float(hours),
                                  actual=_number(earned * 100 / hours) if fractions else None,
                                  earned=_number(earned) if fractions else None,
                                  gap=_number((earned - planned) * 100 / hours) if fractions else None,
                                  finished=sum(v == ONE for v in fractions.values()), count=len(rows),
                                  latest=current, basis=basis))
    return dict(id=version.id, version=version.version_no, label=version.label,
                active=version.status == "active", tasks=tasks, hours=float(hours), basis=basis,
                intervals=intervals, points=points, snapshots=snapshots)
