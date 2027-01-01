"""Drilling paths, permanent section instances and engineering meterage.

Covers the Revision 2 acceptance scenarios that live at the wellbore register:

* A23 — PH-only configuration creates no MH placeholder; the conventional
  default (MH-01) and the PH+MH choice keep working.
* A24 — a late Main Hole is added once through the guarded command, with the
  original plan frozen (zero original contribution from the late path).
* A25 — a sidetrack can only originate from a recorded field decision backed
  by verified physical drilling; its origin stays ``unplanned_field_decision``
  for life and no route creates an ST up front.
* A05 — nested sidetracks and invalid parent links are refused atomically.
* A27/A28 — exact 0.3048 conversion through interval storage and unions.
* A30/A31/A32 — §4.7 worked meterage: unions, corrections, enlargement,
  remaining / out-of-plan / variance and period attribution.
* Rollout gate — enhanced writes stay off by default; reads work regardless.
"""

import os
import tempfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

# Set the database before importing app modules (the engine is constructed at import).
_db_path = tempfile.mktemp(suffix=".sqlite3")
# Set TEST_DATABASE_URL (a PostgreSQL URL, as CI does) to run this suite against
# a real server instead of the throwaway SQLite file.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_db_path}"
os.environ["SECRET_KEY"] = "test-only-secret-do-not-deploy-12345"

import pytest
from fastapi.testclient import TestClient

from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.core.units import depth_to_meters, legacy_depth_to_meters
from app.main import app
from app.models import Organization, Permission, Role, User

PERMISSIONS = [
    *(f"rig-well:{action}" for action in (
        "read", "create", "update", "delete", "restore", "permanent-delete",
        "import", "export", "rollback", "paths", "verify",
    )),
    *(f"master-data:{action}" for action in (
        "read", "create", "update", "delete", "restore", "permanent-delete", "import", "export",
    )),
    "audit:read",
    # F11/F09: a real approved revision is the only authority for a late MH.
    "rig-well:plan-adjust",
    "rig-well:plan-approve",
]


def _reset_schema() -> None:
    """Recreate the schema between tests, tolerating the metadata's FK cycle.

    A drilling path references the plan adjustment that added it, and a plan
    revision row references the path and occurrence it revises — a real cycle.
    SQLite cannot drop a referenced table while rows exist, so foreign-key
    enforcement is switched off for the rebuild only and restored immediately
    (business tests still run with it on).  This is a fixture-lifecycle fix, not
    a product relaxation (F26 item 2).
    """
    engine.dispose()
    sqlite = engine.url.get_backend_name() == "sqlite"
    with engine.begin() as connection:
        if sqlite:
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        Base.metadata.drop_all(bind=connection)
        Base.metadata.create_all(bind=connection)
        if sqlite:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")


