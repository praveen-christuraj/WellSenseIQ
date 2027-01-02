import os
import tempfile
from decimal import Decimal

_db_path = tempfile.mktemp(suffix=".sqlite3")
# Set TEST_DATABASE_URL (a PostgreSQL URL, as CI does) to run this suite against
# a real server instead of the throwaway SQLite file.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_db_path}"
os.environ["SECRET_KEY"] = "test-only-secret-do-not-deploy-12345"

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.main import app
from app.models import Organization, Permission, Role, User
from well_fixture_helpers import assign_scope_policy, start_scope


PERMISSIONS = [
    *(f"daily-cost:{action}" for action in (
        "read", "create", "update", "delete", "restore", "permanent-delete", "import", "export", "submit", "reopen",
    )),
    *(f"afe:{action}" for action in (
        "read", "create", "update", "delete", "restore", "permanent-delete", "import", "export",
        "estimate", "submit", "review", "approve", "reopen", "sow-adjust", "sow-approve",
    )),
    *(f"rig-well:{action}" for action in (
        "read", "create", "update", "delete", "restore", "permanent-delete", "import", "export", "plan-adjust",
    )),
    *(f"master-data:{action}" for action in (
        "read", "create", "update", "delete", "restore", "permanent-delete", "import", "export",
    )),
    "audit:read",
]


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        for slug in ("north", "south"):
            organization = Organization(slug=slug, name=f"{slug.title()} Energy")
            db.add(organization)
            db.flush()
            permissions = [Permission(organization_id=organization.id, key=key, description=key) for key in PERMISSIONS]
            owner_role = Role(organization_id=organization.id, name="Owner", is_owner=True, permissions=permissions)
            db.add(User(
                organization_id=organization.id,
                email="owner@example.com",
                full_name="Test Owner",
                password_hash=hash_password("correct-password-123"),
                roles=[owner_role],
            ))
        db.commit()
    yield


def login(client: TestClient, organization: str = "north", email: str = "owner@example.com") -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={
        "organization": organization,
        "email": email,
        "password": "correct-password-123",
    })
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _post(client, path, headers, payload, status=201):
    response = client.post(path, headers=headers, json=payload)
    assert response.status_code == status, response.text
    return response.json()


def _setup(client, headers, *, automatic=False, logging_days=0):
    assert client.post("/api/v1/master-data/currencies", headers=headers, json={
        "code": "USD", "name": "US Dollar", "symbol": "$",
    }).status_code == 201
    assert client.post("/api/v1/master-data/uom", headers=headers, json={
        "code": "EA", "name": "Each", "symbol": "ea",
    }).status_code == 201
    hole = _post(client, "/api/v1/master-data/hole-sections", headers, {"code": "17-1/2", "name": "Surface hole"})
    phase = _post(client, "/api/v1/master-data/phases", headers, {"code": "DRILL", "name": "Drilling"})
    phases = [{"phase_id": phase["id"], "days": "10", "remarks": ""}]
    if logging_days:
        logging = _post(client, "/api/v1/master-data/phases", headers, {"code": "LOG", "name": "Logging"})
        phases.append({"phase_id": logging["id"], "days": str(logging_days), "remarks": ""})
    activity = _post(client, "/api/v1/master-data/activities", headers, {"code": "DRL", "name": "Drilling"})
    vendor = _post(client, "/api/v1/master-data/vendors", headers, {
        "vendor_code": "VEND-01", "vendor_name": "Acme Services", "category": "Drilling", "status": "active",
    })
    service = _post(client, "/api/v1/master-data/services", headers, {
        "service_code": "MUD-LOG", "service_name": "Mud logging", "service_category": "Drilling Services",
        "provider_type": "Third Party Services", "vendor_id": vendor["id"], "description": "Wellsite logging crew",
    })
    rig = _post(client, "/api/v1/rig-well/rigs", headers, {"rig_code": "RIG-01", "rig_name": "Rig One", "remarks": ""})
    block = _post(client, "/api/v1/rig-well/blocks", headers, {
        "block_code": "BLOCK-A", "block_name": "Block A", "description": "",
    })
    well = _post(client, "/api/v1/rig-well/wells", headers, {
        "rig_id": rig["id"], "block_id": block["id"], "well_code": "WELL-01", "well_name": "Well One",
        "well_location": "North field", "objective": "Development", "remarks": "",
    })
    assign_scope_policy(client, headers, well["id"], scope="drilling")
    config = client.put(f"/api/v1/rig-well/wells/{well['id']}/configuration", headers=headers, json={
        "depth_unit": "m",
        "sections": [{
            "hole_section_id": hole["id"], "from_depth": "0", "to_depth": "1000", "remarks": "",
            "phases": phases,
        }],
    })
    assert config.status_code == 200, config.text
    transition = client.post(f"/api/v1/rig-well/wells/{well['id']}/transition", headers=headers, json={
        "action": "configure", "remarks": "Plan checked",
    })
    assert transition.status_code == 200, transition.text
    _post(client, "/api/v1/rig-well/sub-activities", headers, {
        "well_id": well["id"], "sub_activity_code": "SA-D1", "sub_activity_name": "Sub activity SA-D1",
        "activity_id": activity["id"], "responsible_party": "Operations team",
        "description": "Execute the planned work step.",
    })
    afe = _post(client, "/api/v1/afe/afes", headers, {
        "rig_id": rig["id"], "well_id": well["id"], "afe_code": "AFE-01", "afe_name": "Drilling AFE",
        "afe_type": "Drilling", "remarks": "",
    }, status=200)
    estimate = client.put(f"/api/v1/afe/afes/{afe['id']}/estimate", headers=headers, json={
        "services": [{
            "client_key": "service-day", "service_id": service["id"], "charging_basis": "Day Rate",
            "hole_section_id": None, "phase_id": None, "currency": "USD", "service_amount": "0",
            "remarks": "", "rates": [{"category": "Operation", "unit_rate": "100"}],
            "scope_rates": [{"hole_section_id": hole["id"], "phase_id": p["phase_id"],
                             "category": "Operation", "unit_rate": str(100 + i * 100)}
                            for i, p in enumerate(phases)] if logging_days else [],
            "charges": [] if automatic else [{"category": "Operation", "quantity": "10", "quantity_unit": "days"}],
            "section_rates": [],
        }],
        "consumables": [], "tangibles": [], "standard_currency": "", "exchange_rates": [],
    })
    assert estimate.status_code == 200, estimate.text
    return {"phases": phases, "hole": hole, "phase": phase, "activity": activity, "service": service, "rig": rig, "well": well, "afe": afe}


