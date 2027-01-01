"""WSIQ-23, with synthetic cost data and an isolated advisory store."""
from decimal import Decimal as D
from types import SimpleNamespace as Obj

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session


def summary(code="A", currency="USD", actual=100):
    well = Obj(id=code, well_code=code, well_name=code, rig_code="rig", rig_name="rig",
               status="active", config_status="ready")
    totals = Obj(
        currency=currency, actual=D(actual), actual_including_lih=D(actual), raw_actual=D(actual),
        services=D(actual), consumables=D(0), tangibles=D(0), other_expenses=D(0), npt=D(0), upa=D(0),
        planned=D(8000), balance=D(8000 - actual), used_percent=D("1.25"), actual_days=D(2),
        planned_days=D(10), recorded_days=2, average_per_day=D(50), actual_days_basis="recorded",
        sheets=2, submitted_sheets=2, draft_sheets=0, first_day=None, last_day=None, has_adjustment=False,
        lih_cost=D(0), lih_entries=0, lih_line_count=0, has_any_reconciliation=False,
        has_mud_reconciliation=False, has_cost_reconciliation=False, total_reconciliation_adjustment=D(0),
        adjusted_planned=None, adjusted_balance=None,
    )
    forecast = Obj(calculation_state="projected", currency=currency, forecast_final_cost=D(600), planned_final_cost=D(8000),
                   forecast_over_budget=False, forecast_variance=D(-7400), run_rate=D(50),
                   remaining_planned_days=D(10), basis="recorded", available=True, note="budget-only note")
    line = Obj(cost_group="Services", item_name="Service", planned=D(8000), is_planned=True,
               actual_to_date=D(actual), is_group_total=False)
    return Obj(well=well, totals=totals, forecast=forecast, out_of_scope=None, afes=[], budget_lines=[line])


def test_direct_answers_keep_actuals_and_filter_plan(monkeypatch):
    from app.services import assistant
    record = summary()
    monkeypatch.setattr(assistant, "_find_well", lambda *_: record.well)
    monkeypatch.setattr(assistant, "_summary_for", lambda *_: record)
    for helper in (assistant._answer_cost_position, assistant._answer_forecast):
        limited = helper(None, "org", "A", {"daily-cost:read"}).model_dump_json()
        assert "USD 600" in limited
        assert all(text not in limited for text in ("8,000", "7,900", "7,400", "1.25%", "budget-only note", "Unbudgeted"))
        assert "8,000" in helper(None, "org", "A", {"daily-cost:read", "afe:read"}).model_dump_json()


@pytest.mark.parametrize("currency", ["USD", "NGN"])
def test_comparison_context_hides_derived_afe_delta(monkeypatch, currency):
    from app.services import ai_context
    records = {"A": summary(), "B": summary("B", currency, 400)}
    monkeypatch.setattr(ai_context.daily_cost_service, "well_cost_summary",
                        lambda db, org, key, **kw: records[key])
    wells = [r.well for r in records.values()]
    for allowed in (False, True):
        result = ai_context.build_well_comparison(None, "org", wells,
            capabilities={"daily-cost:read", "afe:read"} if allowed else {"daily-cost:read"})
        assert ("Actual/AFE" in result.context_block) is allowed
        assert ("8,000" in result.context_block) is allowed
        assert ("8,000" in result.prose) is allowed
        assert ("8,000" in str(result.tables)) is allowed


def test_guide_tools_filter_model_inputs(monkeypatch):
    from app.services import daily_cost, cost_intelligence
    from app.services.ai import tools
    record = summary()
    monkeypatch.setattr(tools, "_resolve_or_ambiguous", lambda *_: record.well)
    monkeypatch.setattr(daily_cost, "well_cost_summary", lambda *a, **kw: record)
    detail = Obj(well=Obj(well_id="A", well_code="A", currency="USD", status="active",
                          actual_amount=100, actual_days=2, afe_amount=8000, utilisation_percent=1.25,
                          planned_days=10, score=50, band="OK", forecast=None), findings=[])
    monkeypatch.setattr(cost_intelligence, "well_detail", lambda *a, **kw: detail)
    for allowed in (False, True):
        caps = {"daily-cost:read", "cost-intelligence:read"}
        if allowed:
            caps.add("afe:read")
        ctx = tools.ToolContext(None, "org", None, frozenset(caps))
        cost = tools._daily_cost_summary(ctx, tools.WellCostArgs(query="A"))["records"][0]
        review = tools._cost_intelligence(ctx, tools.CostIntelligenceArgs(query="A"))["records"][0]
        assert cost["actual"] == "100" and review["actual_amount"] == 100
        for key in ("planned", "balance", "used_percent", "adjusted_planned", "adjusted_balance"):
            assert (key in cost) is allowed
        for key in ("afe_amount", "utilisation_percent", "findings", "forecast"):
            assert (key in review) is allowed


def test_advice_audience_precedes_counts_and_detail_actions():
    from app.services.advisory import service
    from app.models import AdviceRecord, AdviceDismissal

    engine = create_engine("sqlite://")
    for model in (AdviceRecord, AdviceDismissal):
        model.__table__.create(engine)
    with Session(engine) as db:
        for key, audience, org in (("public", "", "one"), ("restricted", "daily-cost:read", "one"),
                                   ("foreign", "", "two")):
            db.add(AdviceRecord(id=key, organization_id=org, subject_type="daily_sheet",
                                summary=key, dedupe_key=key, audience_permission=audience))
        db.commit()
        reader = Obj(id="u", organization_id="one", roles=[Obj(is_owner=False, permissions=[Obj(key="assistant:read")])])
        items, total = service.list_advice(db, "one", reader, limit=1)
        assert total == 1 and items[0].id == "public"
        assert service.get_advice(db, "one", "restricted", reader) is None
        with pytest.raises(LookupError):
            service.dismiss_advice(db, "one", reader, "restricted")
        with pytest.raises(LookupError):
            service.explain_advice(db, "one", reader, "restricted", use_ai=False)
        reader.roles[0].permissions.append(Obj(key="daily-cost:read"))
        assert service.list_advice(db, "one", reader, limit=1)[1] == 2
        assert service.get_advice(db, "one", "restricted", reader)
        reader.roles[0].is_owner = True
        assert service.get_advice(db, "two", "foreign", reader) is None