@pytest.fixture(autouse=True)
def fresh_database():
    # Return pooled connections first so drop_all never waits on a lock a
    # previous test (passing or failing) left behind on the shared engine.
    _reset_schema()
    with SessionLocal() as db:
        for slug in ("north", "south"):
            organization = Organization(slug=slug, name=f"{slug.title()} Energy")
            db.add(organization)
            db.flush()
            permissions = [Permission(organization_id=organization.id, key=key, description=key) for key in PERMISSIONS]
            owner_role = Role(organization_id=organization.id, name="Owner", is_owner=True, permissions=permissions)
            approver_role = Role(
                organization_id=organization.id,
                name="Approver",
                is_owner=True,
                # A separate role shares the same permission rows (one row per
                # organization and key); separation of duties comes from the
                # user, not from duplicated permissions.
                permissions=list(permissions),
            )
            db.add(User(
                organization_id=organization.id,
                email="owner@example.com",
                full_name="Test Owner",
                password_hash=hash_password("correct-password-123"),
                roles=[owner_role],
            ))
            # Separation of duties: the person who records a revision cannot
            # approve it, so every approval test needs a second authorized user.
            db.add(User(
                organization_id=organization.id,
                email="approver@example.com",
                full_name="Test Approver",
                password_hash=hash_password("correct-password-123"),
                roles=[approver_role],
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


def _master_data(client, headers, suffix=""):
    """Shared masters. A second call must not re-create the same unique codes.

    A05 used to set up a duplicate master by hand and fail on the uniqueness
    contract instead of the link it meant to test (F26 item 3).
    """
    tag = f"-{suffix}" if suffix else ""
    hole_a = _post(client, "/api/v1/master-data/hole-sections", headers, {"code": f"17-1/2{tag}", "name": f"Surface{tag}"})
    hole_b = _post(client, "/api/v1/master-data/hole-sections", headers, {"code": f"12-1/4{tag}", "name": f"Intermediate{tag}"})
    phase = _post(client, "/api/v1/master-data/phases", headers, {"code": f"DRL{tag}", "name": f"Drilling{tag}"})
    activity = _post(client, "/api/v1/master-data/activities", headers, {"code": f"DRL{tag}", "name": f"Drilling Ahead{tag}"})
    rig = _post(client, "/api/v1/rig-well/rigs", headers, {"rig_code": f"RIG-1{tag}", "rig_name": f"Rig One{tag}", "remarks": ""})
    block = _post(client, "/api/v1/rig-well/blocks", headers, {"block_code": f"B1{tag}", "block_name": f"Block 1{tag}", "description": ""})
    return {"hole_a": hole_a, "hole_b": hole_b, "phase": phase, "activity": activity, "rig": rig, "block": block}


def _create_well(client, headers, master, code="WELL-1"):
    return _post(client, "/api/v1/rig-well/wells", headers, {
        "rig_id": master["rig"]["id"],
        "block_id": master["block"]["id"],
        "well_code": code,
        "well_name": f"Well {code}",
        "well_location": "Field A",
        "objective": "Appraisal",
        "remarks": "",
    })


def _configure(client, headers, well_id, rows, *, path_selection=None, depth_unit="m"):
    payload = {"depth_unit": depth_unit, "sections": rows}
    if path_selection is not None:
        payload["path_selection"] = path_selection
    response = client.put(f"/api/v1/rig-well/wells/{well_id}/configuration", headers=headers, json=payload)
    if response.status_code == 409 and "Reopen it as Draft" in response.text:
        # Editing is allowed only on a Draft plan; roll back the plan status
        # (the owner holds rig-well:rollback) and retry the same payload.
        reopened = client.post(
            f"/api/v1/rig-well/wells/{well_id}/transition",
            headers=headers, json={"action": "draft", "remarks": "Reopen plan for edit"},
        )
        assert reopened.status_code == 200, reopened.text
        response = client.put(
            f"/api/v1/rig-well/wells/{well_id}/configuration", headers=headers, json=payload
        )
    assert response.status_code == 200, response.text
    return response.json()


def _approved_mh_revision(client, headers, approver_headers, well_id, master, *,
                          adds_path_type="MH", to_depth="3600", reason="Main hole added during PH",
                          ranges=None):
    """Record and approve a real drilling revision that adds a Main Hole (F11)."""
    plan = ranges or [("hole_a", 0, 1000), ("hole_b", 1000, int(to_depth))]
    payload = {
        "configuration_scope": "drilling",
        "reason": reason,
        "sow_summary": "",
        "adds_path_type": adds_path_type,
        "sections": [
            {
                "hole_section_id": master[hole_key]["id"],
                "from_depth": str(from_depth),
                "to_depth": str(range_to),
                "remarks": "",
                "work_kind": "new_hole",
                "phases": [{"phase_id": master["phase"]["id"], "days": "5", "remarks": ""}],
            }
            for hole_key, from_depth, range_to in plan
        ],
    }
    created = client.post(
        f"/api/v1/rig-well/wells/{well_id}/plan-adjustments", headers=headers, json=payload
    )
    assert created.status_code == 201, created.text
    adjustment = created.json()
    approved = client.post(
        f"/api/v1/rig-well/plan-adjustments/{adjustment['id']}/approve",
        headers=approver_headers,
        json={"remarks": "Approved by drilling authority"},
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "approved"
    return body


def _section(master, hole_key, from_depth, to_depth, *, instance_id=None, path_id=None,
             path_role=None, drilling_kind=None, days="5"):
    row = {
        "hole_section_id": master[hole_key]["id"],
        "from_depth": str(from_depth),
        "to_depth": str(to_depth),
        "remarks": "",
        "phases": [{"phase_id": master["phase"]["id"], "days": days, "remarks": ""}],
    }
    if instance_id:
        row["instance_id"] = instance_id
    if path_id:
        row["path_id"] = path_id
    if path_role:
        row["path_role"] = path_role
    if drilling_kind:
        row["drilling_kind"] = drilling_kind
    return row


def _enable_enhanced(client, headers):
    response = client.put("/api/v1/rig-well/rollout", headers=headers, json={"enhanced_writes": True, "enhanced_reporting": True})
    assert response.status_code == 200, response.text
    return response.json()


def _paths(client, headers, well_id):
    response = client.get(f"/api/v1/rig-well/wells/{well_id}/paths", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _record_interval(client, headers, well_id, payload, status=201):
    response = client.post(f"/api/v1/rig-well/wells/{well_id}/intervals", headers=headers, json=payload)
    assert response.status_code == status, response.text
    return response.json()


def _verify_interval(client, headers, well_id, interval_id, state="verified", reason="Driller log signed"):
    response = client.post(
        f"/api/v1/rig-well/wells/{well_id}/intervals/{interval_id}/verify",
        headers=headers,
        json={"state": state, "reason": reason},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _meterage(client, headers, well_id, **params):
    response = client.get(f"/api/v1/rig-well/wells/{well_id}/meterage", headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _configured_ph_well(client, headers, master, code="WELL-PH"):
    """PH-only well with 0–1,000 m and 1,000–3,000 m, enhanced writes on."""
    _enable_enhanced(client, headers)
    well = _create_well(client, headers, master, code)
    config = _configure(client, headers, well["id"], [
        _section(master, "hole_a", 0, 1000),
        _section(master, "hole_b", 1000, 3000),
    ], path_selection="ph")
    _authorize_drilling(client, headers, well["id"])
    _activate_path(client, headers, well["id"], config["sections"][0]["path_id"])
    return well, config


def _authorize_drilling(client, headers, well_id):
    return _post(client, f"/api/v1/rig-well/wells/{well_id}/transition", headers,
                 {"action": "configure", "remarks": "Plan checked"}, status=200)


def _activate_path(client, headers, well_id, path_id):
    return _post(client, f"/api/v1/rig-well/wells/{well_id}/paths/{path_id}/transition", headers,
                 {"status": "active"}, status=200)


# --------------------------------------------------------------------------- #
# A23 — PH-only configuration, conventional default, PH+MH at outset
# --------------------------------------------------------------------------- #


def test_a23_ph_only_configuration_has_no_mh_placeholder_and_defaults_unchanged():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        _enable_enhanced(client, headers)

        # PH-only: exactly one Pilot Hole, no MH placeholder, no MH instances.
        well_ph = _create_well(client, headers, master, "WELL-PH")
        _configure(client, headers, well_ph["id"], [
            _section(master, "hole_a", 0, 1000),
            _section(master, "hole_b", 1000, 3000),
        ], path_selection="ph")
        tree = _paths(client, headers, well_ph["id"])
        assert [p["path_code"] for p in tree["paths"]] == ["PH-01"]
        assert tree["paths"][0]["path_type"] == "PH"
        assert tree["paths"][0]["origin"] == "original"
        assert all(section["path_id"] == tree["paths"][0]["id"] for section in tree["sections"])
        assert len(tree["sections"]) == 2
        assert all(section["original_planned_from_m"] is None for section in tree["sections"])
        _authorize_drilling(client, headers, well_ph["id"])
        authorized = _paths(client, headers, well_ph["id"])
        assert all(section["original_planned_from_m"] is not None for section in authorized["sections"])

        # Conventional default: exactly MH-01, byte-for-byte legacy behaviour.
        well_default = _create_well(client, headers, master, "WELL-DEF")
        _configure(client, headers, well_default["id"], [
            _section(master, "hole_a", 0, 500),
        ])
        tree_default = _paths(client, headers, well_default["id"])
        assert [p["path_code"] for p in tree_default["paths"]] == ["MH-01"]

        # PH with MH at outset: both created, sections assigned by path_role.
        well_both = _create_well(client, headers, master, "WELL-BOTH")
        config_both = _configure(client, headers, well_both["id"], [
            _section(master, "hole_a", 0, 1000, path_role="PH"),
            _section(master, "hole_a", 0, 1000, path_role="MH", drilling_kind="enlargement"),
            _section(master, "hole_b", 1000, 3000, path_role="MH"),
        ], path_selection="ph_mh")
        tree_both = _paths(client, headers, well_both["id"])
        assert sorted(p["path_type"] for p in tree_both["paths"]) == ["MH", "PH"]
        ph_id = next(p["id"] for p in tree_both["paths"] if p["path_type"] == "PH")
        mh_id = next(p["id"] for p in tree_both["paths"] if p["path_type"] == "MH")
        # Every row carries its durable identity (path + instance + WB code).
        assert all(row["path_id"] and row["instance_id"] and row["wb_code"] for row in config_both["sections"])
        by_role = {}
        for row in config_both["sections"]:
            by_role.setdefault(row["path_id"], []).append(row)
        assert len(by_role[ph_id]) == 1
        assert len(by_role[mh_id]) == 2
        # The enlargement occurrence is not eligible new-drilling length.
        enlargement = next(
            r for r in config_both["sections"]
            if r["path_id"] == mh_id and Decimal(str(r["from_depth"])) == 0
        )
        assert enlargement["drilling_kind"] == "enlargement"


# --------------------------------------------------------------------------- #
# A24 — late MH added once through the guarded command; original stays frozen
# --------------------------------------------------------------------------- #


def test_a24_late_mh_is_added_once_and_never_extends_the_original_plan():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, config = _configured_ph_well(client, headers, master)
        original_before = Decimal(_meterage(client, headers, well["id"])["original_planned_new_m"])
        assert original_before == Decimal("3000.000")
        section_ids = [section["instance_id"] for section in config["sections"]]

        # Enhanced writes must be on (they are — _configured_ph_well enabled them).
        # A late MH must reference the approved plan adjustment that authorizes it.
        missing_adjustment = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths",
            headers=headers,
            json={"path_type": "MH", "origin": "added_by_revision"},
        )
        assert missing_adjustment.status_code == 422
        assert "plan adjustment" in missing_adjustment.json()["detail"].lower()

        # A fictitious reference is not authority — it is refused, and nothing
        # about the well changes (F09).
        fake = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths",
            headers=headers,
            json={
                "path_type": "MH",
                "origin": "added_by_revision",
                "plan_adjustment_id": "pa-late-mh-001",
                "planned_td": "3600",
            },
        )
        assert fake.status_code == 422
        assert "does not exist" in fake.json()["detail"]
        assert [p["path_code"] for p in _paths(client, headers, well["id"])["paths"]] == ["PH-01"]

        approver_headers = login(client, email="approver@example.com")
        revision = _approved_mh_revision(
            client, headers, approver_headers, well["id"], master
        )
        created = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths",
            headers=headers,
            json={
                "path_type": "MH",
                "origin": "added_by_revision",
                "plan_adjustment_id": revision["id"],
                "planned_td": "3600",
                "remarks": "Main hole decided during PH",
            },
        )
        assert created.status_code == 201, created.text
        mh = created.json()
        assert mh["path_code"] == "MH-01"
        assert mh["origin"] == "added_by_revision"

        # Replaying the same approved identity returns the same MH.
        duplicate = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths",
            headers=headers,
            json={
                "path_type": "MH",
                "origin": "added_by_revision",
                "plan_adjustment_id": revision["id"],
            },
        )
        assert duplicate.status_code == 201, duplicate.text
        assert duplicate.json()["id"] == mh["id"]
        approved_again = _post(client, f"/api/v1/rig-well/plan-adjustments/{revision['id']}/approve",
                               approver_headers, {"remarks": "Retry same revision"}, status=200)
        assert approved_again["approved_at"] == revision["approved_at"]

        tree = _paths(client, headers, well["id"])
        assert sorted(p["path_code"] for p in tree["paths"]) == ["MH-01", "PH-01"]
        assert next(p for p in tree["paths"] if p["path_type"] == "PH")["status"] == "active"
        assert [s["id"] for s in tree["sections"] if s["path_id"] != mh["id"]] == section_ids
        mh_sections = [s for s in tree["sections"] if s["path_id"] == mh["id"]]
        assert len(mh_sections) == 2
        assert all(s["origin"] == "added_by_revision" and s["original_planned_from_m"] is None for s in mh_sections)
        assert {s["id"] for s in mh_sections} == {s["section_instance_id"] for s in revision["sections_after"] if s["path_id"] == mh["id"]}
        saved = client.get(f"/api/v1/rig-well/wells/{well['id']}/configuration", headers=headers).json()
        assert [Decimal(str(s["to_depth"])) for s in saved["sections"] if s["path_id"] == mh["id"]] == [1000, 3600]
        assert all(len(s["phases"]) == 1 for s in saved["sections"])

        rollup = _meterage(client, headers, well["id"])
        assert Decimal(rollup["original_planned_new_m"]) == original_before
        assert Decimal(rollup["revised_planned_new_m"]) == 6600
        mh_meterage = next(p for p in rollup["paths"] if p["path_id"] == mh["id"])
        assert Decimal(mh_meterage["planned_td_m"]) == 3600
        assert Decimal(mh_meterage["first_authorized_target_m"]) == 3600
        assert Decimal(mh_meterage["original_planned_new_m"]) == 0
        assert Decimal(mh_meterage["revised_planned_new_m"]) == 3600


# --------------------------------------------------------------------------- #
# A25 — sidetrack only from an actual field decision; origin stays unplanned
# --------------------------------------------------------------------------- #


def test_a25_sidetrack_gates_and_unplanned_origin_for_life():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, config = _configured_ph_well(client, headers, master)
        tree = _paths(client, headers, well["id"])
        ph = tree["paths"][0]
        instance_id = config["sections"][0]["instance_id"]

        # 1. No route creates an ST up front.
        direct = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths",
            headers=headers,
            json={"path_type": "ST", "origin": "original"},
        )
        assert direct.status_code == 422
        # The body schema allows PH/MH only, so ST never reaches the command;
        # the command itself repeats the same refusal for defensive depth.
        detail = direct.json()["detail"]
        message = detail if isinstance(detail, str) else str(detail)
        assert "ST" in message or "PH" in message or "Initiate Sidetrack" in message

        # 2. No verified physical drilling → no sidetrack.
        early = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{ph['id']}/sidetracks",
            headers=headers,
            json={
                "decision_at": datetime.now(timezone.utc).isoformat(),
                "reason": "Stuck pipe at 850 m",
                "evidence": "Incident report IR-01",
                "kickoff_md": "850",
            },
        )
        assert early.status_code == 409
        assert "verified physical drilling" in early.json()["detail"]

        # A pending interval is not evidence either.
        pending = _record_interval(client, headers, well["id"], {
            "path_id": ph["id"], "section_instance_id": instance_id,
            "from_md": "0", "to_md": "1000", "work_kind": "new_hole",
            "evidence": "Day 1 driller log",
        })
        still_early = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{ph['id']}/sidetracks",
            headers=headers,
            json={
                "decision_at": datetime.now(timezone.utc).isoformat(),
                "reason": "Stuck pipe at 850 m",
                "evidence": "Incident report IR-01",
                "kickoff_md": "850",
            },
        )
        assert still_early.status_code == 409
        _verify_interval(client, headers, well["id"], pending["id"])

        # 3. Field-decision validation: future decisions, thin reasons, missing
        #    evidence and out-of-range kick-offs are all refused.
        future = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{ph['id']}/sidetracks",
            headers=headers,
            json={
                "decision_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
                "reason": "Stuck pipe",
                "evidence": "IR-01",
                "kickoff_md": "850",
            },
        )
        assert future.status_code == 422
        assert "future" in future.json()["detail"]

        thin_reason = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{ph['id']}/sidetracks",
            headers=headers,
            json={
                "decision_at": datetime.now(timezone.utc).isoformat(),
                "reason": "x",
                "evidence": "IR-01",
                "kickoff_md": "850",
            },
        )
        assert thin_reason.status_code == 422

        no_evidence = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{ph['id']}/sidetracks",
            headers=headers,
            json={
                "decision_at": datetime.now(timezone.utc).isoformat(),
                "reason": "Stuck pipe at 850 m",
                "evidence": "   ",
                "kickoff_md": "850",
            },
        )
        assert no_evidence.status_code == 422

        out_of_range = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{ph['id']}/sidetracks",
            headers=headers,
            json={
                "decision_at": datetime.now(timezone.utc).isoformat(),
                "reason": "Stuck pipe at 1,500 m",
                "evidence": "IR-02",
                "kickoff_md": "1500",
            },
        )
        assert out_of_range.status_code == 422
        assert "not inside the parent's verified drilling" in out_of_range.json()["detail"]

        # 4. The real field decision opens the ST with a server-stamped origin.
        decision_at = datetime.now(timezone.utc).isoformat()
        created = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{ph['id']}/sidetracks",
            headers=headers,
            json={
                "decision_at": decision_at,
                "reason": "Stuck pipe at 850 m, abandon PH ahead",
                "evidence": "Incident report IR-01 + superintendent approval",
                "kickoff_md": "850",
                "parent_section_instance_id": instance_id,
                "proposed_td": "3200",
            },
        )
        assert created.status_code == 201, created.text
        st = created.json()
        assert st["path_type"] == "ST"
        assert st["path_code"] == "ST-01"
        assert st["origin"] == "unplanned_field_decision"
        assert st["parent_path_id"] == ph["id"]
        assert st["status"] == "field_decision"

        # 5. The origin survives every later workflow (config re-save, reads).
        _configure(client, headers, well["id"], [
            _section(master, "hole_a", 0, 1000, instance_id=config["sections"][0]["instance_id"]),
            _section(master, "hole_b", 1000, 3000, instance_id=config["sections"][1]["instance_id"]),
        ])
        tree_after = _paths(client, headers, well["id"])
        st_after = next(p for p in tree_after["paths"] if p["path_type"] == "ST")
        assert st_after["origin"] == "unplanned_field_decision"

        # 6. Ladder: field_decision → active → completed; never back to planned.
        active = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{st['id']}/transition",
            headers=headers,
            json={"status": "active", "reason": "Kicked off at 850 m"},
        )
        assert active.status_code == 200, active.text
        back_to_planned = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{st['id']}/transition",
            headers=headers,
            json={"status": "planned", "reason": "rewind"},
        )
        assert back_to_planned.status_code == 422, back_to_planned.text
        detail = str(back_to_planned.json()["detail"]).lower()
        assert "planned" in detail or "literal_error" in detail
        completed = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{st['id']}/transition",
            headers=headers,
            json={"status": "completed", "reason": "Reached 3,150 m TD"},
        )
        assert completed.status_code == 200, completed.text
        terminal = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{st['id']}/transition",
            headers=headers,
            json={"status": "active", "reason": "reopen attempt"},
        )
        assert terminal.status_code == 409