def _approve_afe(client, headers, afe_id):
    for action, remarks in (("submit", ""), ("review", ""), ("approve", "Budget authorised")):
        response = client.post(f"/api/v1/afe/afes/{afe_id}/status", headers=headers, json={"action": action, "remarks": remarks})
        assert response.status_code == 200, response.text
    return response.json()


def _service_line(service_id, *, pair_key="sv0", unit_rate="200", quantity="10"):
    """One Day Rate service line — the same entry shape as the AFE estimate."""
    return {
        "pair_key": pair_key,
        "client_key": pair_key,
        "service_id": service_id,
        "charging_basis": "Day Rate",
        "hole_section_id": None,
        "phase_id": None,
        "currency": "USD",
        "service_amount": "0",
        "remarks": "",
        "rates": [{"category": "Operation", "unit_rate": unit_rate}],
        "charges": [{"category": "Operation", "quantity": quantity, "quantity_unit": "days"}],
        "section_rates": [],
    }


def _adjustment_payload(setup, **overrides):
    # The revised entry reworks the entered estimate line: 200/day x 10 days
    # against the entered 100/day x 10 days. Totals derive from these lines.
    payload = {
        "reason": "Extra logging unit added to the scope",
        "sow_summary": "Added one mud logging unit for the intermediate hole",
        "standard_currency": "",
        "exchange_rates": [],
        "services": [_service_line(setup["service"]["id"])],
        "consumables": [],
        "tangibles": [],
    }
    payload.update(overrides)
    return payload


def test_draft_afe_rejects_sow_adjustment():
    client = TestClient(app)
    headers = login(client)
    setup = _setup(client, headers)
    response = client.post(
        f"/api/v1/afe/afes/{setup['afe']['id']}/sow-adjustments", headers=headers, json=_adjustment_payload(setup),
    )
    assert response.status_code == 409, response.text
    assert "Draft" in response.json()["detail"]


