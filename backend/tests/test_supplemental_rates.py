"""Section 5.5 supplemental rate snapshots and section 5.6 path attribution.

Acceptance scenarios covered here:

* A36 — a master item created *after* the AFE was approved and *after* the
  daily-cost baseline locked is still usable: the line prices from its own
  catalogue history through a supplemental rate snapshot (8 bags x $12.50 =
  $100), never from a stale baseline and never from "current price wins".
* A41 — revising the master price to $15 never restates the locked $100 line;
  the snapshot id on the line is the immutable proof.
* A37 — the same gate for a second commodity family (cement additives).
* §5.6 — a sheet's path attribution: PH / MH / ST sheets each carry their own
  path_id, the register filter sums them separately ($200 + $100 + $200 =
  $500), and a sheet never spans two paths.

No frontend unit runner exists in this repo, so these are backend contract
tests (see AGENT-PROMPT / plan A01-A46 notes).
"""

import os
import tempfile
from datetime import datetime, timedelta, timezone
from decimal import Decimal

# Set the database before importing app modules (the engine is constructed at import).
_db_path = tempfile.mktemp(suffix=".sqlite3")
# Set TEST_DATABASE_URL (a PostgreSQL URL, as CI does) to run this suite against
# a real server instead of the throwaway SQLite file.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_db_path}"
os.environ["SECRET_KEY"] = "test-only-secret-do-not-deploy-12345"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.core.time import WAT, as_utc
from app.main import app
from app.models import Organization, Permission, Role, User
from app.models.drilling_path import WellDrillingPath
from well_fixture_helpers import assign_effective_path_policy, assign_scope_policy, set_wellbore_rollout, start_scope

PERMISSIONS = [
    *(f"rig-well:{action}" for action in (
        "read", "create", "update", "delete", "restore", "permanent-delete",
        "import", "export", "rollback", "paths", "verify", "plan-adjust", "plan-approve",
    )),
    *(f"master-data:{action}" for action in (
        "read", "create", "update", "delete", "restore", "permanent-delete", "import", "export",
    )),
    *(f"afe:{action}" for action in (
        "read", "create", "update", "delete", "restore", "permanent-delete",
        "import", "export", "estimate", "submit", "review", "approve", "reopen",
    )),
    *(f"daily-cost:{action}" for action in (
        "read", "create", "update", "delete", "restore", "permanent-delete",
        "import", "export", "submit", "reopen", "rate_override",
    )),
    "audit:read",
]


@pytest.fixture(autouse=True)
def fresh_database():
    # Return pooled connections first so drop_all never waits on a lock a
    # previous test (passing or failing) left behind on the shared engine.
    engine.dispose()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    organization_ids = []
    with SessionLocal() as db:
        for slug in ("north", "south"):
            organization = Organization(slug=slug, name=f"{slug.title()} Energy")
            db.add(organization)
            db.flush()
            organization_ids.append(organization.id)
            permissions = [Permission(organization_id=organization.id, key=key, description=key) for key in PERMISSIONS]
            owner_role = Role(organization_id=organization.id, name="Owner", is_owner=True, permissions=permissions)
            db.add(User(
                organization_id=organization.id,
                email="owner@example.com",
                full_name="Test Owner",
                password_hash=hash_password("correct-password-123"),
                roles=[owner_role],
            ))
            # Separation of duties: the plan approver is never the author (F09).
            approver_role = Role(
                organization_id=organization.id, name="Drilling Authority", is_owner=False,
                permissions=[
                    permission for permission in permissions
                    if permission.key in ("rig-well:read", "rig-well:plan-adjust", "rig-well:plan-approve")
                ],
            )
            db.add(User(
                organization_id=organization.id,
                email="approver@example.com",
                full_name="Drilling Authority",
                password_hash=hash_password("correct-password-123"),
                roles=[approver_role],
            ))
        db.commit()
    try:
        yield
    finally:
        # SQLite rejects DROP TABLE on a populated self-referencing RESTRICT
        # FK. Detach only these test-owned edges after assertions, without
        # disabling foreign keys during the tests or the next schema reset.
        if engine.dialect.name == "sqlite":
            with SessionLocal.begin() as db:
                db.execute(update(WellDrillingPath).where(
                    WellDrillingPath.organization_id.in_(organization_ids),
                    WellDrillingPath.parent_path_id.is_not(None),
                ).values(parent_path_id=None))


def login(client: TestClient, organization: str = "north", *, email: str = "owner@example.com") -> dict[str, str]:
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