# --------------------------------------------------------------------------- #
# A05 — nested sidetracks and invalid parent links
# --------------------------------------------------------------------------- #


def test_a05_nested_sidetrack_and_invalid_links_are_refused():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, config = _configured_ph_well(client, headers, master)
        tree = _paths(client, headers, well["id"])
        ph = tree["paths"][0]

        first_interval = _record_interval(client, headers, well["id"], {
            "path_id": ph["id"], "from_md": "0", "to_md": "1000", "work_kind": "new_hole",
            "evidence": "Driller log",
        })
        _verify_interval(client, headers, well["id"], first_interval["id"])
        st1_response = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{ph['id']}/sidetracks",
            headers=headers,
            json={
                "decision_at": datetime.now(timezone.utc).isoformat(),
                "reason": "Kick at 850 m",
                "evidence": "IR-10",
                "kickoff_md": "850",
            },
        )
        assert st1_response.status_code == 201, st1_response.text
        st1 = st1_response.json()
        _configure(client, headers, well["id"], [
            _section(master, "hole_a", 0, 1000, instance_id=config["sections"][0]["instance_id"]),
            _section(master, "hole_b", 1000, 3000, instance_id=config["sections"][1]["instance_id"]),
            _section(master, "hole_b", 850, 1400, path_id=st1["id"]),
        ])
        _authorize_drilling(client, headers, well["id"])
        _activate_path(client, headers, well["id"], st1["id"])

        # A recorded incident alone creates nothing on the ST path until its own
        # verified drilling exists.
        st_interval = _record_interval(client, headers, well["id"], {
            "path_id": st1["id"], "from_md": "850", "to_md": "1400", "work_kind": "new_hole",
            "evidence": "ST driller log",
        })
        _verify_interval(client, headers, well["id"], st1["id"] and st_interval["id"])

        # Nested ST-02 from ST-01: allowed once ST-01 has verified drilling.
        st2_response = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{st1['id']}/sidetracks",
            headers=headers,
            json={
                "decision_at": datetime.now(timezone.utc).isoformat(),
                "reason": "Second kick at 1,200 m",
                "evidence": "IR-11",
                "kickoff_md": "1200",
            },
        )
        assert st2_response.status_code == 201, st2_response.text
        st2 = st2_response.json()
        assert st2["parent_path_id"] == st1["id"]
        assert st2["path_code"] == "ST-02"

        # A parent from another workspace/well is refused.
        other_master = _master_data(client, headers, suffix="other")
        other_well = _create_well(client, headers, other_master, "WELL-OTHER")
        _configure(client, headers, other_well["id"], [_section(other_master, "hole_a", 0, 500)], path_selection="ph")
        other_tree = _paths(client, headers, other_well["id"])
        foreign = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{other_tree['paths'][0]['id']}/sidetracks",
            headers=headers,
            json={
                "decision_at": datetime.now(timezone.utc).isoformat(),
                "reason": "Foreign parent attempt",
                "evidence": "x",
                "kickoff_md": "100",
            },
        )
        assert foreign.status_code == 404

        # Self-parenting cannot be expressed: the ST-01 origin row still points
        # at PH-01 and no route allows a path to parent itself.
        tree_final = _paths(client, headers, well["id"])
        assert all(p["id"] != p["parent_path_id"] for p in tree_final["paths"] if p["parent_path_id"])
        codes = [p["path_code"] for p in tree_final["paths"]]
        assert len(codes) == len(set(codes))


# --------------------------------------------------------------------------- #
# Rollout gate — enhanced writes off by default (section 9.1)
# --------------------------------------------------------------------------- #


