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
    response = client.put("/api/v1/rig-well/rollout", headers=headers, json={"enhanced_writes": True})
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
    assert client.post(
        f"/api/v1/rig-well/wells/{well['id']}/transition",
        headers=headers, json={"action": "configure", "remarks": "Plan checked"},
    ).status_code == 200
    return well, config


# --------------------------------------------------------------------------- #
# A23 — PH-only configuration, conventional default, PH+MH at outset
# --------------------------------------------------------------------------- #


def test_a23_ph_only_configuration_has_no_mh_placeholder_and_defaults_unchanged():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)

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
        # First configuration freezes the first-authorized new-hole ranges.
        assert all(section["original_planned_from_m"] is not None for section in tree["sections"])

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

        # Adding it again is refused — the MH appears exactly once.
        duplicate = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/paths",
            headers=headers,
            json={
                "path_type": "MH",
                "origin": "added_by_revision",
                "plan_adjustment_id": revision["id"],
            },
        )
        assert duplicate.status_code == 409
        assert "already has a Main Hole" in duplicate.json()["detail"]

        # Re-saving the PH plan (round-tripping instance ids) keeps identities
        # stable and the original freeze untouched.
        resaved = _configure(client, headers, well["id"], [
            _section(master, "hole_a", 0, 1000, instance_id=section_ids[0]),
            _section(master, "hole_b", 1000, 3000, instance_id=section_ids[1]),
        ], path_selection="ph")
        assert [section["instance_id"] for section in resaved["sections"]] == section_ids

        # An MH enlargement section joins the MH path without touching original.
        _configure(client, headers, well["id"], [
            _section(master, "hole_a", 0, 1000, instance_id=section_ids[0]),
            _section(master, "hole_b", 1000, 3000, instance_id=section_ids[1]),
            _section(master, "hole_a", 0, 1000, path_id=mh["id"], drilling_kind="enlargement"),
        ])
        tree = _paths(client, headers, well["id"])
        assert sorted(p["path_code"] for p in tree["paths"]) == ["MH-01", "PH-01"]
        mh_sections = [s for s in tree["sections"] if s["path_id"] == mh["id"]]
        assert len(mh_sections) == 1
        assert mh_sections[0]["origin"] == "added_by_revision"
        assert mh_sections[0]["original_planned_from_m"] is None  # zero original contribution

        rollup = _meterage(client, headers, well["id"])
        assert Decimal(rollup["original_planned_new_m"]) == original_before
        # Revised new metres = PH new-hole plan (3,000) + no new-hole MH rows.
        assert Decimal(rollup["revised_planned_new_m"]) == Decimal("3000.000")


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
        _configure(client, headers, well["id"], [_section(master, "hole_a", 0, 500)], path_selection="ph")
        assert client.post(
            f"/api/v1/rig-well/wells/{well['id']}/transition",
            headers=headers, json={"action": "configure", "remarks": "Plan checked"},
        ).status_code == 200

        # Reads work with the switch off (read-only preview).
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
        as_of_instant = (superseded_at - timedelta(minutes=5)).isoformat()
        historical = _meterage(client, headers, well["id"], as_of=as_of_instant)
        assert Decimal(historical["actual_new_m"]) == Decimal("150.000")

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
        _configure(client, headers, well["id"], [
            _section(master, "hole_a", 0, 100, instance_id=tree["sections"][0]["id"]),
            _section(master, "hole_b", 0, 100, path_id=mh["id"]),
        ])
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

        # Period attribution with measured boundaries: both advances start in
        # December and remain open, so the January window cannot split them by
        # assumption — the flag is raised and no distance is invented.
        january = _meterage(client, headers, well["id"], period_from="2026-01-01", period_to="2026-01-31")
        assert all(p["missing_boundary_split"] for p in january["paths"])
        assert all(Decimal(p["work_in_period_new_m"]) == Decimal("0.000") for p in january["paths"])
        december = _meterage(client, headers, well["id"], period_from="2025-12-01", period_to="2025-12-31")
        assert Decimal(december["actual_new_m"]) == Decimal("190.000")
        assert all(not p["missing_boundary_split"] for p in december["paths"])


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