def _setup(client, headers):
    """Well + configured PH plan + draft AFE with Mud and Cement allowances."""
    set_wellbore_rollout(client, headers, management=True)
    _post(client, "/api/v1/master-data/currencies", headers, {
        "code": "USD", "name": "US Dollar", "symbol": "$",
    })
    _post(client, "/api/v1/master-data/uom", headers, {
        "code": "MT", "name": "Metric tonne", "symbol": "MT",
    })
    hole_a = _post(client, "/api/v1/master-data/hole-sections", headers, {"code": "17-1/2", "name": "Surface"})
    hole_c = _post(client, "/api/v1/master-data/hole-sections", headers, {"code": "8-1/2", "name": "Lower hole"})
    hole_d = _post(client, "/api/v1/master-data/hole-sections", headers, {"code": "6-1/8", "name": "Sidetrack hole"})
    phase = _post(client, "/api/v1/master-data/phases", headers, {"code": "DRL", "name": "Drilling"})
    activity = _post(client, "/api/v1/master-data/activities", headers, {"code": "DRL", "name": "Drilling Ahead"})
    group = _post(client, "/api/v1/master-data/catalogue-options", headers, {
        "list_key": "mud_chemical_group", "value": "Weighting agent",
    })
    additive_type = _post(client, "/api/v1/master-data/catalogue-options", headers, {
        "list_key": "cement_additive_type", "value": "Accelerator",
    })
    vendor = _post(client, "/api/v1/master-data/vendors", headers, {
        "vendor_code": "VEND-01", "vendor_name": "Acme Services",
        "category": "Drilling", "status": "active",
    })
    service = _post(client, "/api/v1/master-data/services", headers, {
        "service_code": "MUD-LOG", "service_name": "Mud logging",
        "service_category": "Drilling Services", "service_group": "Formation Evaluation",
        "provider_type": "Third Party Services", "vendor_id": vendor["id"],
        "description": "Wellsite logging crew",
    })
    rig = _post(client, "/api/v1/rig-well/rigs", headers, {"rig_code": "RIG-1", "rig_name": "Rig One", "remarks": ""})
    block = _post(client, "/api/v1/rig-well/blocks", headers, {"block_code": "B1", "block_name": "Block 1", "description": ""})
    well = _post(client, "/api/v1/rig-well/wells", headers, {
        "rig_id": rig["id"], "block_id": block["id"], "well_code": "WELL-SUP",
        "well_name": "Supplemental Well", "well_location": "Field A",
        "objective": "Appraisal", "remarks": "",
    })
    # D3: a scope needs its casing policy before an authorized user starts it.
    casing = assign_scope_policy(client, headers, well["id"], scope="drilling")

    # PH-only plan: one master on one path (section 4.5 — no MH placeholder).
    config = client.put(f"/api/v1/rig-well/wells/{well['id']}/configuration", headers=headers, json={
        "depth_unit": "m", "path_selection": "ph",
        "sections": [{
            "hole_section_id": hole_a["id"], "from_depth": "0", "to_depth": "1000",
            "remarks": "", "phases": [{"phase_id": phase["id"], "days": "10", "remarks": ""}],
        }],
    })
    assert config.status_code == 200, config.text
    transition = client.post(f"/api/v1/rig-well/wells/{well['id']}/transition", headers=headers, json={
        "action": "configure", "remarks": "Plan checked",
    })
    assert transition.status_code == 200, transition.text
    assign_effective_path_policy(
        client, headers, well["id"], config.json()["sections"][0]["path_id"],
        policy_id=casing["id"], effective_from="2026-01-01T00:00:00+00:00",
    )

    sub = _post(client, "/api/v1/rig-well/sub-activities", headers, {
        "well_id": well["id"], "sub_activity_code": "SA-1",
        "sub_activity_name": "Drilling sub activity", "activity_id": activity["id"],
        "responsible_party": "Operations team", "description": "Execute the planned work step.",
    })

    afe = _post(client, "/api/v1/afe/afes", headers, {
        "rig_id": rig["id"], "well_id": well["id"], "afe_code": "AFE-SUP",
        "afe_name": "Supplemental AFE", "afe_type": "Drilling", "remarks": "",
    }, status=200)
    estimate = client.put(f"/api/v1/afe/afes/{afe['id']}/estimate", headers=headers, json={
        "services": [{
            "client_key": "service-day", "service_id": service["id"],
            "charging_basis": "Day Rate", "hole_section_id": None, "phase_id": None,
            "currency": "USD", "service_amount": "0", "remarks": "",
            "rates": [{"category": "Operation", "unit_rate": "100"}],
            "charges": [{"category": "Operation", "quantity": "10", "quantity_unit": "days"}],
            "section_rates": [],
        }],
        "consumables": [
            {
                "client_key": "mud-allowance", "category": "Mud Chemicals",
                "hole_section_id": hole_a["id"], "phase_id": phase["id"], "drill_bit_id": None,
                "quantity": "1", "override_rate": None, "estimated_amount": "1000",
                "currency": "USD", "remarks": "Mud chemicals allowance",
            },
            {
                "client_key": "cement-allowance", "category": "Cement Additives",
                "hole_section_id": hole_a["id"], "phase_id": phase["id"], "drill_bit_id": None,
                "quantity": "1", "override_rate": None, "estimated_amount": "500",
                "currency": "USD", "remarks": "Cement additives allowance",
            },
        ],
        "tangibles": [], "standard_currency": "", "exchange_rates": [],
    })
    assert estimate.status_code == 200, estimate.text

    return {
        "well": well, "afe": afe, "hole_a": hole_a, "hole_c": hole_c, "hole_d": hole_d,
        "phase": phase, "activity": activity, "sub": sub, "vendor": vendor,
        "service": service, "group": group, "additive_type": additive_type,
        "casing": casing, "config": config.json(),
    }


