"""Revision 3.1 remediation regressions (F01–F13, A27–A32).

Each test names the defect it pins down. These are deliberately written at the
API boundary (the same routes the screens call) so a fix cannot pass by only
holding inside a helper: the defect, the corrected behaviour and the preserved
contract are all asserted on the stored result.
"""

from __future__ import annotations

import os
import tempfile
from datetime import datetime, timedelta, timezone
from decimal import Decimal

_db_path = tempfile.mktemp(suffix=".sqlite3")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_db_path}"
os.environ["SECRET_KEY"] = "test-only-secret-do-not-deploy-12345"

import pytest
from fastapi.testclient import TestClient

from app.core.database import Base, engine
from app.core.security import hash_password
from app.main import app
from app.models import Organization, Permission, Role, User
from app.services.drilling_meterage import (
    outside_ranges,
    subtract_ranges,
    union_length,
)

PERMISSIONS = [
    *(f"rig-well:{action}" for action in (
        "read", "create", "update", "delete", "restore", "permanent-delete",
        "import", "export", "rollback", "paths", "verify", "plan-adjust",
        "plan-approve",
    )),
    *(f"master-data:{action}" for action in (
        "read", "create", "update", "delete", "restore", "permanent-delete", "import", "export",
    )),
    "audit:read",
    "afe:read", "afe:create", "afe:update",
]


def _reset_schema() -> None:
    """Rebuild the schema, ignoring the metadata's deliberate FK cycle."""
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
    _reset_schema()
    from app.core.database import SessionLocal

    with SessionLocal() as db:
        for slug in ("north", "south"):
            organization = Organization(slug=slug, name=f"{slug.title()} Energy")
            db.add(organization)
            db.flush()
            permissions = [
                Permission(organization_id=organization.id, key=key, description=key)
                for key in PERMISSIONS
            ]
            owner_role = Role(
                organization_id=organization.id, name="Owner", is_owner=True, permissions=permissions
            )
            approver_role = Role(
                organization_id=organization.id,
                name="Approver",
                is_owner=True,
                permissions=list(permissions),
            )
            db.add(User(
                organization_id=organization.id,
                email="owner@example.com",
                full_name="Test Owner",
                password_hash=hash_password("correct-password-123"),
                roles=[owner_role],
            ))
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


def _master_data(client, headers):
    return {
        "hole_a": _post(client, "/api/v1/master-data/hole-sections", headers, {"code": "17-1/2", "name": "Surface"}),
        "hole_b": _post(client, "/api/v1/master-data/hole-sections", headers, {"code": "12-1/4", "name": "Intermediate"}),
        "phase": _post(client, "/api/v1/master-data/phases", headers, {"code": "DRL", "name": "Drilling"}),
        "rig": _post(client, "/api/v1/rig-well/rigs", headers, {"rig_code": "RIG-1", "rig_name": "Rig One", "remarks": ""}),
        "block": _post(client, "/api/v1/rig-well/blocks", headers, {"block_code": "B1", "block_name": "Block 1", "description": ""}),
    }


def _well(client, headers, master, code="WELL-1"):
    return _post(client, "/api/v1/rig-well/wells", headers, {
        "rig_id": master["rig"]["id"], "block_id": master["block"]["id"],
        "well_code": code, "well_name": f"Well {code}", "well_location": "Field A",
        "objective": "Appraisal", "remarks": "",
    })


def _enable_enhanced(client, headers):
    response = client.put("/api/v1/rig-well/rollout", headers=headers, json={"enhanced_writes": True, "enhanced_reporting": True})
    assert response.status_code == 200, response.text


