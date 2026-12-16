"""Pure schedule-position contract; intentionally not run during this implementation.

Positive days are a lead, negative days are behind. The sequence outcome is a
separate calculation and must not be substituted for this position.
"""
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from app.domain.operations import schedule, sequence


def _rows():
    return [
        sequence.PlanRow(item_id="a", sequence_no=1, planned_hours=Decimal(24)),
        sequence.PlanRow(item_id="b", sequence_no=2, planned_hours=Decimal(48)),
        sequence.PlanRow(item_id="c", sequence_no=3, planned_hours=Decimal(24)),
    ]


def test_positive_lead_and_negative_lag_are_checkpoint_less_elapsed():
    rows = _rows()
    ahead = schedule.position(rows, checkpoint_item_id="b", elapsed_days=Decimal("2"))
    behind = schedule.position(rows, checkpoint_item_id="b", elapsed_days=Decimal("4"))
    assert ahead.days == Decimal("1.000") and ahead.lead
    assert behind.days == Decimal("-1.000") and behind.lag
    assert ahead.planned_days == Decimal("3.000")


def test_skip_shifts_effective_curve_once_without_changing_saved_baseline():
    rows = _rows()
    before = schedule.position(rows, checkpoint_item_id="c", elapsed_days=Decimal("2"))
    skipped = [rows[0], sequence.PlanRow(item_id="b", sequence_no=2, planned_hours=Decimal(48), skipped=True), rows[2]]
    after = schedule.position(skipped, checkpoint_item_id="c", elapsed_days=Decimal("2"))
    assert before.days == Decimal("2.000")
    assert after.days == Decimal("0.000")
    assert rows[1].planned_hours == Decimal(48)


def test_report_checkpoint_then_deeper_closed_code_then_depth_then_unknown():
    rows = _rows()
    start = datetime(2026, 11, 1, tzinfo=UTC)
    ledger = SimpleNamespace(codes=[
        SimpleNamespace(item_id="c", sequence_no=3, closed_at=start + timedelta(days=3)),
    ])
    early = schedule.position(rows, checkpoint_item_id="a", elapsed_days=Decimal(2), ledger=ledger,
                              as_of=start + timedelta(days=2))
    late = schedule.position(rows, checkpoint_item_id="a", elapsed_days=Decimal(2), ledger=ledger,
                             as_of=start + timedelta(days=4))
    assert early.checkpoint_item_id == "a" and early.checkpoint_basis == schedule.CHECKPOINT_CONFIRMED
    assert late.checkpoint_item_id == "c" and late.checkpoint_basis == schedule.CHECKPOINT_LEDGER
    depth = schedule.position(rows, checkpoint_item_id=None, elapsed_days=Decimal(2),
                              planned_at_depth=Decimal("2.500"))
    assert depth.days == Decimal("0.500") and "measured depth" in depth.checkpoint_basis
    missing = schedule.position(rows, checkpoint_item_id=None, elapsed_days=Decimal(2))
    assert missing.days is None and "no confirmed" in missing.basis


def test_elapsed_basis_ladder_names_each_source():
    start = datetime(2026, 11, 1, tzinfo=UTC)
    end = start + timedelta(days=2, hours=12)
    assert schedule.elapsed_from(origin_at=start, planned_start_at=start + timedelta(days=1), scope="drilling", as_of=end) == (Decimal("2.500"), schedule.BASIS_ACTUAL_DAYS)
    assert schedule.elapsed_from(origin_at=None, planned_start_at=start, scope="drilling", as_of=end) == (Decimal("2.500"), schedule.BASIS_PROGRAMME_START)
    assert schedule.elapsed_from(origin_at=None, planned_start_at=None, scope="completion", first_period_start=start, as_of=end) == (Decimal("2.500"), schedule.BASIS_FIRST_REPORT)
    assert schedule.elapsed_from(origin_at=None, planned_start_at=None, scope="completion", as_of=end) == (None, "")