def _approve_coverage(client, headers, setup, path_ids):
    """Approve a single AFE across the requested paths before posting costs."""
    route = f"/api/v1/afe/afes/{setup['afe']['id']}"
    for path_id in path_ids:
        staged = _post(client, f"{route}/path-assignments", headers, {"path_id": path_id}, status=200)
        assert {row["approval"] for row in staged} == {"pending"}
    for action, remarks in (
        ("submit", "Submitted for review"), ("review", "Reviewed by lead"), ("approve", "Approved by management"),
    ):
        step = _post(client, f"{route}/status", headers, {"action": action, "remarks": remarks}, status=200)
    assert step["status"] == "approval"
    assignments = client.get(f"{route}/path-assignments", headers=headers)
    assert assignments.status_code == 200, assignments.text
    assert {row["path_id"] for row in assignments.json()} == set(path_ids)
    assert {row["approval"] for row in assignments.json()} == {"approved"}
    return as_utc(datetime.fromisoformat(step["status_changed_at"])).astimezone(WAT).date()


def _create_entry(client, headers, setup, cost_date, remarks="Night shift"):
    created = _post(client, "/api/v1/daily-cost/entries", headers, {
        "well_id": setup["well"]["id"], "afe_id": setup["afe"]["id"],
        "cost_date": cost_date, "remarks": remarks,
    })
    return created["entry"]


def _consumable_line(setup, *, quantity, item_id, category, item_kind,
                     hole_key="hole_a", override_rate=None, override_reason="", remarks=""):
    return {
        "activity_id": setup["activity"]["id"],
        "hole_section_id": setup[hole_key]["id"],
        "phase_id": setup["phase"]["id"],
        "sub_activity_id": setup["sub"]["id"],
        "vendor_id": None,
        "quantity": quantity,
        "currency": "USD",
        "override_rate": override_rate,
        "override_reason": override_reason,
        "remarks": remarks,
        "category": category,
        "item_kind": item_kind,
        "item_id": item_id,
    }


