"""Functional regressions for populated rig history and dated casing policies."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import URL, create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db
from app.core.security import access_token
from app.main import app
from app.models import AuditLog, Organization, Permission, Role, User, WellRigAssignment
from app.services import drilling_paths

RIG_WELL = "/api/v1/rig-well"
MASTER = "/api/v1/master-data"
FIRST = "2025-12-30T12:00:00Z"
BEFORE = "2025-12-31T22:59:59.999999Z"
MIDNIGHT_WAT = "2026-01-01T00:00:00+01:00"
MIDNIGHT_UTC = "2025-12-31T23:00:00+00:00"


def request(client, method, url, status=200, **kwargs):
    response = client.request(method, url, **kwargs)
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def history(tmp_path, monkeypatch):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "history.sqlite3")))

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, autoflush=False, expire_on_commit=False)

    def isolated_db():
        with sessions() as db:
            yield db

    def account(db, organization, name, *, owner=False):
        role = Role(organization_id=organization.id, name=name, is_owner=owner)
        if not owner:
            role.permissions = [Permission(organization_id=organization.id, key="rig-well:read", description="Read wells")]
        user = User(organization_id=organization.id, email=f"{name}@example.test", full_name=name,
                    password_hash="not-used-in-this-test", roles=[role])
        db.add(user)
        db.flush()
        return {"Authorization": f"Bearer {access_token(user.id, organization.id, user.token_version)}"}

    monkeypatch.setitem(app.dependency_overrides, get_db, isolated_db)
    # Deliberately do not start the application lifespan or any background jobs.
    client = TestClient(app, raise_server_exceptions=False)
    try:
        with sessions.begin() as db:
            north = Organization(slug="north-history", name="North History")
            south = Organization(slug="south-history", name="South History")
            db.add_all([north, south])
            db.flush()
            owner = account(db, north, "north-owner", owner=True)
            reader = account(db, north, "north-reader")
            outsider = account(db, south, "south-owner", owner=True)

        def post(url, body, headers=owner):
            return request(client, "POST", url, 201, headers=headers, json=body)

        request(client, "PUT", f"{RIG_WELL}/rollout", headers=owner,
                json={"enhanced_reporting": True, "enhanced_writes": True})
        rigs = [post(f"{RIG_WELL}/rigs", {"rig_code": f"RIG-{n}", "rig_name": f"Field Rig {n}"}) for n in (1, 2)]
        foreign_rig = post(f"{RIG_WELL}/rigs", {"rig_code": "RIG-SOUTH", "rig_name": "Southern Rig"}, outsider)
        block = post(f"{RIG_WELL}/blocks", {"block_code": "TEST", "block_name": "Test Field"})
        well = post(f"{RIG_WELL}/wells", {"well_code": "TEST-01", "well_name": "Test Well",
                                         "well_location": "Test Field", "objective": "Appraisal",
                                         "rig_id": rigs[0]["id"], "block_id": block["id"]})
        well_url = f"{RIG_WELL}/wells/{well['id']}"
        policies = [post(f"{MASTER}/casing-policies", {"code": f"POL-{n}", "name": f"Drilling Policy {n}",
                                                      "policy_scope": "Drilling"}) for n in (1, 2)]
        hole = post(f"{MASTER}/hole-sections", {"code": "SURF", "name": "Surface"})
        phase = post(f"{MASTER}/phases", {"code": "DRL", "name": "Drilling"})
        request(client, "PATCH", well_url, headers=owner, json={"drilling_casing_policy_id": policies[0]["id"]})
        request(client, "PUT", f"{well_url}/configuration", headers=owner, json={
            "depth_unit": "m", "path_selection": "mh",
            "sections": [{"hole_section_id": hole["id"], "from_depth": "0", "to_depth": "100",
                          "phases": [{"phase_id": phase["id"], "days": "1"}]}],
        })
        path, = request(client, "GET", f"{well_url}/paths", headers=reader)["paths"]
        yield SimpleNamespace(client=client, sessions=sessions, owner=owner, reader=reader, outsider=outsider,
                              rigs=rigs, foreign_rig=foreign_rig, policies=policies, path=path["id"],
                              rigs_url=f"{well_url}/rig-assignments", policy_url=f"{well_url}/paths/{path['id']}/policy",
                              policies_url=f"{well_url}/policy-history")
    finally:
        client.close()
        engine.dispose()


def assign(rig, start=FIRST):
    return {"rig_id": rig["id"], "effective_from": start, "scope": "drilling", "reason": "Planned rig assignment"}


def policy(master, start=FIRST):
    return {"policy_id": master["id"], "effective_from": start, "reason": "Approved casing programme"}


def rig_history(case, **params):
    return request(case.client, "GET", case.rigs_url, headers=case.reader, params=params)["assignments"]


def policy_history(case, **params):
    return request(case.client, "GET", case.policies_url, headers=case.reader,
                   params={"path_id": case.path, **params})["policy_history"]


def audit_actions(case, entity_type):
    with case.sessions() as db:
        return sorted(db.scalars(select(AuditLog.action).where(AuditLog.entity_type == entity_type)))


def test_populated_rig_history_handover_and_close(history):
    case = history
    first = request(case.client, "POST", case.rigs_url, 201, headers=case.owner, json=assign(case.rigs[0]))
    assert rig_history(case) == [first]
    assert (first["rig_code"], first["rig_name"], first["revision"]) == ("RIG-1", "Field Rig 1", 1)
    handover = assign(case.rigs[1], MIDNIGHT_WAT)
    second = request(case.client, "POST", case.rigs_url, 201, headers=case.owner, json=handover)
    request(case.client, "POST", case.rigs_url, 409, headers=case.owner, json=handover)
    new, previous = rig_history(case)
    assert new == second and new["rig_code"] == "RIG-2" and new["rig_name"] == "Field Rig 2"
    assert previous == {**first, "effective_to": MIDNIGHT_UTC, "revision": 2}
    assert new["effective_from"] == MIDNIGHT_UTC
    assert rig_history(case, at=BEFORE) == [previous]
    assert rig_history(case, at=MIDNIGHT_WAT) == [second]
    close_url = f"{case.rigs_url}/{second['id']}/close"
    close = {"effective_to": "2026-01-02T00:00:00+01:00", "reason": "Rig released"}
    closed = request(case.client, "POST", close_url, headers=case.owner, json=close)
    assert closed == {**second, "effective_to": "2026-01-01T23:00:00+00:00", "reason": "Rig released", "revision": 2}
    assert rig_history(case) == [closed, previous]
    assert rig_history(case, at=close["effective_to"]) == []
    assert audit_actions(case, "well_rig_assignment") == ["create", "create", "update"]


def test_rig_history_preserves_permissions_and_scopes_labels(history):
    case = history
    payload = assign(case.rigs[0])
    request(case.client, "POST", case.rigs_url, 403, headers=case.reader, json=payload)
    request(case.client, "GET", case.rigs_url, 404, headers=case.outsider)
    request(case.client, "POST", case.rigs_url, 422, headers=case.owner, json=assign(case.foreign_rig))
    saved = request(case.client, "POST", case.rigs_url, 201, headers=case.owner, json=payload)
    # Defensive check: a legacy mismatched FK can exist even with FK enforcement.
    # Preserve the history row, but never resolve labels from another workspace.
    with case.sessions.begin() as db:
        db.get(WellRigAssignment, saved["id"]).rig_id = case.foreign_rig["id"]
    row, = rig_history(case)
    assert (row["id"], row["rig_code"], row["rig_name"]) == (saved["id"], "", "")


def test_dated_policy_replacement_at_wat_midnight(history):
    case = history
    original = request(case.client, "POST", case.policy_url, headers=case.owner, json=policy(case.policies[0]))
    replacement = {**policy(case.policies[1], MIDNIGHT_WAT), "expected_revision": original["revision"]}
    stale = {**replacement, "expected_revision": original["revision"] + 1}
    request(case.client, "POST", case.policy_url, 403, headers=case.reader, json=replacement)
    request(case.client, "POST", case.policy_url, 409, headers=case.owner, json=stale)
    new = request(case.client, "POST", case.policy_url, headers=case.owner, json=replacement)
    request(case.client, "POST", case.policy_url, 409, headers=case.owner, json=replacement)
    current, prior = policy_history(case)
    assert (prior["id"], prior["effective_to"], prior["revision"], prior["policy_code_snapshot"]) == (
        original["id"], MIDNIGHT_UTC, 2, "POL-1")
    assert (current["id"], current["effective_from"], current["effective_to"], current["policy_code_snapshot"]) == (
        new["id"], MIDNIGHT_UTC, None, "POL-2")
    for when, expected in ((BEFORE, prior), (MIDNIGHT_WAT, current),
                           (MIDNIGHT_UTC, current), ("2025-12-31T23:00:00", current)):
        assert policy_history(case, at=when) == [expected]
        resolved = request(case.client, "GET", f"{case.policy_url}-at", headers=case.reader, params={"at": when})
        assert (resolved["policy_id"], resolved["policy_code"], resolved["source"]) == (
            expected["policy_id"], expected["policy_code_snapshot"], "path_override")
    assert audit_actions(case, "well_path_policy_history") == ["create", "create"]


@pytest.mark.parametrize("operation", ["first assignment", "handover", "close", "policy replacement"])
def test_failed_response_encoding_leaves_history_and_audit_unchanged(history, monkeypatch, operation):
    case = history
    if operation == "policy replacement":
        request(case.client, "POST", case.policy_url, headers=case.owner, json=policy(case.policies[0]))
        serializer, read, entity = "policy_out", policy_history, "well_path_policy_history"
        url, payload, success = case.policy_url, policy(case.policies[1], MIDNIGHT_WAT), 200
    else:
        serializer, read, entity = "rig_assignment_out", rig_history, "well_rig_assignment"
        url, payload, success = case.rigs_url, assign(case.rigs[0]), 201
        if operation != "first assignment":
            row = request(case.client, "POST", url, 201, headers=case.owner, json=payload)
            if operation == "handover":
                payload = assign(case.rigs[1], MIDNIGHT_WAT)
            else:
                url, success = f"{url}/{row['id']}/close", 200
                payload = {"effective_to": MIDNIGHT_WAT, "reason": "Rig released"}
    before = read(case)
    audit = audit_actions(case, entity)
    with monkeypatch.context() as patch:
        patch.setattr(drilling_paths, serializer, lambda *_: {"unencodable": object()})
        request(case.client, "POST", url, 500, headers=case.owner, json=payload)
    assert read(case) == before
    assert audit_actions(case, entity) == audit
    request(case.client, "POST", url, success, headers=case.owner, json=payload)
    assert len(audit_actions(case, entity)) == len(audit) + 1