def test_rollout_gate_blocks_enhanced_writes_until_enabled_and_reads_stay_open():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well = _create_well(client, headers, master, "WELL-ROLL")
        disabled = client.put(f"/api/v1/rig-well/wells/{well['id']}/configuration", headers=headers,
                              json={"depth_unit": "m", "path_selection": "ph", "sections": [_section(master, "hole_a", 0, 500)]})
        assert disabled.status_code == 409
        assert disabled.headers["X-Error-Code"] == "WELLBORE_WRITES_DISABLED"
        read_disabled = client.get(f"/api/v1/rig-well/wells/{well['id']}/meterage", headers=headers)
        assert read_disabled.status_code == 409
        assert read_disabled.headers["X-Error-Code"] == "WELLBORE_REPORTING_DISABLED"
        assert client.put("/api/v1/rig-well/rollout", headers=headers, json={"enhanced_writes": True}).status_code == 422
        _enable_enhanced(client, headers)
        config = _configure(client, headers, well["id"], [_section(master, "hole_a", 0, 500)], path_selection="ph")
        _authorize_drilling(client, headers, well["id"])
        _activate_path(client, headers, well["id"], config["sections"][0]["path_id"])
        assert client.put("/api/v1/rig-well/rollout", headers=headers,
                          json={"enhanced_writes": False, "enhanced_reporting": True}).status_code == 200
        # Reads work with management off and reporting explicitly enabled.
        tree = _paths(client, headers, well["id"])
        assert tree["enhanced_writes"] is False
        assert [p["path_code"] for p in tree["paths"]] == ["PH-01"]

        # Enhanced writes are refused until the workspace enables them.
        blocked = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths",
            headers=headers,
            json={"path_type": "MH", "origin": "added_by_revision", "plan_adjustment_id": "pa-1"},
        )
        assert blocked.status_code == 409
        assert "Enhanced wellbore writes are disabled" in blocked.json()["detail"]

        enabled = _enable_enhanced(client, headers)
        assert enabled["enhanced_writes"] is True
        approver_headers = login(client, email="approver@example.com")
        revision = _approved_mh_revision(client, headers, approver_headers, well["id"], master)
        allowed = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths",
            headers=headers,
            json={
                "path_type": "MH",
                "origin": "added_by_revision",
                "plan_adjustment_id": revision["id"],
            },
        )
        assert allowed.status_code == 201, allowed.text

        # Only an owner may flip the switch.
        south = login(client, "south")
        assert client.put("/api/v1/rig-well/rollout", headers=south, json={"enhanced_writes": False}).status_code == 200


# --------------------------------------------------------------------------- #
# A27/A28 + A30/A31/A32 — exact conversion, unions, corrections, meterage
# --------------------------------------------------------------------------- #


def test_a27_a28_exact_conversion_and_union_arithmetic():
    # Exact international foot, rounded once to the 3 dp presentation quantum.
    assert depth_to_meters(Decimal("1"), "ft") == Decimal("0.305")  # 0.3048 → 0.305
    assert depth_to_meters(Decimal("1000"), "ft") == Decimal("304.800")
    assert depth_to_meters(Decimal("3281"), "ft") == Decimal("1000.049")
    assert depth_to_meters(Decimal("10000"), "ft") == Decimal("3048.000")
    assert depth_to_meters(Decimal("304.8"), "m") == Decimal("304.800")
    # Legacy as-issued reproduction stays reproducible (A45).
    assert legacy_depth_to_meters(Decimal("3281"), "ft") == Decimal("1000.000")

    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, config = _configured_ph_well(client, headers, master)
        tree = _paths(client, headers, well["id"])
        ph = tree["paths"][0]

        # Ten adjoining 1-ft increments union to 3.048 m, not 3.050.
        for foot in range(10):
            interval = _record_interval(client, headers, well["id"], {
                "path_id": ph["id"], "from_md": str(foot), "to_md": str(foot + 1),
                "input_unit": "ft", "work_kind": "new_hole", "evidence": f"ft block {foot}",
            })
            _verify_interval(client, headers, well["id"], interval["id"])
        rollup = _meterage(client, headers, well["id"])
        per_path = next(p for p in rollup["paths"] if p["path_id"] == ph["id"])
        assert Decimal(per_path["actual_new_m"]) == Decimal("3.048")

        # A second pass over the same range adds zero new metres.
        repeat = _record_interval(client, headers, well["id"], {
            "path_id": ph["id"], "from_md": "0", "to_md": "10", "work_kind": "repeat_pass",
            "evidence": "Reamed through",
        })
        _verify_interval(client, headers, well["id"], repeat["id"])
        rollup = _meterage(client, headers, well["id"])
        per_path = next(p for p in rollup["paths"] if p["path_id"] == ph["id"])
        assert Decimal(per_path["actual_new_m"]) == Decimal("3.048")
        assert Decimal(per_path["other_work_m"]) == Decimal("10.000")


def test_a31_corrections_supersede_and_pending_evidence_is_excluded():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, config = _configured_ph_well(client, headers, master)
        tree = _paths(client, headers, well["id"])
        ph = tree["paths"][0]

        first = _record_interval(client, headers, well["id"], {
            "path_id": ph["id"], "from_md": "0", "to_md": "100", "work_kind": "new_hole",
            "evidence": "Log A",
        })
        second = _record_interval(client, headers, well["id"], {
            "path_id": ph["id"], "from_md": "90", "to_md": "150", "work_kind": "new_hole",
            "evidence": "Log B",
        })
        # Pending evidence is visible separately and excluded from certified totals.
        rollup = _meterage(client, headers, well["id"])
        assert rollup["pending_evidence_count"] == 2
        assert Decimal(rollup["actual_new_m"]) == Decimal("0.000")

        _verify_interval(client, headers, well["id"], first["id"])
        _verify_interval(client, headers, well["id"], second["id"])
        rollup = _meterage(client, headers, well["id"])
        assert rollup["pending_evidence_count"] == 0
        assert Decimal(rollup["actual_new_m"]) == Decimal("150.000")  # union, overlap once

        # A trip to 120 m does not erase drilled length; it is other work.
        trip = _record_interval(client, headers, well["id"], {
            "path_id": ph["id"], "from_md": "120", "to_md": "120", "work_kind": "trip",
            "evidence": "Bit trip",
        })
        _verify_interval(client, headers, well["id"], trip["id"])
        assert Decimal(_meterage(client, headers, well["id"])["actual_new_m"]) == Decimal("150.000")

        # Correction: the second advance really ended at 145 m. The proposal
        # does NOT disturb the approved evidence (F07) — 150 m still counts
        # while it is pending, and only an approval moves the total once.
        corrected = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/intervals/{second['id']}/correct",
            headers=headers,
            json={"to_md": "145", "reason": "Survey tie-in corrected", "evidence": "Survey S-9"},
        )
        assert corrected.status_code == 200, corrected.text
        replacement = corrected.json()
        assert replacement["supersedes_id"] == second["id"]
        assert replacement["verification_state"] == "pending"
        assert Decimal(_meterage(client, headers, well["id"])["actual_new_m"]) == Decimal("150.000")

        # A second correction of the same evidence waits for the open decision.
        competing = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/intervals/{second['id']}/correct",
            headers=headers,
            json={"to_md": "140", "reason": "Competing correction"},
        )
        assert competing.status_code == 409

        _verify_interval(client, headers, well["id"], replacement["id"])
        rollup = _meterage(client, headers, well["id"])
        assert Decimal(rollup["actual_new_m"]) == Decimal("145.000")  # 0–100 ∪ 90–145

        rows = client.get(f"/api/v1/rig-well/wells/{well['id']}/intervals", headers=headers).json()
        original_row = next(row for row in rows if row["id"] == second["id"])
        # The as-issued row keeps its own approval and its own bounds; it is
        # simply no longer the effective version.
        assert original_row["verification_state"] == "verified"
        assert original_row["superseded_at"] is not None
        assert original_row["effective"] is False
        assert Decimal(original_row["to_md_m"]) == Decimal("150.000")

        # As-of reads still reproduce the certified figure of the earlier run:
        # an instant before the replacement took effect sees the 150 m union.
        superseded_at = datetime.fromisoformat(original_row["superseded_at"])
        if superseded_at.tzinfo is None:
            superseded_at = superseded_at.replace(tzinfo=timezone.utc)
        verified_at = datetime.fromisoformat(original_row["verified_at"])
        if verified_at.tzinfo is None:
            verified_at = verified_at.replace(tzinfo=timezone.utc)
        historical = _meterage(client, headers, well["id"], as_of=verified_at.isoformat())
        assert Decimal(historical["actual_new_m"]) == Decimal("150.000")
        assert Decimal(_meterage(client, headers, well["id"], as_of=superseded_at.isoformat())["actual_new_m"]) == 145

        # Replaying the decision is refused (it is made once).
        replay = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/intervals/{replacement['id']}/verify",
            headers=headers,
            json={"state": "verified", "reason": "Replay"},
        )
        assert replay.status_code == 409

        # Rejecting verification keeps the row but excludes it from totals.
        rejected = _record_interval(client, headers, well["id"], {
            "path_id": ph["id"], "from_md": "145", "to_md": "900", "work_kind": "new_hole",
            "evidence": "Unverified claim",
        })
        _verify_interval(client, headers, well["id"], rejected["id"], state="rejected", reason="No driller sign-off")
        assert Decimal(_meterage(client, headers, well["id"])["actual_new_m"]) == Decimal("145.000")