def _save(client, headers, entry_id, payload):
    response = client.put(f"/api/v1/daily-cost/entries/{entry_id}", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


# --------------------------------------------------------------------------- #
# A36 / A41 — supplemental snapshot pricing, never restated
# --------------------------------------------------------------------------- #


def test_a36_a41_new_master_item_prices_from_its_history_and_is_never_restated():
    with TestClient(app) as client:
        headers = login(client)
        setup = _setup(client, headers)
        start_scope(client, headers, setup["well"]["id"], scope="drilling")

        # The daily sheet locks its baseline FIRST — the item below does not
        # exist in any catalogue rate or budget line of that lock.
        cost_date = _approve_coverage(client, headers, setup, [setup["config"]["sections"][0]["path_id"]])
        entry = _create_entry(client, headers, setup, cost_date.isoformat())

        # A36: new master item after AFE approval and after the DC lock.
        chemical = _post(client, "/api/v1/master-data/mud-chemicals", headers, {
            "chemical_code": "CAUST", "chemical_name": "Caustic soda",
            "group_id": setup["group"]["id"], "part_number": "CS-1",
            "uom": "MT", "unit_rate": "12.50", "currency": "USD",
            "effective_date": "2026-01-15",
        })

        line = _consumable_line(
            setup, quantity="8", item_id=chemical["id"],
            category="Mud Chemicals", item_kind="mud_chemical",
            remarks="8 bags caustic soda",
        )
        payload = {"remarks": "Night shift actuals", "services": [], "consumables": [line], "tangibles": []}
        saved = _save(client, headers, entry["id"], payload)
        first = saved["consumables"][0]
        assert Decimal(first["captured_rate"]) == Decimal("12.50")
        assert Decimal(first["amount"]) == Decimal("100.00")  # 8 x $12.50
        assert first["rate_source"] == "supplemental_rate_snapshot"
        assert first["supplemental_rate_snapshot_id"]
        # The actual maps onto the AFE's Mud Chemicals allowance, not a
        # fabricated unit budget.
        assert first["budget_key"].startswith("consumable_category:")
        assert first["baseline_budget_line_id"]
        assert Decimal(saved["entry"]["total_cost"]) == Decimal("100.00")
        assert Decimal(saved["comparison"]["actual_to_date"]) == Decimal("100.00")

        # A41: enter a backdated $15 rate so it would apply to the cost day
        # without a snapshot. Use the preceding day to avoid a UTC/WAT
        # midnight disagreement with the catalogue's future-date guard.
        revised = client.post(
            f"/api/v1/master-data/mud-chemicals/{chemical['id']}/revise", headers=headers,
            json={"unit_rate": "15", "currency": "USD", "effective_date": (cost_date - timedelta(days=1)).isoformat(),
                  "reason": "Market increase"},
        )
        assert revised.status_code == 200, revised.text
        assert revised.json()["current_revision_number"] == 2

        # Full-state re-save with the line's id keeps the exact snapshot.
        line_with_id = {**line, "id": first["id"]}
        resaved = _save(client, headers, entry["id"], {
            "remarks": "Night shift actuals", "services": [],
            "consumables": [line_with_id], "tangibles": [],
        })
        locked = resaved["consumables"][0]
        assert Decimal(locked["captured_rate"]) == Decimal("12.50")
        assert Decimal(locked["amount"]) == Decimal("100.00")
        assert locked["supplemental_rate_snapshot_id"] == first["supplemental_rate_snapshot_id"]
        assert Decimal(resaved["entry"]["total_cost"]) == Decimal("100.00")

        # A fresh read agrees: the $100 stands after the master says $15.
        reread = client.get(f"/api/v1/daily-cost/entries/{entry['id']}", headers=headers)
        assert reread.status_code == 200, reread.text
        reread_line = reread.json()["consumables"][0]
        assert Decimal(reread_line["captured_rate"]) == Decimal("12.50")
        assert Decimal(reread_line["amount"]) == Decimal("100.00")
        assert reread_line["rate_source"] == "supplemental_rate_snapshot"
        assert Decimal(reread.json()["entry"]["total_cost"]) == Decimal("100.00")
        revised_day = _save(client, headers, entry["id"], {**payload, "consumables": [line_with_id, {**line, "quantity": "2"}]})
        assert [Decimal(r["amount"]) for r in revised_day["consumables"]] == [Decimal("100"), Decimal("30")]


# --------------------------------------------------------------------------- #
# A37 — a second commodity family, also created after the lock
# --------------------------------------------------------------------------- #


def test_a37_cement_additive_created_after_the_lock_prices_from_master():
    with TestClient(app) as client:
        headers = login(client)
        setup = _setup(client, headers)
        start_scope(client, headers, setup["well"]["id"], scope="drilling")
        cost_date = _approve_coverage(client, headers, setup, [setup["config"]["sections"][0]["path_id"]])
        entry = _create_entry(client, headers, setup, cost_date.isoformat())

        additive = _post(client, "/api/v1/master-data/cement-additives", headers, {
            "additive_code": "CA-01", "additive_name": "Calcium chloride",
            "additive_type_id": setup["additive_type"]["id"],
            "uom": "MT", "unit_rate": "610", "currency": "USD",
            "effective_date": "2026-02-01",
        })
        payload = {
            "remarks": "Cement job additives", "services": [], "tangibles": [],
            "consumables": [_consumable_line(
                setup, quantity="1", item_id=additive["id"],
                category="Cement Additives", item_kind="cement_additive",
                remarks="One sack accelerator",
            )],
        }
        saved = _save(client, headers, entry["id"], payload)
        line = saved["consumables"][0]
        assert Decimal(line["captured_rate"]) == Decimal("610")
        assert Decimal(line["amount"]) == Decimal("610.00")
        assert line["rate_source"] == "supplemental_rate_snapshot"
        assert line["supplemental_rate_snapshot_id"]
        assert Decimal(saved["entry"]["total_cost"]) == Decimal("610.00")


# --------------------------------------------------------------------------- #
# §5.6 — PH / MH / ST sheets each attribute to their own path
# --------------------------------------------------------------------------- #


def test_a56_sheets_split_across_ph_mh_and_st_carry_their_own_path():
    with TestClient(app) as client:
        headers = login(client)
        setup = _setup(client, headers)
        well_id = setup["well"]["id"]

        # A late MH is only legal on the authority of a real approved revision
        # (F09), so the fixture records and approves one rather than passing a
        # placeholder reference.
        started = client.post(f"/api/v1/rig-well/wells/{well_id}/transition", headers=headers, json={
            "action": "start", "scope": "drilling", "remarks": "Begin drilling the PH",
        })
        assert started.status_code == 200, started.text
        assert started.json()["status"] == "active"
        ph_row = setup["config"]["sections"][0]
        ph_id = ph_row["path_id"]
        ph_active = _post(client, f"/api/v1/rig-well/wells/{well_id}/paths/{ph_id}/transition", headers, {
            "status": "active", "reason": "Begin Pilot Hole drilling",
        }, status=200)
        assert ph_active["status"] == "active"
        approver = login(client, email="approver@example.com")
        revision = _post(client, f"/api/v1/rig-well/wells/{well_id}/plan-adjustments", headers, {
            "configuration_scope": "drilling",
            "reason": "Main hole added while drilling surface hole",
            "adds_path_type": "MH",
            "sections": [{
                "hole_section_id": setup["hole_c"]["id"], "from_depth": "0", "to_depth": "2000",
                "work_kind": "new_hole", "phases": [{"phase_id": setup["phase"]["id"], "days": "5"}],
            }],
        })
        approved = client.post(
            f"/api/v1/rig-well/plan-adjustments/{revision['id']}/approve",
            headers=approver, json={"remarks": "Approved by the drilling authority"},
        )
        assert approved.status_code == 200, approved.text
        tree = client.get(f"/api/v1/rig-well/wells/{well_id}/paths", headers=headers)
        assert tree.status_code == 200, tree.text
        mh, = [path for path in tree.json()["paths"] if path["path_type"] == "MH"]
        assert mh["plan_adjustment_id"] == revision["id"]
        mh_row, = [section for section in tree.json()["sections"] if section["path_id"] == mh["id"]]

        # A real field decision opens ST-01 after verified drilling on PH.
        interval = _post(client, f"/api/v1/rig-well/wells/{well_id}/intervals", headers, {
            "path_id": ph_id, "section_instance_id": ph_row["instance_id"],
            "from_md": "0", "to_md": "1000",
            "work_kind": "new_hole", "evidence": "Driller log",
        })
        verified = client.post(
            f"/api/v1/rig-well/wells/{well_id}/intervals/{interval['id']}/verify",
            headers=headers, json={"state": "verified", "reason": "Signed log"},
        )
        assert verified.status_code == 200, verified.text
        assert verified.json()["verification_state"] == "verified"
        # The decision follows real authorization and verification timestamps;
        # a retroactive decision could not rely on either of those records.
        decision_at = datetime.now(timezone.utc)
        st = _post(client, f"/api/v1/rig-well/wells/{well_id}/paths/{ph_id}/sidetracks", headers, {
            "decision_at": decision_at.isoformat(),
            "reason": "Stuck pipe at 850 m", "evidence": "IR-1 + approval",
            "kickoff_md": "850", "incident_depth": "850",
            "parent_section_instance_id": ph_row["instance_id"],
        })
        assert st["origin"] == "unplanned_field_decision"

        # The ST earns its own plan row (explicit path_id — a multi-path well
        # never defaults a section to its first path).
        transition_path = f"/api/v1/rig-well/wells/{well_id}/transition"
        _post(client, transition_path, headers, {"action": "draft", "remarks": "Stage the sidetrack plan"}, status=200)
        configured = client.put(f"/api/v1/rig-well/wells/{well_id}/configuration", headers=headers, json={
            "depth_unit": "m", "sections": [
                {"hole_section_id": setup["hole_a"]["id"], "from_depth": "0", "to_depth": "1000",
                 "remarks": "", "path_id": ph_id, "instance_id": ph_row["instance_id"],
                 "phases": [{"phase_id": setup["phase"]["id"], "days": "10", "remarks": ""}]},
                {"hole_section_id": setup["hole_c"]["id"], "from_depth": "0", "to_depth": "2000",
                 "remarks": "", "path_id": mh["id"], "instance_id": mh_row["id"],
                 "phases": [{"phase_id": setup["phase"]["id"], "days": "5", "remarks": ""}]},
                {"hole_section_id": setup["hole_d"]["id"], "from_depth": "850", "to_depth": "1400",
                 "remarks": "", "path_id": st["id"],
                 "phases": [{"phase_id": setup["phase"]["id"], "days": "3", "remarks": ""}]},
            ],
        })
        assert configured.status_code == 200, configured.text
        _post(client, transition_path, headers, {"action": "configure", "remarks": "Plan checked"}, status=200)
        for branch_id in (mh["id"], st["id"]):
            activated = _post(client, f"/api/v1/rig-well/wells/{well_id}/paths/{branch_id}/transition", headers, {
                "status": "active", "reason": "Begin drilling the authorized branch",
            }, status=200)
            assert activated["status"] == "active"
        approved_day = _approve_coverage(client, headers, setup, [ph_id, mh["id"], st["id"]])


        # One master item for the override-priced sheets.
        chemical = _post(client, "/api/v1/master-data/mud-chemicals", headers, {
            "chemical_code": "TRACER", "chemical_name": "Tracer chemical",
            "group_id": setup["group"]["id"], "uom": "MT",
            "unit_rate": "12.50", "currency": "USD", "effective_date": "2026-01-15",
        })

        def sheet(cost_date, hole_key, amount, remarks):
            entry = _create_entry(client, headers, setup, cost_date, remarks=remarks)
            saved = _save(client, headers, entry["id"], {
                "remarks": remarks, "services": [], "tangibles": [],
                "consumables": [_consumable_line(
                    setup, quantity="1", item_id=chemical["id"],
                    category="Mud Chemicals", item_kind="mud_chemical",
                    hole_key=hole_key, override_rate=str(amount),
                    override_reason="Agreed day rate for the sheet",
                    remarks=remarks,
                )],
            })
            assert Decimal(saved["entry"]["total_cost"]) == Decimal(str(amount))
            return saved["entry"]

        # Three consecutive days at or after the shared funding approval.
        first_cost_day = approved_day
        ph_entry = sheet(first_cost_day.isoformat(), "hole_a", 200, "PH drilling day")
        mh_entry = sheet((first_cost_day + timedelta(days=1)).isoformat(), "hole_c", 100, "MH drilling day")
        st_entry = sheet((first_cost_day + timedelta(days=2)).isoformat(), "hole_d", 200, "ST drilling day")

        tree = client.get(f"/api/v1/rig-well/wells/{well_id}/paths", headers=headers).json()
        path_by_type = {p["path_type"]: p["id"] for p in tree["paths"]}
        assert sorted(path_by_type) == ["MH", "PH", "ST"]

        # Each sheet carries the single path its sections map to (5.6).
        assert ph_entry["path_id"] == path_by_type["PH"]
        assert mh_entry["path_id"] == path_by_type["MH"]
        assert st_entry["path_id"] == path_by_type["ST"]

        # The register filter sums each path separately: 200 + 100 + 200 = 500.
        def path_total(path_id):
            rows = client.get("/api/v1/daily-cost/entries", headers=headers,
                              params={"path_id": path_id}).json()
            return sum((Decimal(str(row["total_cost"])) for row in rows), Decimal("0")), rows

        ph_total, ph_rows = path_total(path_by_type["PH"])
        mh_total, mh_rows = path_total(path_by_type["MH"])
        st_total, st_rows = path_total(path_by_type["ST"])
        assert ph_total == Decimal("200.00") and len(ph_rows) == 1
        assert mh_total == Decimal("100.00") and len(mh_rows) == 1
        assert st_total == Decimal("200.00") and len(st_rows) == 1
        assert ph_total + mh_total + st_total == Decimal("500.00")

        # A path filter never leaks other paths' sheets.
        assert {row["id"] for row in ph_rows} == {ph_entry["id"]}
        assert {row["id"] for row in mh_rows} == {mh_entry["id"]}
        assert {row["id"] for row in st_rows} == {st_entry["id"]}
