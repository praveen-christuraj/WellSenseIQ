"""Small accounting cases independent of the web fixtures."""
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace as Row

from app.domain.cost_intelligence import DayCost, Forecast, combined_outlook
from app.services.closeout_cost import Position, funding, outstanding, scope_days


def test_independent_afe_balances_include_approved_zero_and_reversals():
    assert outstanding({"ph": D(100), "mh": D(100)}, {"ph": D(150)}) == D(100)
    assert outstanding({"ph": D(100)}, {"ph": D(-5)}) == D(105)
    baseline = Row(afe_id="st", standard_currency="USD", total_amount=D(300), tangibles_total=D(80))
    sow = Row(standard_currency="USD", adjusted_total=D(220), adjusted_tangibles_total=D(0))
    assert funding(baseline, {"st": sow}) == (D(220), D(0), sow)
    sow.standard_currency = "EUR"
    assert funding(baseline, {"st": sow}) == (D(300), D(80), None)


def test_same_scope_configuration_is_counted_once_per_occurrence():
    def baseline(key, sections):
        return Row(id=key, afe_id=key, locked_at=1,
                   well_sections=[Row(scope_key=code, total_days=D(5)) for code in sections])
    assert scope_days([baseline("a", ["ph", "mh"]), baseline("b", ["ph", "mh", "st"]),
                       baseline("c", ["complete"])],
                      {"a": "drilling", "b": "drilling", "c": "completion"}) == {
        "drilling": D(15), "completion": D(5),
    }


def test_offsets_cannot_conceal_individual_variances_or_changed_evidence():
    position = Position("USD", codes={"a": "PH", "b": "MH"}, plans={"a": D(50), "b": D(50)},
                        budgets={"a": D(200), "b": D(300)})
    position.booked["a"] = D(100)
    review = position.review()
    assert review["remaining"] == 0 and review["acknowledgement_required"]
    position.source("a", "reconciliation", "invoice", "2")
    assert position.review()["evidence"] != review["evidence"]


def test_closed_and_active_scopes_partial_coverage_and_signed_postings():
    active = Forecast(available=True, estimate=210, remaining_days=5, recent_daily=20)
    assert combined_outlook([active], 680, 900).estimate == 890
    assert combined_outlook([active, Forecast()], 680, 900).estimate is None
    assert DayCost(date.today(), -500, tangibles=-500).posting_only
    mixed = DayCost(date.today(), 530, tangibles=500, other_expenses=30, one_time_expenses=10)
    assert mixed.operational == 20 and not mixed.posting_only