def test_a30_a32_planned_remaining_out_of_plan_enlargement_and_period_split():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        # PH plans 0–100 m only (one short section), first config freezes it.
        _enable_enhanced(client, headers)
        well = _create_well(client, headers, master, "WELL-MET")
        _configure(client, headers, well["id"], [
            _section(master, "hole_a", 0, 100),
        ], path_selection="ph")
        client.post(
            f"/api/v1/rig-well/wells/{well['id']}/transition",
            headers=headers, json={"action": "configure", "remarks": "checked"},
        )
        tree = _paths(client, headers, well["id"])
        ph = tree["paths"][0]

        _activate_path(client, headers, well["id"], ph["id"])
        # Late MH plans its own new-hole range (cross-path overlap is legal).
        # A placeholder reference is refused first — only a real approved
        # revision authorizes the path (F09).
        placeholder = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths",
            headers=headers,
            json={"path_type": "MH", "origin": "added_by_revision", "plan_adjustment_id": "pa-1"},
        )
        assert placeholder.status_code == 422
        approver_headers = login(client, email="approver@example.com")
        revision = _approved_mh_revision(
            client, headers, approver_headers, well["id"], master,
            ranges=[("hole_a", 0, 100)],
        )
        mh_response = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths",
            headers=headers,
            json={
                "path_type": "MH",
                "origin": "added_by_revision",
                "plan_adjustment_id": revision["id"],
            },
        )
        assert mh_response.status_code == 201, mh_response.text
        mh = mh_response.json()
        _activate_path(client, headers, well["id"], mh["id"])
        tree = _paths(client, headers, well["id"])
        mh_instance = next(s for s in tree["sections"] if s["path_id"] == mh["id"])
        assert mh_instance["origin"] == "added_by_revision"
        assert mh_instance["original_planned_from_m"] is None

        # PH drills 0–120 (20 m out of plan); MH drills 0–70 (30 m remaining).
        ph_interval = _record_interval(client, headers, well["id"], {
            "path_id": ph["id"], "from_md": "0", "to_md": "120", "work_kind": "new_hole",
            "evidence": "PH log",
            # A real past December (the future-date rule stays enforced, F26).
            "effective_from": "2025-12-01T06:00:00+00:00",
        })
        _verify_interval(client, headers, well["id"], ph_interval["id"])
        mh_interval = _record_interval(client, headers, well["id"], {
            "path_id": mh["id"], "from_md": "0", "to_md": "70", "work_kind": "new_hole",
            "evidence": "MH log",
            "effective_from": "2025-12-20T06:00:00+00:00",
        })
        _verify_interval(client, headers, well["id"], mh_interval["id"])

        rollup = _meterage(client, headers, well["id"])
        # Original = PH first-authorized 100 only; revised = 100 + 100.
        assert Decimal(rollup["original_planned_new_m"]) == Decimal("100.000")
        assert Decimal(rollup["revised_planned_new_m"]) == Decimal("200.000")
        assert Decimal(rollup["actual_new_m"]) == Decimal("190.000")
        assert Decimal(rollup["variance_vs_original_m"]) == Decimal("90.000")
        assert Decimal(rollup["variance_vs_revised_m"]) == Decimal("-10.000")
        # Remaining is per-path: PH has none (over-drilled), MH has 30.
        assert Decimal(rollup["remaining_m"]) == Decimal("30.000")
        # Out-of-plan excess on PH is reported separately, never netted away.
        assert Decimal(rollup["out_of_plan_m"]) == Decimal("20.000")

        # Dated point advances in December imply neither work nor an open
        # interval in January. The separate bounded test covers an actual split.
        january = _meterage(client, headers, well["id"], period_from="2026-01-01", period_to="2026-01-31")
        assert all(not p["missing_boundary_split"] for p in january["paths"])
        assert all(Decimal(p["work_in_period_new_m"]) == Decimal("0.000") for p in january["paths"])
        december = _meterage(client, headers, well["id"], period_from="2025-12-01", period_to="2025-12-31")
        assert Decimal(december["actual_new_m"]) == Decimal("190.000")
        assert all(not p["missing_boundary_split"] for p in december["paths"])


def test_p0_03_pending_late_mh_does_not_change_authority_and_stale_approval_is_atomic(monkeypatch):
    with TestClient(app) as client:
        headers = login(client)
        approver = login(client, email="approver@example.com")
        master = _master_data(client, headers)
        well, config = _configured_ph_well(client, headers, master)
        well_id = well["id"]
        route = f"/api/v1/rig-well/wells/{well_id}/plan-adjustments"
        proposed = {
            "reason": "Add independent Main Hole", "adds_path_type": "MH",
            "sections": [_section(master, "hole_a", 0, 1000), _section(master, "hole_b", 1000, 3600)],
        }
        assert "work_kind" in _post(client, route, headers, proposed, status=422)["detail"]
        proposed["sections"][0]["work_kind"] = "enlargement"
        proposed["sections"][1]["work_kind"] = "new_hole"
        draft = _post(client, route, headers, proposed)
        assert all(s["path_id"] is None and s["section_instance_id"] is None
                   for s in draft["sections_after"] if s["pair_key"].startswith("new-mh-s"))
        assert len(_paths(client, headers, well_id)["paths"]) == 1
        pending = _meterage(client, headers, well_id)
        assert Decimal(pending["revised_planned_new_m"]) == 3000
        assert Decimal(pending["pending_planned_new_m"]) == 5600
        assert Decimal(pending["pending_delta_m"]) == 2600
        decision = f"/api/v1/rig-well/plan-adjustments/{draft['id']}"
        _post(client, decision + "/approve", headers, {"remarks": "Cannot self approve"}, status=403)
        from fastapi import HTTPException
        from app.services import sow_adjustment

        materialize = sow_adjustment._materialize_main_hole

        def interrupted(*args):
            materialize(*args)  # real path/sections have been flushed, not committed
            raise HTTPException(status_code=503, detail="Simulated interruption before commit")

        with monkeypatch.context() as failure:
            failure.setattr(sow_adjustment, "_materialize_main_hole", interrupted)
            _post(client, decision + "/approve", approver, {"remarks": "Interrupted approval"}, status=503)
        after_failure = _paths(client, headers, well_id)
        assert len(after_failure["paths"]) == 1 and len(after_failure["sections"]) == 2
        assert _meterage(client, headers, well_id)["pending_proposal_count"] == 1
        _configure(client, headers, well_id, [
            _section(master, "hole_a", 0, 1000, instance_id=config["sections"][0]["instance_id"]),
            _section(master, "hole_b", 1000, 3050, instance_id=config["sections"][1]["instance_id"]),
        ])
        _authorize_drilling(client, headers, well_id)
        stale = client.post(decision + "/approve", headers=approver, json={"remarks": "Try stale draft"})
        assert stale.status_code == 409 and stale.headers["X-Error-Code"] == "PLAN_SUPERSEDED"
        assert len(_paths(client, headers, well_id)["paths"]) == 1
        _post(client, decision + "/void", approver, {"remarks": "Withdraw stale proposal"}, status=200)
        updated = _meterage(client, headers, well_id)
        assert Decimal(updated["original_planned_new_m"]) == 3000
        assert Decimal(updated["revised_planned_new_m"]) == 3050
        assert updated["pending_proposal_count"] == 0
        rebased = _post(client, route, headers, proposed)
        _post(client, f"/api/v1/rig-well/plan-adjustments/{rebased['id']}/approve", approver,
              {"remarks": "Approved against current PH"}, status=200)
        final = _meterage(client, headers, well_id)
        mh = next(path for path in final["paths"] if path["path_type"] == "MH")
        assert Decimal(mh["planned_td_m"]) == 3600
        assert Decimal(mh["first_authorized_target_m"]) == Decimal(mh["revised_planned_new_m"]) == 2600
        assert Decimal(final["revised_planned_new_m"]) == 5650


def test_p0_04_explicit_st_occurrence_must_contain_kickoff():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, config = _configured_ph_well(client, headers, master)
        well_id = well["id"]
        first, second = config["sections"]
        path_id = first["path_id"]
        advance = _record_interval(client, headers, well_id, {
            "path_id": path_id, "section_instance_id": first["instance_id"],
            "from_md": 0, "to_md": 1000, "input_unit": "ft",
        })
        _verify_interval(client, headers, well_id, advance["id"])
        route = f"/api/v1/rig-well/wells/{well_id}/paths/{path_id}/sidetracks"

        def decision(depth, instance_id=None, status=201):
            return _post(client, route, headers, {
                "decision_at": datetime.now(timezone.utc).isoformat(), "reason": "Lost string",
                "evidence": "Verified incident 001", "kickoff_md": depth, "incident_depth": 300,
                "parent_section_instance_id": instance_id,
            }, status=status)

        assert "contain" in decision(100, second["instance_id"], 422)["detail"]
        assert "verified drilling" in decision(500, first["instance_id"], 422)["detail"]
        assert len(_paths(client, headers, well_id)["paths"]) == 1
        assert decision(100, first["instance_id"])["path_code"] == "ST-01"
        boundary = _record_interval(client, headers, well_id, {
            "path_id": path_id, "section_instance_id": first["instance_id"], "from_md": 300, "to_md": 1000,
        })
        _verify_interval(client, headers, well_id, boundary["id"])
        assert "boundary" in decision(1000, status=422)["detail"]
        assert decision(1000, second["instance_id"])["path_code"] == "ST-02"