def _section(master, hole_key, from_depth, to_depth, *, instance_id=None, path_id=None,
             path_role=None, drilling_kind=None, days="5"):
    row = {
        "hole_section_id": master[hole_key]["id"],
        "from_depth": str(from_depth), "to_depth": str(to_depth), "remarks": "",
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


def _configure(client, headers, well_id, rows, *, path_selection=None, depth_unit="m", expect=200):
    payload = {"depth_unit": depth_unit, "sections": rows}
    if path_selection is not None:
        payload["path_selection"] = path_selection
    response = client.put(f"/api/v1/rig-well/wells/{well_id}/configuration", headers=headers, json=payload)
    if expect == 200 and response.status_code == 409 and "Reopen it as Draft" in response.text:
        client.post(f"/api/v1/rig-well/wells/{well_id}/transition", headers=headers,
                    json={"action": "draft", "remarks": "reopen"})
        response = client.put(f"/api/v1/rig-well/wells/{well_id}/configuration", headers=headers, json=payload)
    if expect != 200:
        assert response.status_code == expect, response.text
        return response
    assert response.status_code == 200, response.text
    return response.json()


def _paths(client, headers, well_id):
    response = client.get(f"/api/v1/rig-well/wells/{well_id}/paths", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _meterage(client, headers, well_id, **params):
    response = client.get(f"/api/v1/rig-well/wells/{well_id}/meterage", headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _interval(client, headers, well_id, payload, status=201):
    response = client.post(f"/api/v1/rig-well/wells/{well_id}/intervals", headers=headers, json=payload)
    assert response.status_code == status, response.text
    return response.json()


def _verify(client, headers, well_id, interval_id, state="verified", reason="Driller log signed"):
    response = client.post(
        f"/api/v1/rig-well/wells/{well_id}/intervals/{interval_id}/verify",
        headers=headers, json={"state": state, "reason": reason},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _ph_well(client, headers, master, code="WELL-PH"):
    _enable_enhanced(client, headers)
    well = _well(client, headers, master, code)
    config = _configure(client, headers, well["id"], [
        _section(master, "hole_a", 0, 1000),
        _section(master, "hole_b", 1000, 3000),
    ], path_selection="ph")
    _start_ph(client, headers, well["id"], config["sections"][0]["path_id"])
    tree = _paths(client, headers, well["id"])
    return well, config, tree["paths"][0]


def _start_ph(client, headers, well_id, path_id):
    _post(client, f"/api/v1/rig-well/wells/{well_id}/transition", headers,
          {"action": "configure", "remarks": "checked"}, status=200)
    _post(client, f"/api/v1/rig-well/wells/{well_id}/paths/{path_id}/transition", headers,
          {"status": "active"}, status=200)


# --------------------------------------------------------------------------- #
# F08 — empty, degenerate, duplicate and nested ranges
# --------------------------------------------------------------------------- #


def test_f08_range_maths_survives_empty_trips_and_nesting():
    # A trip, a repeated station and an all-empty day must never raise.
    assert union_length([]) == Decimal("0")
    assert union_length([(Decimal("120"), Decimal("120"))]) == Decimal("0")
    assert union_length([
        (Decimal("120"), Decimal("120")),
        (Decimal("120"), Decimal("120")),
    ]) == Decimal("0")
    # Overlap counts once, adjoining ranges merge, nesting is absorbed.
    assert union_length([
        (Decimal("0"), Decimal("100")),
        (Decimal("90"), Decimal("150")),
        (Decimal("90"), Decimal("150")),
    ]) == Decimal("150")
    assert union_length([
        (Decimal("0"), Decimal("100")),
        (Decimal("100"), Decimal("150")),
    ]) == Decimal("150")
    assert union_length([
        (Decimal("0"), Decimal("300")),
        (Decimal("50"), Decimal("60")),
        (Decimal("290"), Decimal("310")),
    ]) == Decimal("310")
    # Remaining and outside-plan stay signed and never net each other out.
    assert subtract_ranges([(Decimal("0"), Decimal("100"))], [(Decimal("0"), Decimal("100"))]) == []
    assert outside_ranges([(Decimal("0"), Decimal("120"))], [(Decimal("0"), Decimal("100"))]) == [
        (Decimal("100"), Decimal("120"))
    ]
    # Randomized union invariants: the union is never shorter than the widest
    # single range and never longer than the sum of lengths.
    import random

    random.seed(20261219)
    for _ in range(50):
        ranges = []
        for _ in range(random.randint(0, 6)):
            start = Decimal(random.randint(0, 200))
            ranges.append((start, start + Decimal(random.randint(0, 80))))
        union = union_length(ranges)
        widest = max((b - a for a, b in ranges if b > a), default=Decimal("0"))
        total = sum((b - a for a, b in ranges if b > a), Decimal("0"))
        assert widest <= union <= total


def test_f08_zero_length_trip_does_not_crash_the_rollup():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, _config, ph = _ph_well(client, headers, master)
        advance = _interval(client, headers, well["id"], {
            "path_id": ph["id"], "from_md": "0", "to_md": "100", "work_kind": "new_hole",
            "evidence": "log",
        })
        _verify(client, headers, well["id"], advance["id"])
        trip = _interval(client, headers, well["id"], {
            "path_id": ph["id"], "from_md": "120", "to_md": "120", "work_kind": "trip",
            "evidence": "bit trip",
        })
        _verify(client, headers, well["id"], trip["id"])
        rollup = _meterage(client, headers, well["id"])
        assert Decimal(rollup["actual_new_m"]) == Decimal("100.000")
        # A day of nothing but trips and repeats still resolves to zero.
        repeat = _interval(client, headers, well["id"], {
            "path_id": ph["id"], "from_md": "50", "to_md": "50", "work_kind": "repeat_pass",
            "evidence": "station repeat",
        })
        _verify(client, headers, well["id"], repeat["id"])
        assert Decimal(_meterage(client, headers, well["id"])["actual_new_m"]) == Decimal("100.000")


# --------------------------------------------------------------------------- #
# F06 — one conversion, including a partial correction of one bound
# --------------------------------------------------------------------------- #


def test_f06_partial_correction_converts_once_and_keeps_raw_input():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, _config, ph = _ph_well(client, headers, master)

        original = _interval(client, headers, well["id"], {
            "path_id": ph["id"], "from_md": "100", "to_md": "1000", "input_unit": "ft",
            "work_kind": "new_hole", "evidence": "100–1,000 ft log",
        })
        _verify(client, headers, well["id"], original["id"])
        rollup = _meterage(client, headers, well["id"])
        assert Decimal(rollup["actual_new_m"]) == Decimal("274.320")  # 900 ft × 0.3048

        # Raw input and its own unit are preserved, unconverted.
        rows = client.get(f"/api/v1/rig-well/wells/{well['id']}/intervals", headers=headers).json()
        stored = next(row for row in rows if row["id"] == original["id"])
        assert Decimal(stored["from_md_input"]) == Decimal("100")
        assert Decimal(stored["to_md_input"]) == Decimal("1000")
        assert stored["from_input_unit"] == "ft"
        assert stored["to_input_unit"] == "ft"
        assert Decimal(stored["from_md_m"]) == Decimal("30.48000000")

        # Correct only the end bound. The untouched start keeps its raw feet
        # value: the defect produced 325.989696 m here (a second conversion).
        proposal = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/intervals/{original['id']}/correct",
            headers=headers,
            json={"to_md": "1100", "input_unit": "ft", "reason": "Survey tie-in", "evidence": "S-9"},
        )
        assert proposal.status_code == 200, proposal.text
        replacement = proposal.json()
        rows = client.get(f"/api/v1/rig-well/wells/{well['id']}/intervals", headers=headers).json()
        corrected = next(row for row in rows if row["id"] == replacement["id"])
        assert Decimal(corrected["from_md_m"]) == Decimal("30.48000000")
        assert Decimal(corrected["to_md_m"]) == Decimal("335.28000000")
        _verify(client, headers, well["id"], replacement["id"])
        assert Decimal(_meterage(client, headers, well["id"])["actual_new_m"]) == Decimal("304.800")

        # Mixed units on one interval: 1,000 ft to 500 m is 195.200 m.
        _enable_enhanced(client, headers)
        well_b = _well(client, headers, master, "WELL-MIX")
        config_b = _configure(client, headers, well_b["id"], [_section(master, "hole_a", 0, 500)],
                              path_selection="ph", depth_unit="m")
        _start_ph(client, headers, well_b["id"], config_b["sections"][0]["path_id"])
        tree_b = _paths(client, headers, well_b["id"])
        mixed = _interval(client, headers, well_b["id"], {
            "path_id": tree_b["paths"][0]["id"], "from_md": "1000", "from_unit": "ft",
            "to_md": "500", "to_unit": "m", "input_unit": "m",
            "work_kind": "new_hole", "evidence": "mixed header",
        })
        _verify(client, headers, well_b["id"], mixed["id"])
        assert Decimal(_meterage(client, headers, well_b["id"])["actual_new_m"]) == Decimal("195.200")


# --------------------------------------------------------------------------- #
# F07 — approved evidence stays effective until an approved replacement
# --------------------------------------------------------------------------- #


def test_f07_pending_rejected_and_withdrawn_proposals_preserve_approved_metres():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, _config, ph = _ph_well(client, headers, master)

        original = _interval(client, headers, well["id"], {
            "path_id": ph["id"], "from_md": "100", "to_md": "1000", "input_unit": "ft",
            "work_kind": "new_hole", "evidence": "log",
        })
        _verify(client, headers, well["id"], original["id"])
        assert Decimal(_meterage(client, headers, well["id"])["actual_new_m"]) == Decimal("274.320")

        def propose():
            response = client.post(
                f"/api/v1/rig-well/wells/{well['id']}/intervals/{original['id']}/correct",
                headers=headers,
                json={"to_md": "1100", "input_unit": "ft", "reason": "Survey tie-in"},
            )
            assert response.status_code == 200, response.text
            return response.json()

        # 1. Pending — the approved 274.320 m is unchanged.
        pending = propose()
        assert Decimal(_meterage(client, headers, well["id"])["actual_new_m"]) == Decimal("274.320")
        # 2. Rejected — only the proposal closes.
        _verify(client, headers, well["id"], pending["id"], state="rejected", reason="Survey withdrawn")
        assert Decimal(_meterage(client, headers, well["id"])["actual_new_m"]) == Decimal("274.320")
        # 3. Withdrawn — again only the proposal closes.
        withdrawn = propose()
        response = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/intervals/{withdrawn['id']}/withdraw",
            headers=headers, json={"reason": "Wrong survey sheet attached"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["verification_state"] == "withdrawn"
        assert Decimal(_meterage(client, headers, well["id"])["actual_new_m"]) == Decimal("274.320")
        # 4. Approved replacement — switches once to 304.800 m.
        approved = propose()
        _verify(client, headers, well["id"], approved["id"])
        assert Decimal(_meterage(client, headers, well["id"])["actual_new_m"]) == Decimal("304.800")
        # 5. Competing approval of the same proposal is refused, and the total
        #    does not move twice.
        second = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/intervals/{approved['id']}/verify",
            headers=headers, json={"state": "verified", "reason": "duplicate retry"},
        )
        assert second.status_code == 409
        assert Decimal(_meterage(client, headers, well["id"])["actual_new_m"]) == Decimal("304.800")
        # 6. A correction now targets the current effective version only.
        stale = client.post(
            f"/api/v1/rig-well/wells/{well['id']}/intervals/{original['id']}/correct",
            headers=headers,
            json={"to_md": "1150", "input_unit": "ft", "reason": "targets the wrong version"},
        )
        assert stale.status_code == 409
        assert "current effective" in stale.json()["detail"]


# --------------------------------------------------------------------------- #
# F03 — permanent wellbore identity
# --------------------------------------------------------------------------- #


def test_f03_identity_is_never_duplicated_borrowed_or_moved():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        _enable_enhanced(client, headers)
        well = _well(client, headers, master, "WELL-ID")
        first = _configure(client, headers, well["id"], [
            _section(master, "hole_a", 0, 1000, path_role="PH"),
            _section(master, "hole_a", 0, 1000, path_role="MH", drilling_kind="enlargement"),
        ], path_selection="ph_mh")
        tree = _paths(client, headers, well["id"])
        ph = next(p for p in tree["paths"] if p["path_type"] == "PH")
        mh = next(p for p in tree["paths"] if p["path_type"] == "MH")
        ph_row = next(r for r in first["sections"] if r["path_id"] == ph["id"])
        mh_row = next(r for r in first["sections"] if r["path_id"] == mh["id"])

        # The same occurrence supplied twice in one save fails atomically. The
        # grid check may catch the duplicate range first; either way the save is
        # refused with a row error and nothing is written.
        duplicated = _configure(client, headers, well["id"], [
            _section(master, "hole_a", 0, 500, instance_id=ph_row["instance_id"], path_id=ph["id"]),
            _section(master, "hole_a", 500, 1000, instance_id=ph_row["instance_id"], path_id=ph["id"]),
        ], expect=422)
        assert "more than one row" in duplicated.json()["detail"]
        same_range = _configure(client, headers, well["id"], [
            _section(master, "hole_a", 0, 1000, instance_id=ph_row["instance_id"], path_id=ph["id"]),
            _section(master, "hole_a", 0, 1000, instance_id=ph_row["instance_id"], path_id=ph["id"]),
        ], expect=422)
        assert "already occupies" in same_range.json()["detail"]

        # An unknown identity is an error, not a silent mint.
        foreign = _configure(client, headers, well["id"], [
            _section(master, "hole_a", 0, 1000, instance_id="not-a-real-instance", path_id=ph["id"]),
        ], expect=422)
        assert "unknown section identity" in foreign.json()["detail"]

        # An occurrence cannot be moved to another path by an ordinary save.
        moved = _configure(client, headers, well["id"], [
            _section(master, "hole_a", 0, 1000, instance_id=ph_row["instance_id"], path_id=mh["id"]),
            _section(master, "hole_a", 0, 1000, instance_id=mh_row["instance_id"], path_id=ph["id"]),
        ], expect=422)
        assert "cannot change path" in moved.json()["detail"]

        # The failed saves changed nothing.
        after = _paths(client, headers, well["id"])
        assert {r["id"]: r["path_id"] for r in after["sections"]} == {
            ph_row["instance_id"]: ph["id"],
            mh_row["instance_id"]: mh["id"],
        }
        assert [s["wb_code"] for s in after["sections"]] == [ph_row["wb_code"], mh_row["wb_code"]]

        # Reordering the same occurrences keeps identity, WB code and path.
        reordered = _configure(client, headers, well["id"], [
            _section(master, "hole_a", 0, 1000, instance_id=mh_row["instance_id"], path_id=mh["id"]),
            _section(master, "hole_a", 0, 1000, instance_id=ph_row["instance_id"], path_id=ph["id"]),
        ])
        identities = {row["instance_id"]: (row["path_id"], row["wb_code"]) for row in reordered["sections"]}
        assert identities[ph_row["instance_id"]] == (ph["id"], ph_row["wb_code"])
        assert identities[mh_row["instance_id"]] == (mh["id"], mh_row["wb_code"])


# --------------------------------------------------------------------------- #
# F09 — real engineering authority for a late Main Hole
# --------------------------------------------------------------------------- #


def _adjustment(client, headers, well_id, master, *, adds_path_type="MH", ranges=None):
    plan = ranges or [("hole_a", 0, 1000)]
    return _post(client, f"/api/v1/rig-well/wells/{well_id}/plan-adjustments", headers, {
        "configuration_scope": "drilling",
        "reason": "Main hole added after pilot results",
        "sow_summary": "",
        "adds_path_type": adds_path_type,
        "sections": [
            {
                "hole_section_id": master[hole_key]["id"],
                "from_depth": str(from_depth), "to_depth": str(to_depth), "remarks": "",
                "work_kind": "new_hole",
                "phases": [{"phase_id": master["phase"]["id"], "days": "5", "remarks": ""}],
            }
            for hole_key, from_depth, to_depth in plan
        ],
    })


def test_f09_late_mh_requires_a_real_approved_revision():
    with TestClient(app) as client:
        headers = login(client)
        approver = login(client, email="approver@example.com")
        master = _master_data(client, headers)
        well, config, _ph = _ph_well(client, headers, master)

        def attempt(reference):
            return client.post(
                f"/api/v1/rig-well/wells/{well['id']}/paths",
                headers=headers,
                json={"path_type": "MH", "origin": "added_by_revision", "plan_adjustment_id": reference},
            )

        # Missing, blank and unknown references.
        assert attempt(None).status_code == 422
        assert attempt("").status_code == 422
        assert "does not exist" in attempt("no-approved-plan").json()["detail"]

        # A pending revision is not authority.
        pending = _adjustment(client, headers, well["id"], master)
        pending_attempt = attempt(pending["id"])
        assert pending_attempt.status_code == 409
        assert "not approved" in pending_attempt.json()["detail"]

        # A voided revision is not authority.
        client.post(f"/api/v1/rig-well/plan-adjustments/{pending['id']}/void",
                    headers=approver, json={"remarks": "superseded by field decision"})
        assert attempt(pending["id"]).status_code == 409

        # An approved revision that does not add an MH is not authority.
        # A duration-only revision must retain both live PH occurrences.
        # Dropping one or omitting its identity would invalidate the later MH baseline.
        pilot = []
        for index, (key, start, end) in enumerate([("hole_a", 0, 1000), ("hole_b", 1000, 3000)]):
            original = config["sections"][index]
            section = _section(master, key, start, end, path_id=original["path_id"], days="4")
            section["section_instance_id"] = original["instance_id"]
            pilot.append(section)
        unrelated = _post(client, f"/api/v1/rig-well/wells/{well['id']}/plan-adjustments", headers, {
            "configuration_scope": "drilling", "reason": "Reduce pilot duration", "sections": pilot,
        })
        signed = _post(client, f"/api/v1/rig-well/plan-adjustments/{unrelated['id']}/approve",
                       approver, {"remarks": "approved"}, status=200)
        assert Decimal(signed["planned_days_after"]) == 8
        unrelated_attempt = attempt(unrelated["id"])
        assert unrelated_attempt.status_code == 422
        assert "does not add a Main Hole" in unrelated_attempt.json()["detail"]

        # The matching approved revision activates the MH exactly once.
        revision = _adjustment(client, headers, well["id"], master)
        approved = _post(client, f"/api/v1/rig-well/plan-adjustments/{revision['id']}/approve",
                         approver, {"remarks": "approved"}, status=200)
        assert Decimal(approved["planned_days_before"]) == 8
        assert Decimal(approved["planned_days_after"]) == 13
        added = attempt(revision["id"])
        replay = attempt(revision["id"])
        assert added.status_code == replay.status_code == 201
        assert added.json()["id"] == replay.json()["id"]
        assert attempt(unrelated["id"]).status_code == 409

        tree = _paths(client, headers, well["id"])
        assert sorted(p["path_code"] for p in tree["paths"]) == ["MH-01", "PH-01"]
        # No financial authority is created by an engineering approval.
        afes = client.get("/api/v1/afe/afes", headers=headers)
        assert afes.status_code == 200
        assert afes.json() == []


# --------------------------------------------------------------------------- #
# F13 — a pending proposal never replaces the approved plan
# --------------------------------------------------------------------------- #


def test_f13_pending_proposal_is_reported_as_a_separate_delta():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        well, _config, ph = _ph_well(client, headers, master)
        original = Decimal(_meterage(client, headers, well["id"])["revised_planned_new_m"])
        assert original == Decimal("3000.000")

        proposal = _adjustment(client, headers, well["id"], master, ranges=[("hole_a", 0, 1000)])
        rollup = _meterage(client, headers, well["id"])
        # The approved plan is untouched; the proposal is a separate signed delta.
        assert Decimal(rollup["revised_planned_new_m"]) == Decimal("3000.000")
        # The late MH adds 1,000 m without proposing removal of the PH.
        assert Decimal(rollup["pending_planned_new_m"]) == Decimal("4000.000")
        assert Decimal(rollup["pending_delta_m"]) == Decimal("1000.000")
        assert rollup["pending_proposal_count"] == 1

        # Voiding the proposal clears the pending figure and leaves the plan.
        approver = login(client, email="approver@example.com")
        client.post(f"/api/v1/rig-well/plan-adjustments/{proposal['id']}/void",
                    headers=approver, json={"remarks": "not proceeding"})
        rollup = _meterage(client, headers, well["id"])
        assert Decimal(rollup["pending_planned_new_m"]) == Decimal("0.000")
        assert Decimal(rollup["revised_planned_new_m"]) == Decimal("3000.000")


# --------------------------------------------------------------------------- #
# F14 — revision grid validation is per path, not global
# --------------------------------------------------------------------------- #


def test_f14_plan_revision_validates_each_path_independently():
    with TestClient(app) as client:
        headers = login(client)
        master = _master_data(client, headers)
        _enable_enhanced(client, headers)
        well = _well(client, headers, master, "WELL-GRID")
        _configure(client, headers, well["id"], [
            _section(master, "hole_a", 0, 1000, path_role="PH"),
            _section(master, "hole_b", 0, 3000, path_role="MH"),
        ], path_selection="ph_mh")
        client.post(f"/api/v1/rig-well/wells/{well['id']}/transition", headers=headers,
                    json={"action": "configure", "remarks": "checked"})
        tree = _paths(client, headers, well["id"])
        ph = next(p for p in tree["paths"] if p["path_type"] == "PH")
        mh = next(p for p in tree["paths"] if p["path_type"] == "MH")

        # A PH row ending at 1,000 m and an MH row beginning at 0 m validate:
        # the old global previous-depth check rejected this legal plan.
        payload = {
            "configuration_scope": "drilling",
            "reason": "Field revision",
            "sow_summary": "",
            "sections": [
                {
                    "path_id": ph["id"], "hole_section_id": master["hole_a"]["id"],
                    "from_depth": "0", "to_depth": "1000", "remarks": "",
                    "phases": [{"phase_id": master["phase"]["id"], "days": "5", "remarks": ""}],
                },
                {
                    "path_id": mh["id"], "hole_section_id": master["hole_b"]["id"],
                    "from_depth": "0", "to_depth": "3000", "remarks": "",
                    "phases": [{"phase_id": master["phase"]["id"], "days": "7", "remarks": ""}],
                },
            ],
        }
        created = client.post(f"/api/v1/rig-well/wells/{well['id']}/plan-adjustments",
                              headers=headers, json=payload)
        assert created.status_code == 201, created.text
        out = created.json()
        paths = {row["path_id"] for row in out["sections_after"] if row.get("path_id")}
        assert paths == {ph["id"], mh["id"]}

        # Out-of-order rows on the SAME path are still refused.
        payload["sections"] = [
            {
                "path_id": ph["id"], "hole_section_id": master["hole_a"]["id"],
                "from_depth": "0", "to_depth": "2000", "remarks": "",
                "phases": [{"phase_id": master["phase"]["id"], "days": "5", "remarks": ""}],
            },
            {
                "path_id": ph["id"], "hole_section_id": master["hole_b"]["id"],
                "from_depth": "1500", "to_depth": "3000", "remarks": "",
                "phases": [{"phase_id": master["phase"]["id"], "days": "5", "remarks": ""}],
            },
        ]
        overlapping = client.patch(
            f"/api/v1/rig-well/plan-adjustments/{out['id']}",
            headers=headers,
            json={"sections": payload["sections"], "reason": "revise the grid"},
        )
        assert overlapping.status_code == 422
        assert "on this path" in overlapping.json()["detail"]