def test_sow_adjustment_lifecycle_and_effective_totals():
    client = TestClient(app)
    headers = login(client)
    setup = _setup(client, headers)
    afe_id = setup["afe"]["id"]
    _approve_afe(client, headers, afe_id)

    created = _post(client, f"/api/v1/afe/afes/{afe_id}/sow-adjustments", headers, _adjustment_payload(setup), status=201)
    assert created["revision_number"] == 1
    assert created["status"] == "draft"
    assert Decimal(created["original_services_total"]) == Decimal("1000.00")
    # The adjusted totals derive from the revised lines: 200/day x 10 days.
    assert Decimal(created["adjusted_services_total"]) == Decimal("2000.00")
    assert Decimal(created["adjusted_total"]) == Decimal("2000.00")
    assert Decimal(created["delta_total"]) == Decimal("1000.00")

    # The revision stores both sides of the entry: the entered line is snapshotted
    # on the before side, the revised line on the after side, linked by pair key.
    before = created["before"]
    after = created["after"]
    assert [line["client_key"] for line in before["services"]] == ["sv0"]
    assert [line["client_key"] for line in after["services"]] == ["sv0"]
    assert Decimal(before["services"][0]["amount"]) == Decimal("1000.00")
    assert Decimal(after["services"][0]["amount"]) == Decimal("2000.00")

    # A second draft is blocked while the first is still open.
    blocked = client.post(f"/api/v1/afe/afes/{afe_id}/sow-adjustments", headers=headers, json=_adjustment_payload(setup))
    assert blocked.status_code == 409, blocked.text

    # Drafts do not affect the register totals.
    register = client.get("/api/v1/afe/afes", headers=headers).json()
    assert register[0]["has_sow_adjustment"] is False
    assert register[0]["adjusted_total"] is None

    updated = client.patch(f"/api/v1/afe/sow-adjustments/{created['id']}", headers=headers, json={
        "services": [_service_line(setup["service"]["id"], unit_rate="250")],
        "consumables": [],
        "tangibles": [],
        "reason": "Extra logging unit and standby cover",
    })
    assert updated.status_code == 200, updated.text
    assert Decimal(updated.json()["adjusted_total"]) == Decimal("2500.00")

    # A partial module update is rejected: all three modules travel together.
    partial = client.patch(f"/api/v1/afe/sow-adjustments/{created['id']}", headers=headers, json={
        "services": [_service_line(setup["service"]["id"], unit_rate="300")],
    })
    assert partial.status_code == 422, partial.text

    approved = client.post(
        f"/api/v1/afe/sow-adjustments/{created['id']}/approve", headers=headers, json={"remarks": "Scope change verified"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    register = client.get("/api/v1/afe/afes", headers=headers).json()
    assert register[0]["has_sow_adjustment"] is True
    assert Decimal(register[0]["adjusted_total"]) == Decimal("2500.00")
    assert register[0]["sow_revision"] == 1
    # The saved estimate itself never changes.
    assert Decimal(register[0]["total_cost"]) == Decimal("1000.00")

    # A newer approved revision supersedes the older one.
    second = _post(client, f"/api/v1/afe/afes/{afe_id}/sow-adjustments", headers, _adjustment_payload(setup,
        reason="Standby cover removed again",
        services=[_service_line(setup["service"]["id"], unit_rate="180")],
    ), status=201)
    assert second["revision_number"] == 2
    # The original snapshot is carried forward from the first revision, not re-taken.
    assert Decimal(second["original_services_total"]) == Decimal("1000.00")
    assert Decimal(second["adjusted_total"]) == Decimal("1800.00")
    approve_second = client.post(
        f"/api/v1/afe/sow-adjustments/{second['id']}/approve", headers=headers, json={"remarks": "Revised scope agreed"},
    )
    assert approve_second.status_code == 200, approve_second.text
    register = client.get("/api/v1/afe/afes", headers=headers).json()
    assert Decimal(register[0]["adjusted_total"]) == Decimal("1800.00")
    assert register[0]["sow_revision"] == 2

    # Voiding the latest revision restores the earlier approved revision.
    voided = client.post(
        f"/api/v1/afe/sow-adjustments/{second['id']}/void", headers=headers, json={"remarks": "Entered in error"},
    )
    assert voided.status_code == 200, voided.text
    register = client.get("/api/v1/afe/afes", headers=headers).json()
    assert Decimal(register[0]["adjusted_total"]) == Decimal("2500.00")
    assert register[0]["sow_revision"] == 1

    history = client.get(f"/api/v1/afe/afes/{afe_id}/sow-adjustments", headers=headers).json()
    assert [row["revision_number"] for row in history] == [2, 1]
    assert [row["status"] for row in history] == ["void", "approved"]


def test_sow_adjustment_add_and_remove_estimate_lines():
    client = TestClient(app)
    headers = login(client)
    setup = _setup(client, headers)
    afe_id = setup["afe"]["id"]
    _approve_afe(client, headers, afe_id)

    # The revised entry keeps the entered line, adds a second one and lets the
    # user work every value against what was entered — same as the estimate.
    created = _post(client, f"/api/v1/afe/afes/{afe_id}/sow-adjustments", headers, _adjustment_payload(setup,
        services=[
            _service_line(setup["service"]["id"], pair_key="sv0", unit_rate="150", quantity="10"),
            _service_line(setup["service"]["id"], pair_key="new-1", unit_rate="50", quantity="6"),
        ],
    ), status=201)
    assert Decimal(created["adjusted_services_total"]) == Decimal("1800.00")

    after_keys = [line["client_key"] for line in created["after"]["services"]]
    assert after_keys == ["sv0", "new-1"]
    before_keys = [line["client_key"] for line in created["before"]["services"]]
    assert before_keys == ["sv0"]

    # Dropping the added line in a draft edit leaves the paired line working.
    updated = client.patch(f"/api/v1/afe/sow-adjustments/{created['id']}", headers=headers, json={
        "services": [_service_line(setup["service"]["id"], pair_key="sv0", unit_rate="120", quantity="10")],
        "consumables": [],
        "tangibles": [],
        "reason": "Second logging unit dropped from the revision",
    })
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert Decimal(body["adjusted_services_total"]) == Decimal("1200.00")
    assert [line["client_key"] for line in body["after"]["services"]] == ["sv0"]

    # A revision may also drop an entered line entirely: before-only rows are removals.
    emptied = client.patch(f"/api/v1/afe/sow-adjustments/{created['id']}", headers=headers, json={
        "services": [],
        "consumables": [],
        "tangibles": [],
        "reason": "Logging service removed from the revised scope",
    })
    assert emptied.status_code == 200, emptied.text
    body = emptied.json()
    assert body["after"]["services"] == []
    assert [line["client_key"] for line in body["before"]["services"]] == ["sv0"]
    assert Decimal(body["adjusted_total"]) == Decimal("0.00")


def test_sow_adjustment_preview_prices_without_saving():
    client = TestClient(app)
    headers = login(client)
    setup = _setup(client, headers)
    _approve_afe(client, headers, setup["afe"]["id"])

    preview = client.post(
        f"/api/v1/afe/afes/{setup['afe']['id']}/sow-adjustments/preview",
        headers=headers, json=_adjustment_payload(setup),
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert Decimal(body["adjusted_total"]) == Decimal("2000.00")
    assert body["standard_currency"] == "USD"

    history = client.get(f"/api/v1/afe/afes/{setup['afe']['id']}/sow-adjustments", headers=headers).json()
    assert history == []


def test_plan_adjustment_revises_planned_days_without_touching_the_plan():
    client = TestClient(app)
    headers = login(client)
    setup = _setup(client, headers)
    well_id = setup["well"]["id"]

    created = _post(client, f"/api/v1/rig-well/wells/{well_id}/plan-adjustments", headers, {
        "reason": "Hole problems added two rig days",
        "sow_summary": "Intermediate hole reamed an extra two days",
        "sections": [{
            "pair_key": "s0",
            "hole_section_id": setup["hole"]["id"],
            "from_depth": "0", "to_depth": "1000", "remarks": "",
            "phases": [{"pair_key": "p0-0", "phase_id": setup["phase"]["id"], "days": "12", "remarks": ""}],
        }],
    }, status=201)
    assert created["revision_number"] == 1
    # Days and section count derive from the revised grid — nothing is typed in.
    assert Decimal(created["planned_days_before"]) == Decimal("10.00")
    assert Decimal(created["planned_days_after"]) == Decimal("12.00")
    assert Decimal(created["delta_days"]) == Decimal("2.00")
    assert created["section_count_before"] == 1
    assert created["section_count_after"] == 1

    # The two-sided grid reads every revised value against the entered one.
    before = created["sections_before"][0]
    after = created["sections_after"][0]
    assert before["pair_key"] == "s0" and after["pair_key"] == "s0"
    assert before["change"] == "modified" and after["change"] == "modified"
    assert Decimal(before["phases"][0]["days"]) == Decimal("10.00")
    assert Decimal(after["phases"][0]["days"]) == Decimal("12.00")
    assert before["phases"][0]["change"] == "modified"
    assert after["phases"][0]["change"] == "modified"

    wells = client.get("/api/v1/rig-well/wells", headers=headers).json()
    assert wells[0]["has_plan_adjustment"] is False
    assert Decimal(wells[0]["total_days"]) == Decimal("10.00")

    approved = client.post(
        f"/api/v1/rig-well/plan-adjustments/{created['id']}/approve", headers=headers, json={"remarks": "Days verified"},
    )
    assert approved.status_code == 200, approved.text

    wells = client.get("/api/v1/rig-well/wells", headers=headers).json()
    assert Decimal(wells[0]["total_days"]) == Decimal("10.00")
    assert wells[0]["has_plan_adjustment"] is True
    assert Decimal(wells[0]["adjusted_total_days"]) == Decimal("12.00")
    assert wells[0]["plan_revision"] == 1

    summary = client.get(f"/api/v1/rig-well/wells/{well_id}/adjusted-summary?scope=drilling", headers=headers).json()
    assert Decimal(summary["planned_days_before"]) == Decimal("10.00")
    assert Decimal(summary["planned_days_after"]) == Decimal("12.00")
    assert summary["has_plan_adjustment"] is True
    assert summary["plan_revision"] == 1


def test_plan_adjustment_adds_sections_and_phases_like_the_configuration():
    client = TestClient(app)
    headers = login(client)
    setup = _setup(client, headers)
    well_id = setup["well"]["id"]

    second_hole = _post(client, "/api/v1/master-data/hole-sections", headers, {"code": "8-1/2", "name": "Production hole"})
    second_phase = _post(client, "/api/v1/master-data/phases", headers, {"code": "COMP", "name": "Completion"})

    created = _post(client, f"/api/v1/rig-well/wells/{well_id}/plan-adjustments", headers, {
        "reason": "Production hole added to the revised scope",
        "sow_summary": "Added the 8-1/2 section with a completion phase and extended the surface phase",
        "sections": [
            {
                "pair_key": "s0",
                "hole_section_id": setup["hole"]["id"],
                "from_depth": "0", "to_depth": "1200", "remarks": "",
                "phases": [
                    {"pair_key": "p0-0", "phase_id": setup["phase"]["id"], "days": "14", "remarks": ""},
                    {"pair_key": "p0-1", "phase_id": second_phase["id"], "days": "3", "remarks": ""},
                ],
            },
            {
                "pair_key": "s1",
                "hole_section_id": second_hole["id"],
                "from_depth": "1200", "to_depth": "2500", "remarks": "",
                "phases": [{"pair_key": "p1-0", "phase_id": second_phase["id"], "days": "5", "remarks": ""}],
            },
        ],
    }, status=201)
    assert created["section_count_before"] == 1
    assert created["section_count_after"] == 2
    assert Decimal(created["planned_days_before"]) == Decimal("10.00")
    assert Decimal(created["planned_days_after"]) == Decimal("22.00")

    after = {row["pair_key"]: row for row in created["sections_after"]}
    before = {row["pair_key"]: row for row in created["sections_before"]}
    assert after["s0"]["change"] == "modified"
    assert after["s1"]["change"] == "added"
    assert "s1" not in before
    phase_changes = [(row["pair_key"], row["change"]) for row in after["s0"]["phases"]]
    assert phase_changes == [("p0-0", "modified"), ("p0-1", "added")]

    # The configured plan itself never changes.
    wells = client.get("/api/v1/rig-well/wells", headers=headers).json()
    assert Decimal(wells[0]["total_days"]) == Decimal("10.00")
    assert wells[0]["section_count"] == 1

    # Dropping a whole section in a draft edit records it as a removal.
    updated = client.patch(f"/api/v1/rig-well/plan-adjustments/{created['id']}", headers=headers, json={
        "sections": [{
            "pair_key": "s0",
            "hole_section_id": setup["hole"]["id"],
            "from_depth": "0", "to_depth": "1200", "remarks": "",
            "phases": [{"pair_key": "p0-0", "phase_id": setup["phase"]["id"], "days": "14", "remarks": ""}],
        }],
        "reason": "Production hole dropped again from the revised scope",
    })
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["section_count_after"] == 1
    assert Decimal(body["planned_days_after"]) == Decimal("14.00")
    assert body["sections_before"][0]["pair_key"] == "s0"
    assert all(row["change"] == "removed" for row in body["sections_before"] if row["pair_key"] == "s1")
    assert [row["pair_key"] for row in body["sections_after"]] == ["s0"]


def _make_entry(client, headers, setup, cost_date):
    created = _post(client, "/api/v1/daily-cost/entries", headers, {
        "well_id": setup["well"]["id"], "afe_id": setup["afe"]["id"], "cost_date": cost_date, "remarks": "",
    })
    entry_id = created["entry"]["id"]
    submitted = client.post(f"/api/v1/daily-cost/entries/{entry_id}/submit", headers=headers, json={"remarks": ""})
    assert submitted.status_code == 200, submitted.text
    return entry_id


def test_late_reopen_is_logged_as_an_amendment():
    client = TestClient(app)
    headers = login(client)
    setup = _setup(client, headers)
    start_scope(client, headers, setup["well"]["id"], scope="drilling")
    old_date = (date.today() - timedelta(days=45)).isoformat()
    entry_id = _make_entry(client, headers, setup, old_date)

    reopened = client.post(
        f"/api/v1/daily-cost/entries/{entry_id}/reopen", headers=headers, json={"remarks": "Correct the standby hours"},
    )
    assert reopened.status_code == 200, reopened.text

    amendments = client.get(f"/api/v1/daily-cost/entries/{entry_id}/amendments", headers=headers).json()
    assert len(amendments) == 1
    assert amendments[0]["amendment_number"] == 1
    assert amendments[0]["days_after_cost_date"] == 45
    assert amendments[0]["reason"] == "Correct the standby hours"


def test_recent_reopen_needs_no_amendment_right():
    client = TestClient(app)
    headers = login(client)
    setup = _setup(client, headers)
    start_scope(client, headers, setup["well"]["id"], scope="drilling")

    # A cost controller who may reopen sheets but holds no amendment right.
    with SessionLocal() as db:
        organization = db.query(Organization).filter_by(slug="north").one()
        keys = ["daily-cost:read", "daily-cost:update", "daily-cost:submit", "daily-cost:reopen"]
        permissions = db.query(Permission).filter(
            Permission.organization_id == organization.id, Permission.key.in_(keys),
        ).all()
        assert len(permissions) == len(keys)
        role = Role(organization_id=organization.id, name="Cost controller", permissions=permissions)
        db.add(User(
            organization_id=organization.id,
            email="controller@example.com",
            full_name="Cost Controller",
            password_hash=hash_password("correct-password-123"),
            roles=[role],
        ))
        db.commit()
    controller = login(client, email="controller@example.com")

    recent_id = _make_entry(client, headers, setup, date.today().isoformat())
    reopened = client.post(
        f"/api/v1/daily-cost/entries/{recent_id}/reopen", headers=controller, json={"remarks": "Fix today's typo"},
    )
    assert reopened.status_code == 200, reopened.text
    assert client.get(f"/api/v1/daily-cost/entries/{recent_id}/amendments", headers=headers).json() == []

    old_id = _make_entry(client, headers, setup, (date.today() - timedelta(days=60)).isoformat())
    denied = client.post(
        f"/api/v1/daily-cost/entries/{old_id}/reopen", headers=controller, json={"remarks": "Fix an old typo"},
    )
    assert denied.status_code == 403, denied.text
    assert "amendment" in denied.json()["detail"].lower()


@pytest.mark.parametrize("case,days,delta", [
    ("PA-01", 8, -200), ("PA-02", 12, 200), ("PA-03", 8, 200),
    ("PA-04", 10, 300), ("PA-05", 10, -400), ("PA-06", 10, 300),
])
def test_plan_financial_impact(case, days, delta):
    with TestClient(app) as client:
        headers = login(client)
        setup = _setup(client, headers, automatic=True, logging_days=2 if case in ("PA-03", "PA-05") else 0)
        afe_id = setup["afe"]["id"]
        _approve_afe(client, headers, afe_id)
        path = f"/api/v1/rig-well/wells/{setup['well']['id']}"
        phases = [dict(setup["phases"][0], days=str(days))]
        sections = [{"hole_section_id": setup["hole"]["id"], "from_depth": "0", "to_depth": "1000",
                     "phases": phases}]
        if case == "PA-03":
            phases.append(dict(setup["phases"][1], days="4"))
        if case == "PA-04":
            added = _post(client, "/api/v1/master-data/phases", headers, {"code": "LOG", "name": "Logging"})
            phases.append({"phase_id": added["id"], "days": "3"})
        if case == "PA-06":
            hole = _post(client, "/api/v1/master-data/hole-sections", headers, {"code": "8", "name": "Production"})
            sections.append({"hole_section_id": hole["id"], "from_depth": "1000", "to_depth": "1500",
                             "phases": [dict(phases[0], days="3")]})
        draft = _post(client, path + "/plan-adjustments", headers, {
            "reason": "Revised operations", "sow_summary": "Review phase costs", "sections": sections,
        })
        url = path + "/plan-financial-impact?scope=drilling"
        assert client.get(url, headers=headers).json() is None
        preview = client.get(url + "&plan_id=" + draft["id"], headers=headers)
        assert preview.status_code == 200, preview.text
        impact = preview.json()
        assert Decimal(impact["afes"][0]["delta"]) == delta, impact
        assert Decimal(impact["afes"][0]["services"][0]["delta"]) == delta
        assert all(row["coverage"] for row in impact["phases"])
        if case == "PA-03":
            assert len(impact["phases"]) == 2 and Decimal(draft["delta_days"]) == 0
        if case in ("PA-04", "PA-05", "PA-06"):
            assert impact["phases"][0]["change"] == {
                "PA-04": "Phase added", "PA-05": "Phase removed", "PA-06": "Section added",
            }[case]
            assert impact["afes"][0]["services"][0]["review"]
        _post(client, f"/api/v1/rig-well/plan-adjustments/{draft['id']}/approve",
              headers, {"remarks": "Plan checked"}, status=200)
        approved = client.get(url + "&afe_id=" + afe_id, headers=headers).json()
        assert approved["afes"] == impact["afes"]
        assert client.get(f"/api/v1/afe/afes/{afe_id}/sow-adjustments", headers=headers).json() == []
        assert client.get(url, headers=login(client, "south")).status_code == 404


def test_impact_uses_approved_sow_rates_and_flags_uncovered_new_section():
    with TestClient(app) as client:
        headers = login(client)
        setup = _setup(client, headers, automatic=True)
        afe_id = setup["afe"]["id"]
        _approve_afe(client, headers, afe_id)
        line = dict(_service_line(setup["service"]["id"]), charges=[], hole_section_id=setup["hole"]["id"])
        sow = _post(client, f"/api/v1/afe/afes/{afe_id}/sow-adjustments", headers,
                    _adjustment_payload(setup, services=[line]))
        _post(client, f"/api/v1/afe/sow-adjustments/{sow['id']}/approve", headers,
              {"remarks": "Updated scoped rate"}, status=200)
        hole = _post(client, "/api/v1/master-data/hole-sections", headers, {"code": "8", "name": "Production"})
        path = f"/api/v1/rig-well/wells/{setup['well']['id']}"
        plan = _post(client, path + "/plan-adjustments", headers, {
            "reason": "Change production plan", "sow_summary": "Review coverage", "sections": [
                {"hole_section_id": setup["hole"]["id"], "from_depth": "0", "to_depth": "1000",
                 "phases": [dict(setup["phases"][0], days="8")]},
                {"hole_section_id": hole["id"], "from_depth": "1000", "to_depth": "1300",
                 "phases": [dict(setup["phases"][0], days="3")]},
            ],
        })
        preview = client.get(path + "/plan-financial-impact?scope=drilling&plan_id=" + plan["id"], headers=headers)
        assert preview.status_code == 200, preview.text
        data = preview.json()
        assert data["afes"][0]["sow_revision"] == 1
        assert Decimal(data["afes"][0]["delta"]) == -400
        assert data["phases"][0]["coverage"]
        assert data["phases"][1]["coverage"] == []


@pytest.mark.parametrize("case,quantity,unit,rate,expected", [
    ("PA-07", "6", "days", "125", "750"),
    ("PA-08", "1", "hours", "24000", "1000"),
    ("PA-09", "0.731", "days", "125.125", "91.466"),
    ("PA-11", "1", "days", "5000", "5000"),
])
def test_sow_quantities_and_fixed_costs(case, quantity, unit, rate, expected):
    with TestClient(app) as client:
        headers = login(client)
        setup = _setup(client, headers)
        afe_id = setup["afe"]["id"]
        _approve_afe(client, headers, afe_id)
        line = _service_line(setup["service"]["id"], unit_rate=rate, quantity=quantity)
        line["charges"][0]["quantity_unit"] = unit
        if case == "PA-11":
            line.update(charging_basis="Per Service Rate", hole_section_id=setup["hole"]["id"],
                        service_amount=rate, rates=[], charges=[])
        path = f"/api/v1/afe/afes/{afe_id}/sow-adjustments"
        payload = _adjustment_payload(setup, services=[line])
        preview = _post(client, path + "/preview", headers, payload, status=200)
        draft = _post(client, path, headers, payload)
        assert Decimal(preview["adjusted_total"]) == Decimal(draft["adjusted_total"]) == Decimal(expected)
        saved = draft["after"]["services"][0]
        if case != "PA-11":
            assert saved["charges"][0]["quantity_unit"] == unit
            assert Decimal(saved["charges"][0]["quantity"]) == Decimal(quantity)
        _post(client, f"/api/v1/afe/sow-adjustments/{draft['id']}/approve", headers,
              {"remarks": "Verified rate card"}, status=200)
        well = f"/api/v1/rig-well/wells/{setup['well']['id']}"
        plan = _post(client, well + "/plan-adjustments", headers, {
            "reason": "Reduce drilling duration", "sections": [{
                "hole_section_id": setup["hole"]["id"], "from_depth": "0", "to_depth": "1000",
                "phases": [dict(setup["phases"][0], days="8.125")],
            }],
        })
        impact = client.get(well + "/plan-financial-impact?scope=drilling&plan_id=" + plan["id"], headers=headers)
        assert impact.status_code == 200, impact.text
        card = impact.json()["afes"][0]
        assert Decimal(card["delta"]) == 0
        if case == "PA-11":
            assert card["services"] == []
        else:
            assert "Check entered quantities" in card["services"][0]["review"]


def test_pa10_pa12_inherit_previous_rate_card_and_preserve_catalogue_capture():
    from test_catalogue import _setup_tangible_lists, _tangible_payload

    with TestClient(app) as client:
        headers = login(client)
        setup = _setup(client, headers)
        afe_id = setup["afe"]["id"]
        _approve_afe(client, headers, afe_id)
        category, subcategory, manufacturer = _setup_tangible_lists(client, headers)
        url = "/api/v1/master-data/tangibles"
        item = _post(client, url, headers, _tangible_payload(category["id"], subcategory["id"], manufacturer["id"]))
        path = f"/api/v1/afe/afes/{afe_id}/sow-adjustments"
        line = _service_line(setup["service"]["id"], pair_key="new-service", unit_rate="200", quantity="8")
        tangible = {"tangible_id": item["id"], "quantity": "1", "pair_key": "new-item", "client_key": "new-item"}
        payload = _adjustment_payload(setup, services=[line], tangibles=[tangible], base_revision=0)
        first = _post(client, path, headers, payload)
        _post(client, url + "/" + item["id"] + "/revise", headers, {
            "unit_rate": "1300", "cost_uplift": "120", "currency": "USD",
            "po_number": "PO-4500999", "effective_date": "2026-03-01", "reason": "Vendor re-quote",
        }, status=200)
        # A draft-only addition retains its captured price after a master rate change.
        draft_preview = _post(client, path + "/preview", headers, payload, status=200)
        assert Decimal(draft_preview["adjusted_total"]) == 3100
        edited = client.patch(f"/api/v1/afe/sow-adjustments/{first['id']}", headers=headers,
                              json={key: payload[key] for key in ("services", "consumables", "tangibles")})
        assert edited.status_code == 200, edited.text
        assert Decimal(edited.json()["adjusted_total"]) == 3100
        _post(client, f"/api/v1/afe/sow-adjustments/{first['id']}/approve", headers,
              {"remarks": "Verified first revision"}, status=200)
        assert client.post(path, headers=headers, json=payload).status_code == 409
        payload["base_revision"] = 1
        line["charges"][0]["quantity"] = "7"
        preview = _post(client, path + "/preview", headers, payload, status=200)
        second = _post(client, path, headers, payload)
        assert Decimal(preview["adjusted_total"]) == Decimal(second["adjusted_total"]) == 2900
        assert Decimal(second["original_total"]) == 1000
        assert Decimal(second["incremental_delta"]) == -200
        assert Decimal(second["delta_total"]) == 1900
        assert [row["client_key"] for row in second["before"]["services"]] == ["new-service"]
        assert Decimal(second["before"]["services"][0]["amount"]) == 1600
        assert Decimal(second["before"]["tangibles"][0]["amount"]) == 1500
        assert Decimal(second["after"]["tangibles"][0]["amount"]) == 1500


def test_pa09_fractional_plan_reprices_only_automatic_days_at_approved_rate():
    with TestClient(app) as client:
        headers = login(client)
        setup = _setup(client, headers, automatic=True)
        afe_id = setup["afe"]["id"]
        _approve_afe(client, headers, afe_id)
        line = _service_line(setup["service"]["id"], unit_rate="125.125")
        line["charges"] = []
        line["rates"].append({"category": "Mobilization", "unit_rate": "500"})
        sow = _post(client, f"/api/v1/afe/afes/{afe_id}/sow-adjustments", headers,
                    _adjustment_payload(setup, services=[line]))
        _post(client, f"/api/v1/afe/sow-adjustments/{sow['id']}/approve", headers,
              {"remarks": "Signed rates"}, status=200)
        path = f"/api/v1/rig-well/wells/{setup['well']['id']}"
        plan = _post(client, path + "/plan-adjustments", headers, {
            "reason": "Fractional phase change", "sections": [{
                "hole_section_id": setup["hole"]["id"], "from_depth": "0", "to_depth": "1000",
                "phases": [dict(setup["phases"][0], days="8.731")],
            }],
        })
        result = client.get(path + "/plan-financial-impact?scope=drilling&plan_id=" + plan["id"], headers=headers)
        assert result.status_code == 200, result.text
        service = result.json()["afes"][0]["services"][0]
        assert Decimal(service["previous_amount"]) == Decimal("1751.250")
        assert Decimal(service["proposed_amount"]) == Decimal("1592.466")


def test_batch3_plan_continuity_pending_and_effective_budget(monkeypatch):
    from datetime import datetime, timezone
    from app.core import time as app_time
    from app.services import afe as afe_service, sow_adjustment

    # 23:15 UTC is already the following cost day in WAT.
    instant = datetime(2026, 10, 10, 23, 15, tzinfo=timezone.utc)
    monkeypatch.setattr(app_time, "utcnow", lambda: instant)
    monkeypatch.setattr(sow_adjustment, "_now", lambda: instant)
    monkeypatch.setattr(afe_service, "_now", lambda: instant)
    cost_day = app_time.wat_today()
    assert cost_day == date(2026, 10, 11)
    with TestClient(app) as client:
        headers = login(client)
        setup = _setup(client, headers, automatic=True)
        well_id, afe_id = setup["well"]["id"], setup["afe"]["id"]
        _approve_afe(client, headers, afe_id)
        start_scope(client, headers, well_id, scope="drilling")
        rig = f"/api/v1/rig-well/wells/{well_id}"
        sow = f"/api/v1/afe/afes/{afe_id}/sow-adjustments"
        line = dict(_service_line(setup["service"]["id"], unit_rate="100"), charges=[])

        def plan(days, base):
            return _post(client, rig + "/plan-adjustments", headers, {
                "reason": "Change phase duration", "base_plan_revision": base, "sections": [{
                    "hole_section_id": setup["hole"]["id"], "from_depth": "0", "to_depth": "1000",
                    "phases": [dict(setup["phases"][0], days=str(days))],
                }],
            })

        def approve(row):
            return _post(client, f"/api/v1/rig-well/plan-adjustments/{row['id']}/approve",
                         headers, {"remarks": "Engineering review"}, status=200)

        def budget():
            return client.get(f"/api/v1/afe/afes/{afe_id}/estimate", headers=headers).json()["summary"]["total"]

        first = plan(8, 0)
        payload = _adjustment_payload(setup, services=[line], apply_plan_revision=1, base_revision=0)
        assert client.post(sow, headers=headers, json=payload).status_code == 409
        assert Decimal(budget()) == 1000
        approve(first)
        second = plan(9, 1)
        assert Decimal(second["planned_days_before"]) == 8
        assert Decimal(second["delta_days"]) == 1
        preview = _post(client, sow + "/preview", headers, payload, status=200)
        assert Decimal(preview["adjusted_total"]) == 800
        draft = _post(client, sow, headers, payload)
        assert Decimal(draft["adjusted_total"]) == 800
        assert client.post(sow, headers=headers, json=payload).status_code == 409
        approve(second)
        stale = f"/api/v1/afe/sow-adjustments/{draft['id']}"
        assert client.post(stale + "/approve", headers=headers, json={"remarks": "Stale"}).status_code == 409
        _post(client, stale + "/void", headers, {"remarks": "Refresh baseline"}, status=200)
        assert client.post(sow, headers=headers, json=payload).status_code == 409
        payload.update(apply_plan_revision=2, observed_plan_revision=2)
        revised = _post(client, sow, headers, payload)
        day = _post(client, "/api/v1/daily-cost/entries", headers, {
            "well_id": well_id, "afe_id": afe_id, "cost_date": cost_day.isoformat(), "remarks": "",
        })
        rates_only = client.patch(f"/api/v1/afe/sow-adjustments/{revised['id']}", headers=headers,
                                  json={"exchange_rates": []})
        assert rates_only.status_code == 200, rates_only.text
        assert Decimal(rates_only.json()["adjusted_total"]) == 900
        assert not day["comparison"]["has_adjustment"]
        assert Decimal(day["comparison"]["balance"]) == 1000
        summary_url = f"/api/v1/daily-cost/wells/{well_id}/cost-summary"
        report = client.get(summary_url, headers=headers).json()
        assert any(w["code"] == "plan-financial-review" for w in report["warnings"])
        pending = report["totals"]
        assert Decimal(pending["adjusted_planned_days"]) == 9
        assert pending["adjusted_planned"] is None
        approved = _post(client, f"/api/v1/afe/sow-adjustments/{revised['id']}/approve", headers,
                         {"remarks": "Revised allowance"}, status=200)
        assert Decimal(approved["adjusted_total"]) == 900
        assert approved["applied_plan_revision"] == 2
        assert Decimal(budget()) == 1000
        payload["base_revision"] = revised["revision_number"]
        duplicate = client.post(sow, headers=headers, json=payload)
        assert duplicate.status_code == 409 and "already applied" in duplicate.text
        comparison = client.get(f"/api/v1/daily-cost/entries/{day['entry']['id']}", headers=headers).json()["comparison"]
        assert Decimal(comparison["planned_total"]) == 1000
        assert Decimal(comparison["balance"]) == 900
        register = client.get(f"/api/v1/daily-cost/wells/{well_id}/cost-report", headers=headers)
        assert register.status_code == 200, register.text
        assert [item["entry"]["cost_date"] for item in register.json()] == [cost_day.isoformat()]
        assert Decimal(register.json()[0]["comparison"]["balance"]) == 900
        funded = client.get(summary_url, headers=headers).json()
        assert not any(w["code"] == "plan-financial-review" for w in funded["warnings"])
        assert Decimal(funded["totals"]["balance"]) == 900
        # The approved schedule changes both report surfaces without changing the booked key.
        original_line = day["comparison"]["budget_lines"][0]
        assert Decimal(original_line["planned"]) == 1000
        for view in (comparison, funded):
            service, = [r for r in view["budget_lines"] if r["cost_group"] == "Services"]
            assert service["budget_key"] == original_line["budget_key"]
            assert Decimal(service["planned"]) == Decimal(service["balance"]) == 900
        assert Decimal(next(g["planned"] for g in comparison["groups"] if g["cost_group"] == "Services")) == 900
        dashboard = "/api/v1/dashboard/business"
        current = client.get(dashboard, headers=headers).json()["kpis"]
        assert Decimal(current["effective_afe_amount"]) == 900
        assert Decimal(current["planned_days"]) == 9
        prior = client.get(dashboard, headers=headers,
                           params={"to": (cost_day - timedelta(days=1)).isoformat()}).json()["kpis"]
        assert Decimal(prior["effective_afe_amount"]) == 1000
        assert Decimal(prior["planned_days"]) == 10
        assert prior["sow_adjusted_amount"] is None
        third = plan(7, 2)
        approve(third)
        history = client.get(sow, headers=headers).json()
        assert Decimal(history[0]["after"]["summary"]["total"]) == 900
        assert Decimal(history[1]["after"]["summary"]["total"]) == 800
        payload.update(apply_plan_revision=3, observed_plan_revision=3)
        latest = _post(client, sow, headers, payload)
        assert Decimal(latest["before"]["summary"]["total"]) == 900
        assert Decimal(latest["incremental_delta"]) == -200
        assert Decimal(latest["delta_total"]) == -300


@pytest.mark.parametrize("both", [False, True])
def test_batch4_funded_occurrence_pricing_and_history(both):
    from sqlalchemy import select
    from app.models.drilling_path import AfePathAssignment
    from test_afe import _funding_path, _stage_funding

    with TestClient(app) as client:
        headers = login(client)
        setup = _setup(client, headers, automatic=True)
        well, afe, hole = setup["well"]["id"], setup["afe"]["id"], setup["hole"]["id"]
        with SessionLocal.begin() as db:
            ph, pilot = _funding_path(db, well, "PH", hole, number=91)
            mh, main = _funding_path(db, well, "MH", hole, number=92)
        if both:
            assert _stage_funding(client, headers, afe, ph).status_code == 200
        stage = _stage_funding(client, headers, afe, mh, section_instance_ids=[main])
        assert stage.status_code in (200, 201), stage.text
        _approve_afe(client, headers, afe)
        start_scope(client, headers, well, scope="drilling")
        rig = f"/api/v1/rig-well/wells/{well}"
        sow = f"/api/v1/afe/afes/{afe}/sow-adjustments"

        def section(path, instance, days):
            return {"hole_section_id": hole, "path_id": path, "section_instance_id": instance,
                    "from_depth": "0", "to_depth": "1000", "work_kind": "new_hole",
                    "phases": [dict(setup["phases"][0], days=str(days))]}

        plan = _post(client, rig + "/plan-adjustments", headers, {
            "reason": "Revise PH and MH durations", "sections": [section(ph, pilot, 3), section(mh, main, 8)],
        })
        _post(client, f"/api/v1/rig-well/plan-adjustments/{plan['id']}/approve",
              headers, {"remarks": "Reviewed"}, status=200)
        line = dict(_service_line(setup["service"]["id"], unit_rate="100"), charges=[])
        payload = _adjustment_payload(setup, services=[line], apply_plan_revision=1, base_revision=0)
        preview = _post(client, sow + "/preview", headers, payload, status=200)
        expected = 1100 if both else 800
        assert Decimal(preview["adjusted_total"]) == expected
        assert preview["funded_section_keys"] == sorted(
            s["pair_key"] for s in plan["sections_after"] if both or s["section_instance_id"] == main)
        draft = _post(client, sow, headers, payload)
        assert draft["funded_section_keys"] == preview["funded_section_keys"]
        assert Decimal(draft["after"]["summary"]["total"]) == expected
        impact = client.get(rig + "/plan-financial-impact?scope=drilling", headers=headers)
        assert impact.status_code == 200, impact.text
        assert Decimal(impact.json()["afes"][0]["delta"]) == expected - 1000, impact.text
        assert Decimal(impact.json()["afes"][0]["funded_days"]) == expected / 100
        changes = impact.json()["phases"]
        assert any("MH-01" in r["section"] and r["coverage"] for r in changes)
        assert any("PH-01" in r["section"] and bool(r["coverage"]) == both for r in changes)
        if both:
            decision = f"/api/v1/afe/sow-adjustments/{draft['id']}/approve"
            _post(client, decision, headers, {"remarks": "Reviewed both paths"}, status=200)
            payload.update(apply_plan_revision=None, base_revision=1)
            successor = _post(client, sow, headers, payload)
            assert Decimal(successor["before"]["summary"]["total"]) == expected
            assert Decimal(successor["adjusted_total"]) == expected
            return
        # Simulate withdrawal after draft creation. Historical reads retain the signed scope.
        with SessionLocal.begin() as db:
            db.scalar(select(AfePathAssignment).where(AfePathAssignment.afe_id == afe)).is_active = False
        decision = f"/api/v1/afe/sow-adjustments/{draft['id']}/approve"
        assert client.post(decision, headers=headers, json={"remarks": "Review"}).status_code == 409
        assert client.post(sow + "/preview", headers=headers, json=payload).status_code == 409
        history = client.get(sow, headers=headers).json()
        assert Decimal(history[0]["after"]["summary"]["total"]) == expected


def test_batch4_sidetrack_assignment_boundaries_and_unmapped_repeats(request):
    from types import SimpleNamespace as Row
    from sqlalchemy import select
    from app.models import Afe
    from app.models.drilling_path import AfePathAssignment
    from app.services import sow_adjustment as sow
    from fastapi import HTTPException
    from test_afe import _funding_path, _stage_funding

    with TestClient(app) as client:
        headers = login(client)
        setup = _setup(client, headers, automatic=True)
        well, afe, hole = setup["well"]["id"], setup["afe"]["id"], setup["hole"]["id"]
        with SessionLocal.begin() as db:
            mh, main = _funding_path(db, well, "MH", hole, number=92)
            st, branch = _funding_path(db, well, "ST", hole, number=93, parent=mh)

        def detach_test_sidetrack():
            # SQLite checks the self-referencing RESTRICT key even during DROP TABLE.
            # Release just this fixture's link after all funding assertions.
            from app.models.drilling_path import WellDrillingPath

            with SessionLocal.begin() as db:
                db.get(WellDrillingPath, st).parent_path_id = None

        if engine.dialect.name == "sqlite":
            request.addfinalizer(detach_test_sidetrack)
        assert _stage_funding(client, headers, afe, st).status_code == 200
        _approve_afe(client, headers, afe)

        def section(path, instance, days):
            return Row(pair_key=path, hole_section_id=hole, section_name="Surface", path_id=path,
                       section_instance_id=instance,
                       phases=[Row(phase_id="drill", phase_name="Drilling", days=Decimal(days))])

        rows = [section(mh, main, "8"), section(st, branch, "2.125")]
        with pytest.raises(HTTPException, match="Repeated sections"):
            sow.plan_grid(rows)
        with SessionLocal.begin() as db:
            award = db.get(Afe, afe)
            selected = sow.plan_coverage(db, award, rows)
            assert sow.plan_grid(rows, selected).total_days == Decimal("2.125")
            for invalid in ([rows[0]], [rows[1], rows[1]], [section(mh, branch, "8")], [section(st, None, "2")]):
                with pytest.raises(HTTPException) as error:
                    sow.plan_coverage(db, award, invalid)
                assert error.value.status_code == 409
            assignment = db.scalar(select(AfePathAssignment).where(AfePathAssignment.afe_id == afe))
            assignment.coverage_to = date.today() - timedelta(days=2)
            db.flush()
            with pytest.raises(HTTPException, match="not currently effective"):
                sow.plan_coverage(db, award, rows)
