"""Run with: PYTHONPATH=backend python -m unittest discover -s backend/checks"""
import unittest
from datetime import datetime, timezone
from decimal import Decimal as D

from app.domain.operations.sequence import Contribution, PlanRow, Policy, build_ledger


class SlowProgressLedgerChecks(unittest.TestCase):
    def test_partial_slow_progress_is_included_not_added(self):
        row = PlanRow(item_id="5", sequence_no=5, planned_hours=D("10"))
        line = Contribution(block_id="line", report_id="day", item_id="5", hours=D("7.5"), slow_progress_hours=D("2"))
        result = build_ledger([row], [line]).codes[0]
        self.assertEqual((result.actual_hours, result.slow_progress_hours, result.balance_hours), (D("7.5"), D("2"), D("2.5")))
        self.assertEqual(result.state, "in_progress")

    def test_drafts_only_count_in_inclusive_view(self):
        row = PlanRow(item_id="5", sequence_no=5, planned_hours=D("10"))
        line = Contribution(block_id="line", report_id="day", item_id="5", hours=D("7.5"), slow_progress_hours=D("2"), confirmed=False)
        self.assertNotEqual(build_ledger([row], [line]).codes[0].slow_progress_hours, D("2"))
        self.assertEqual(build_ledger([row], [line], confirmed_only=False).codes[0].slow_progress_hours, D("2"))

    def test_legacy_sp_is_not_double_counted(self):
        row = PlanRow(item_id="5", sequence_no=5, planned_hours=D("10"))
        line = Contribution(block_id="line", report_id="day", item_id="5", hours=D("3"), allocation="SP")
        result = build_ledger([row], [line]).codes[0]
        self.assertEqual((result.actual_hours, result.slow_progress_hours), (D("3"), D("3")))

    def test_reopen_overrides_auto_close(self):
        line = Contribution(block_id="line", report_id="day", item_id="5", hours=D("12"), slow_progress_hours=D("2"))
        policy = Policy(auto_close=True, auto_confirm_overrun=True)
        auto = PlanRow(item_id="5", sequence_no=5, planned_hours=D("10"))
        reopened = PlanRow(item_id="5", sequence_no=5, planned_hours=D("10"), auto_close_suppressed=True)
        closed = PlanRow(item_id="5", sequence_no=5, planned_hours=D("10"), auto_close_suppressed=True, closed_at=datetime.now(timezone.utc))
        self.assertEqual(build_ledger([auto], [line], policy).codes[0].state, "complete")
        self.assertEqual(build_ledger([reopened], [line], policy).codes[0].state, "overrun_open")
        self.assertEqual(build_ledger([closed], [line], policy).codes[0].state, "complete")


if __name__ == "__main__":
    unittest.main()