def test_p0_05_and_06_meterage_and_annual_use_chronological_wat_activity():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, config = _configured_ph_well(client, headers, master)
        well_id, section = well["id"], config["sections"][0]

        def year(year):
            response = client.get(f"/api/v1/rig-well/wellbore-annual?year={year}", headers=headers)
            assert response.status_code == 200, response.text
            return response.json()

        def record(start, end, effective_from, **extras):
            row = _record_interval(client, headers, well_id, {
                "path_id": section["path_id"], "section_instance_id": section["instance_id"],
                "from_md": start, "to_md": end, "input_unit": "ft", "effective_from": effective_from, **extras,
            })
            _verify_interval(client, headers, well_id, row["id"])
            return row

        def period(y):
            return _meterage(client, headers, well_id, period_from=f"{y}-01-01", period_to=f"{y}-12-31")["paths"][0]

        # 23:00 UTC is midnight WAT at the start of 2025. An isolated point
        # event earns one start and never implies work in a later year.
        advance = record(0, 1000, "2024-12-31T23:00:00Z")
        occurrence = _paths(client, headers, well_id)["sections"][0]
        assert occurrence["execution_state"] == "started"
        assert occurrence["start_evidence_interval_id"] == advance["id"]
        assert occurrence["verified_start_at"] == "2024-12-31T23:00:00+00:00"
        assert year(2024)["wells_worked"] == 0
        assert year(2025)["wells_worked"] == year(2025)["occurrences_started"] == 1
        assert year(2025)["path_starts_by_type"]["PH"] == 1
        assert year(2026)["wells_worked"] == year(2027)["wells_worked"] == 0
        assert Decimal(period(2025)["work_in_period_new_m"]) == Decimal("304.8")

        early = record(0, 1000, "2024-05-01T12:00:00Z")  # recorded/verified out of order
        assert Decimal(period(2024)["work_in_period_new_m"]) == Decimal("304.8")
        assert Decimal(period(2025)["work_in_period_new_m"]) == 0
        assert not period(2025)["missing_boundary_split"]
        assert year(2024)["occurrences_started"] == 1
        assert year(2025)["occurrences_started"] == year(2025)["wells_worked"] == 0

        corrected = _post(client, f"/api/v1/rig-well/wells/{well_id}/intervals/{early['id']}/correct",
                          headers, {"to_md": 500, "reason": "Review half-depth reading"}, status=200)
        assert Decimal(period(2025)["work_in_period_new_m"]) == 0
        _verify_interval(client, headers, well_id, corrected["id"])
        assert Decimal(period(2024)["work_in_period_new_m"]) == Decimal(period(2025)["work_in_period_new_m"]) == Decimal("152.4")
        assert year(2025)["wells_worked"] == 1 and year(2025)["occurrences_started"] == 0

        # Known activity on each side of WAT midnight, but no measured split
        # for metres. Reaming, a separate datum and future years do not add credit.
        record(1000, 1500, "2025-12-31T23:30:00+01:00", effective_to="2026-01-01T00:30:00+01:00")
        record(1500, 2000, "2026-03-01T12:00:00Z", work_kind="reaming")
        record(1500, 2000, "2026-03-01T12:00:00Z", datum="MSL")
        assert year(2026)["wells_worked"] == 1 and year(2026)["occurrences_started"] == 0
        assert year(2027)["wells_worked"] == 0
        assert period(2025)["missing_boundary_split"] and period(2026)["missing_boundary_split"]
        assert Decimal(period(2026)["work_in_period_new_m"]) == 0
        assert period(2026)["unresolved_datum_intervals"] == 1
        assert Decimal(_meterage(client, headers, well_id)["actual_new_m"]) == Decimal("457.2")


def test_p0_05_counts_verified_finish_separately_from_drilling_well_completion():
    from app.models import Well
    from app.models.drilling_path import WellSectionInstance

    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, config = _configured_ph_well(client, headers, master)
        completion_only = _create_well(client, headers, master, "COMP-ONLY")
        with SessionLocal() as db:
            drilling = db.get(Well, well["id"])
            drilling.drilling_spud_at = datetime(2025, 12, 31, 23, 30)  # already local WAT
            drilling.drilling_progress_completed_at = datetime(2027, 1, 1)
            completion = db.get(Well, completion_only["id"])
            completion.drilling_is_deleted = True
            completion.completion_spud_at = datetime(2026, 2, 1)
            completion.completion_progress_completed_at = datetime(2026, 3, 1)
            occurrence = db.get(WellSectionInstance, config["sections"][0]["instance_id"])
            occurrence.verified_start_at = datetime(2025, 12, 31, 22, 30, tzinfo=timezone.utc)
            occurrence.verified_finish_at = datetime(2025, 12, 31, 23, 30, tzinfo=timezone.utc)
            occurrence.execution_state = "completed"
            occurrence.evidence_state = "verified"
            db.commit()
        result = [client.get(f"/api/v1/rig-well/wellbore-annual?year={y}", headers=headers) for y in (2025, 2026, 2027)]
        assert all(response.status_code == 200 for response in result)
        previous, current, next_year = [response.json() for response in result]
        assert previous["wells_spudded"] == previous["occurrences_started"] == 1
        assert current["wells_spudded"] == current["wells_drilling_completed"] == current["occurrences_started"] == 0
        assert current["completion_spuds"] == current["completion_finishes"] == 1
        assert current["wb_outcomes"]["completed"] == current["occurrences_finished"] == 1
        assert next_year["wells_drilling_completed"] == next_year["distinct_wells_in_scope"] == 1


def test_p0_07_authorization_freezes_current_geometry_once():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        _enable_enhanced(client, headers)
        well_id = _create_well(client, headers, master)["id"]
        original = _configure(client, headers, well_id, [_section(master, "hole_a", 0, 1000)])
        instance_id = original["sections"][0]["instance_id"]
        draft = _meterage(client, headers, well_id)
        assert draft["first_authorized_target_m"] is None
        assert Decimal(draft["revised_planned_new_m"]) == 0
        _configure(client, headers, well_id, [_section(master, "hole_a", 0, 900, instance_id=instance_id)])
        _authorize_drilling(client, headers, well_id)
        approved = _meterage(client, headers, well_id)
        assert all(Decimal(approved[key]) == 900 for key in ("original_planned_new_m", "revised_planned_new_m", "first_authorized_target_m"))
        proposal = _post(client, f"/api/v1/rig-well/wells/{well_id}/plan-adjustments", headers, {
            "reason": "Propose target extension", "sections": [_section(master, "hole_a", 0, 950)],
        })
        pending = _meterage(client, headers, well_id)
        assert Decimal(pending["revised_planned_new_m"]) == 900
        assert Decimal(pending["pending_planned_new_m"]) == 950
        assert Decimal(pending["pending_delta_m"]) == 50
        _post(client, f"/api/v1/rig-well/plan-adjustments/{proposal['id']}/void", headers,
              {"remarks": "Return to configuration"}, status=200)
        _configure(client, headers, well_id, [_section(master, "hole_a", 0, 950, instance_id=instance_id)])
        assert Decimal(_meterage(client, headers, well_id)["revised_planned_new_m"]) == 900
        _authorize_drilling(client, headers, well_id)
        revised = _meterage(client, headers, well_id)
        assert Decimal(revised["original_planned_new_m"]) == 900
        assert Decimal(revised["revised_planned_new_m"]) == 950
        assert _paths(client, headers, well_id)["sections"][0]["id"] == instance_id


def test_a46_approved_recovery_publishes_geometry_without_rewriting_history():
    from sqlalchemy import select

    from app.models.drilling_path import WellDrilledInterval, WellPathOrigin, WellSectionInstance
    from app.models.rig_well import WellSection
    from app.models.sow_adjustment import WellPlanAdjustment

    with TestClient(app) as client:
        headers = login(client)
        approver = login(client, email="approver@example.com")
        other_workspace = login(client, organization="south")
        master = _master_data(client, headers)
        _enable_enhanced(client, headers)
        well = _create_well(client, headers, master)["id"]
        base = f"/api/v1/rig-well/wells/{well}"
        revisions = f"{base}/plan-adjustments"
        decision = "/api/v1/rig-well/plan-adjustments"
        config = _configure(client, headers, well, [_section(master, "hole_a", 0, 1000)], path_selection="ph")
        ph, ph_wb = config["sections"][0]["path_id"], config["sections"][0]["instance_id"]
        _authorize_drilling(client, headers, well)
        _activate_path(client, headers, well, ph)

        def advance(path, occurrence, start, end, kind="new_hole"):
            row = _record_interval(client, headers, well, {
                "path_id": path, "section_instance_id": occurrence, "from_md": str(start), "to_md": str(end),
                "work_kind": kind, "evidence": "Driller log",
            })
            return _verify_interval(client, headers, well, row["id"])

        advance(ph, ph_wb, 0, 1000)
        mh_grid = [_section(master, "hole_a", 0, 1000), _section(master, "hole_b", 1000, 3000)]
        mh_grid[0]["work_kind"], mh_grid[1]["work_kind"] = "enlargement", "new_hole"
        mh_revision = _post(client, revisions, headers, {
            "reason": "Add the Main Hole", "adds_path_type": "MH", "sections": mh_grid,
        })
        mh_signed = _post(client, f"{decision}/{mh_revision['id']}/approve", approver, {}, status=200)
        enlargement, mh_new = mh_signed["sections_after"][1:]
        mh, mh_wb = mh_new["path_id"], mh_new["section_instance_id"]
        _activate_path(client, headers, well, mh)
        advance(mh, enlargement["section_instance_id"], 0, 1000, "enlargement")
        actual_mh = advance(mh, mh_wb, 1000, 2600)
        st = _post(client, f"{base}/paths/{mh}/sidetracks", headers, {
            "decision_at": datetime.now(timezone.utc).isoformat(), "reason": "Stuck pipe",
            "evidence": "Signed incident log", "kickoff_md": "2200", "proposed_td": "3200",
            "incident_depth": "2600", "parent_section_instance_id": mh_wb,
        })["id"]
        prior_ids = {row["id"] for row in _paths(client, headers, well)["sections"]}
        grid = [
            {**_section(master, "hole_a", 0, 1000, path_id=ph), "section_instance_id": ph_wb, "work_kind": "new_hole"},
            {**mh_grid[0], "path_id": mh, "section_instance_id": enlargement["section_instance_id"]},
            {**mh_grid[1], "path_id": mh, "section_instance_id": mh_wb, "to_depth": "2600"},
            {**_section(master, "hole_b", 2200, 3200, path_id=st), "work_kind": "new_hole"},
        ]
        payload = {"reason": "Shorten the Main Hole and authorize recovery", "sections": grid}
        foreign_well = _create_well(client, headers, master, code="WELL-OTHER")["id"]
        foreign = _configure(client, headers, foreign_well, [_section(master, "hole_b", 0, 1000)])
        foreign_path = foreign["sections"][0]["path_id"]
        _post(client, revisions, headers, {**payload, "sections": [*grid[:-1], {**grid[-1], "path_id": foreign_path}]}, status=422)
        mismatched = {**payload, "sections": [*grid[:-1], {**grid[-1], "section_instance_id": mh_wb}]}
        _post(client, revisions, headers, mismatched, status=422)
        completion = client.put(f"{base}/configuration", headers=headers, json={
            "scope": "completion", "depth_unit": "m", "sections": [_section(master, "hole_a", 0, 1000)],
        })
        assert completion.status_code == 200, completion.text
        _post(client, f"{base}/transition", headers, {"action": "configure", "scope": "completion", "remarks": "Checked"}, status=200)
        _post(client, revisions, headers, {**payload, "configuration_scope": "completion"}, status=422)
        draft = _post(client, revisions, headers, payload)
        pending = _meterage(client, headers, well)
        assert Decimal(pending["revised_planned_new_m"]) == 3000
        assert Decimal(pending["pending_delta_m"]) == 600
        pending_st = next(p for p in pending["paths"] if p["path_id"] == st)
        assert pending_st["first_authorized_target_m"] is None and pending_st["planned_td_m"] is None
        assert {r["id"] for r in _paths(client, headers, well)["sections"]} == prior_ids
        _post(client, f"{decision}/{draft['id']}/approve", other_workspace, {}, status=404)
        with SessionLocal.begin() as db:
            db.scalar(select(WellPathOrigin).where(WellPathOrigin.path_id == st)).approval = "rejected"
        _post(client, f"{decision}/{draft['id']}/approve", approver, {}, status=409)
        assert {r["id"] for r in _paths(client, headers, well)["sections"]} == prior_ids
        with SessionLocal.begin() as db:
            db.scalar(select(WellPathOrigin).where(WellPathOrigin.path_id == st)).approval = "pending"
        _post(client, f"{decision}/{draft['id']}/void", approver, {}, status=200)
        _post(client, f"{decision}/{draft['id']}/approve", approver, {}, status=409)
        assert Decimal(_meterage(client, headers, well)["revised_planned_new_m"]) == 3000
        assert {r["id"] for r in _paths(client, headers, well)["sections"]} == prior_ids

        # Model a pre-fix signed grid: approval was stored, but no geometry
        # publication or ST occurrence existed. Neither reads nor retry repair it.
        old = _post(client, revisions, headers, payload)
        with SessionLocal.begin() as db:
            legacy = db.get(WellPlanAdjustment, old["id"])
            legacy.status, legacy.approved_by, legacy.approved_at = "approved", "Test Approver", datetime.now(timezone.utc)
        _post(client, f"{decision}/{old['id']}/approve", approver, {}, status=409)
        legacy_meterage = _meterage(client, headers, well)
        assert Decimal(legacy_meterage["revised_planned_new_m"]) == 3000
        assert next(p for p in legacy_meterage["paths"] if p["path_id"] == st)["first_authorized_target_m"] is None
        assert {r["id"] for r in _paths(client, headers, well)["sections"]} == prior_ids

        recovery = _post(client, revisions, headers, payload)
        cutoff = datetime.now(timezone.utc).isoformat()
        signed = _post(client, f"{decision}/{recovery['id']}/approve", approver, {}, status=200)
        st_row, = [r for r in signed["sections_after"] if r["path_id"] == st]
        st_wb = st_row["section_instance_id"]
        assert st_wb and st_wb not in prior_ids
        assert {r["id"] for r in _paths(client, headers, well)["sections"]} == prior_ids | {st_wb}
        _post(client, f"{decision}/{recovery['id']}/approve", approver, {}, status=409)
        _post(client, f"{decision}/{recovery['id']}/void", approver, {}, status=409)
        assert {r["id"] for r in _paths(client, headers, well)["sections"]} == prior_ids | {st_wb}
        before_approval = _meterage(client, headers, well, as_of=cutoff)
        assert Decimal(before_approval["revised_planned_new_m"]) == 3000
        assert next(p for p in before_approval["paths"] if p["path_id"] == st)["first_authorized_target_m"] is None
        assert Decimal(_meterage(client, headers, well, as_of=signed["approved_at"])["revised_planned_new_m"]) == 3600

        _activate_path(client, headers, well, st)
        st_actual = advance(st, st_wb, 2200, 3140)
        correction = _post(client, f"{base}/intervals/{st_actual['id']}/correct", headers, {
            "to_md": "3150", "reason": "Signed end-depth correction",
        }, status=200)
        assert correction["supersedes_id"] == st_actual["id"]
        assert Decimal(_meterage(client, headers, well)["actual_new_m"]) == 3540
        _verify_interval(client, headers, well, correction["id"])
        final = _meterage(client, headers, well)
        assert {key: Decimal(final[key]) for key in (
            "original_planned_new_m", "revised_planned_new_m", "actual_new_m", "enlargement_m",
            "remaining_m", "variance_vs_original_m", "variance_vs_revised_m", "out_of_plan_m",
        )} == dict(original_planned_new_m=1000, revised_planned_new_m=3600, actual_new_m=3550,
                  enlargement_m=1000, remaining_m=50, variance_vs_original_m=2550,
                  variance_vs_revised_m=-50, out_of_plan_m=0)
        by_path = {p["path_id"]: p for p in final["paths"]}
        assert Decimal(by_path[mh]["first_authorized_target_m"]) == 2000
        assert Decimal(by_path[mh]["planned_td_m"]) == 2600
        assert Decimal(by_path[st]["first_authorized_target_m"]) == 1000
        assert Decimal(by_path[st]["final_md_m"]) == 3150
        assert Decimal(by_path[st]["original_planned_new_m"]) == 0

        persisted = client.get(revisions, headers=headers).json()
        assert next(r for r in persisted if r["id"] == mh_signed["id"]) == mh_signed
        with SessionLocal() as db:
            baseline_ph = db.get(WellSectionInstance, ph_wb)
            assert baseline_ph.original_planned_from_m == 0 and baseline_ph.original_planned_to_m == 1000
            st_occurrence = db.get(WellSectionInstance, st_wb)
            assert st_occurrence.origin == "field_decision" and st_occurrence.original_planned_to_m is None
            assert db.scalar(select(WellSection.to_depth).where(WellSection.instance_id == mh_wb)) == 3000
            saved_mh = db.get(WellDrilledInterval, actual_mh["id"])
            assert saved_mh.section_instance_id == mh_wb and saved_mh.to_md_m == 2600
            assert db.get(WellDrilledInterval, correction["id"]).section_instance_id == st_wb

        # A successor adds another ST occurrence without replacing the first or
        # restoring the cancelled MH tail. Its before side is the signed grid.
        successor = _post(client, revisions, headers, {"reason": "Extend recovery", "sections": [
            *grid[:-1], {**grid[-1], "section_instance_id": st_wb},
            {**grid[-1], "from_depth": "3200", "to_depth": "3300"},
        ]})
        successor_mh = next(r for r in successor["sections_before"] if r["section_instance_id"] == mh_wb)
        assert Decimal(successor_mh["to_depth"]) == 2600
        successor_signed = _post(client, f"{decision}/{successor['id']}/approve", approver, {}, status=200)
        successor_ids = {r["section_instance_id"] for r in successor_signed["sections_after"]}
        assert prior_ids | {st_wb} < successor_ids and len(successor_ids) == 5
        extended = _meterage(client, headers, well)
        assert Decimal(extended["revised_planned_new_m"]) == 3700
        assert Decimal(next(p for p in extended["paths"] if p["path_id"] == st)["first_authorized_target_m"]) == 1000
        assert Decimal(_meterage(client, headers, well, as_of=signed["approved_at"])["revised_planned_new_m"]) == 3600


# --------------------------------------------------------------------------- #
# Well purge removes every path-register row (no RESTRICT leftovers)
# --------------------------------------------------------------------------- #


def test_well_purge_removes_paths_instances_and_intervals():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, config = _configured_ph_well(client, headers, master)
        tree = _paths(client, headers, well["id"])
        interval = _record_interval(client, headers, well["id"], {
            "path_id": tree["paths"][0]["id"], "from_md": "0", "to_md": "50",
            "work_kind": "new_hole", "evidence": "log",
        })
        _verify_interval(client, headers, well["id"], interval["id"])

        assert client.delete(f"/api/v1/rig-well/wells/{well['id']}", headers=headers).status_code == 200
        purged = client.delete(f"/api/v1/rig-well/wells/{well['id']}/permanent", headers=headers)
        assert purged.status_code in (200, 204), purged.text

        with SessionLocal() as db:
            from app.models.drilling_path import (
                WellDrilledInterval,
                WellDrillingPath,
                WellOccurrenceEvent,
                WellSectionInstance,
            )
            for model in (WellDrillingPath, WellSectionInstance, WellDrilledInterval, WellOccurrenceEvent):
                remaining = db.query(model).filter(model.well_id == well["id"]).count() if hasattr(model, "well_id") else 0
                if model is WellOccurrenceEvent:
                    remaining = db.query(model).filter(model.well_id == well["id"]).count()
                assert remaining == 0, f"{model.__name__} rows survived the purge"


# --------------------------------------------------------------------------- #
# Package F audit — closed drilling scopes freeze structural path writers
# --------------------------------------------------------------------------- #
def test_closed_drilling_scope_blocks_path_and_rig_writers():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, config = _configured_ph_well(client, headers, master, code="WELL-LOCK")
        path_id = config["sections"][0]["path_id"]

        # While Active, a rig assignment opens normally.
        created = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/rig-assignments", headers=headers, json={
                "scope": "drilling", "rig_id": master["rig"]["id"],
                "effective_from": "2024-01-01T00:00:00Z", "reason": "Initial assignment",
            })
        assert created.status_code == 201, created.text
        assignment_id = created.json()["id"]

        # Move the drilling scope under Final review directly: the transition
        # ladder itself is covered by test_well_lifecycle; here the writers
        # under audit only read the resulting state.
        from app.models import Well

        with SessionLocal() as db:
            row = db.get(Well, well["id"])
            row.status = "final_review"
            row.config_status = "completed"
            db.commit()

        # Path transitions are structural: frozen under Final review.
        denied = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths/{path_id}/transition",
            headers=headers, json={"status": "suspended", "reason": "Pause work"})
        assert denied.status_code == 409 and "closed" in denied.text

        # Rig assignment windows cannot move either.
        blocked = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/rig-assignments", headers=headers, json={
                "scope": "drilling", "rig_id": master["rig"]["id"],
                "effective_from": "2024-02-01T00:00:00Z", "reason": "Handover rig",
            })
        assert blocked.status_code == 409 and "closed" in blocked.text
        closed = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/rig-assignments/{assignment_id}/close",
            headers=headers, json={"effective_to": "2024-03-01T00:00:00Z", "reason": "Handover done"})
        assert closed.status_code == 409 and "closed" in closed.text


def test_mapping_apply_preserves_closed_scopes():
    from fastapi import HTTPException

    from app.models import Well
    from app.services.drilling_paths import ensure_default_paths

    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        _enable_enhanced(client, headers)
        well = _create_well(client, headers, master, "WELL-MAP")
        _configure(client, headers, well["id"], [_section(master, "hole_a", 0, 1000)])

        # Simulate the legacy shape the mapping exists for — sections with no
        # mapped occurrences — but on a scope that has since Completed.
        from app.services.drilling_paths import purge_well_path_data

        with SessionLocal() as db:
            row = db.get(Well, well["id"])
            purge_well_path_data(db, row.organization_id, well["id"])
            row.status = "completed"
            row.config_status = "completed"
            db.commit()
            with pytest.raises(HTTPException) as caught:
                ensure_default_paths(db, row.organization_id, row)
            assert caught.value.status_code == 409
            db.rollback()

        preview = client.get("/api/v1/rig-well/mapping/preview", headers=headers)
        assert preview.status_code == 200, preview.text
        proposals = [p for p in preview.json()["proposals"] if p["well_code"] == "WELL-MAP"]
        assert proposals and proposals[0]["confidence"] == "n/a"
        assert "closed" in proposals[0]["exception"]

        applied = client.post("/api/v1/rig-well/mapping/apply", headers=headers)
        assert applied.status_code == 200, applied.text
        assert _paths(client, headers, well["id"])["paths"] == []


def test_batch6_late_mh_preserves_signed_ph_days_and_dates():
    from app.models import Well
    from app.services import daily_cost, business_dashboard

    with TestClient(app) as client:
        headers = login(client)
        approver = login(client, email="approver@example.com")
        master = _master_data(client, headers)
        well, config = _configured_ph_well(client, headers, master)
        well_id = well["id"]
        route = f"/api/v1/rig-well/wells/{well_id}/plan-adjustments"
        decisions = "/api/v1/rig-well/plan-adjustments"
        pilot = []
        for i, (name, start, end) in enumerate([("hole_a", 0, 1000), ("hole_b", 1000, 3000)]):
            row = _section(master, name, start, end, days="4")
            row.update(pair_key=f"s{i}", path_id=config["sections"][i]["path_id"],
                       section_instance_id=config["sections"][i]["instance_id"])
            pilot.append(row)
        first = _post(client, route, headers, {"reason": "Reduce PH duration", "sections": pilot})
        signed = _post(client, f"{decisions}/{first['id']}/approve", approver, {}, status=200)
        assert Decimal(signed["planned_days_before"]) == 10
        assert Decimal(signed["planned_days_after"]) == 8

        addition = dict(_section(master, "hole_b", 1000, 3600, days="3"), work_kind="new_hole")
        draft = _post(client, route, headers, {
            "reason": "Add MH during PH", "base_plan_revision": 1,
            "adds_path_type": "MH", "sections": [addition],
        })
        assert Decimal(draft["planned_days_before"]) == 8
        assert Decimal(draft["planned_days_after"]) == 11
        assert Decimal(draft["delta_days"]) == 3
        url = f"{decisions}/{draft['id']}"
        edited = client.patch(url, headers=headers, json={"sections": [addition]})
        assert edited.status_code == 200, edited.text
        assert Decimal(edited.json()["planned_days_after"]) == 11
        approved = _post(client, url + "/approve", approver, {}, status=200)
        assert [Decimal(r["total_days"]) for r in approved["sections_after"]] == [4, 4, 3]
        assert [r["section_instance_id"] for r in approved["sections_after"][:2]] == [
            r["instance_id"] for r in config["sections"]]
        assert Decimal(_meterage(client, headers, well_id)["original_planned_new_m"]) == 3000
        _post(client, f"{decisions}/{first['id']}/void", approver, {"remarks": "Dependent plan"}, status=409)
        with SessionLocal() as db:
            stored = db.get(Well, well_id)
            org = stored.organization_id
            cache = {}
            earlier = date.today() - timedelta(days=2)
            assert daily_cost._progress_planned_days(db, org, stored, "drilling", cache) == 11
            assert daily_cost._progress_planned_days(db, org, stored, "drilling", cache, as_of=earlier) == 10
            for cutoff, expected, count in [(None, 11, 3), (datetime.combine(earlier, datetime.min.time(), timezone.utc), 10, 2)]:
                revisions = business_dashboard._plan_map(db, org, [well_id], cutoff=cutoff)
                grids = business_dashboard._report_grids(db, org, [well_id], revisions, cutoff)
                totals = business_dashboard._plan_for_well(stored, revisions, grids)
                assert totals["drilling_days"] == expected and totals["section_count"] == count
        for params, expected, depth in [({}, 11, 3600), ({"to": earlier.isoformat()}, 10, 3000)]:
            response = client.get(f"/api/v1/dashboard/business/wells/{well_id}", headers=headers, params=params)
            assert response.status_code == 200, response.text
            detail = response.json()
            assert Decimal(detail["well"]["planned_days"]) == expected
            assert Decimal(detail["well"]["planned_depth"]) == depth
            assert len(detail["sections"]) == 2  # MH repeats the second PH master section.
            assert sum(Decimal(s["planned_days"]) for s in detail["sections"]) == expected
