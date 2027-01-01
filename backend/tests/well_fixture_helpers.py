"""Opt-in API setup for synthetic wells. No DB writes or settings at import time."""
from datetime import datetime
from typing import Literal
from uuid import uuid4

from fastapi.testclient import TestClient

Scope = Literal["drilling", "completion"]


def create_scope_policy(client: TestClient, headers: dict[str, str], *, scope: Scope) -> dict:
    """Create a scoped Master Data policy in the authenticated test workspace."""
    title = {"drilling": "Drilling", "completion": "Completion"}[scope]
    response = client.post("/api/v1/master-data/casing-policies", headers=headers, json={
        "code": f"TEST-{uuid4().hex}", "name": f"Fixture {title} policy", "policy_scope": title,
    })
    assert response.status_code == 201, response.text
    policy = response.json()
    assert policy["policy_scope"] == title
    return policy


def assign_scope_policy(client: TestClient, headers: dict[str, str], well_id: str, *, scope: Scope) -> dict:
    """Set the well default via Edit Well, before activating that scope.

    Well defaults are not dated. Enhanced drilling paths can use a dated
    override via ``assign_effective_path_policy`` instead of assuming the
    current well default was in force on the date of historical evidence.
    """
    policy = create_scope_policy(client, headers, scope=scope)
    field = f"{scope}_casing_policy_id"
    response = client.patch(f"/api/v1/rig-well/wells/{well_id}", headers=headers, json={field: policy["id"]})
    assert response.status_code == 200, response.text
    assert response.json()[field] == policy["id"]
    return policy


def assign_effective_path_policy(
    client: TestClient, headers: dict[str, str], well_id: str, path_id: str, *,
    policy_id: str, effective_from: str,
) -> None:
    """Record a drilling-path policy and verify the effective boundary through the API."""
    path = f"/api/v1/rig-well/wells/{well_id}/paths/{path_id}"
    response = client.post(f"{path}/policy", headers=headers, json={
        "policy_id": policy_id, "effective_from": effective_from, "reason": "Fixture drilling policy",
    })
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["path_id"] == path_id and saved["policy_id"] == policy_id
    assert datetime.fromisoformat(saved["effective_from"]) == datetime.fromisoformat(effective_from)
    resolved = client.get(f"{path}/policy-at", headers=headers, params={"at": effective_from})
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["policy_id"] == policy_id
    assert resolved.json()["source"] == "path_override"


def set_wellbore_rollout(
    client: TestClient, owner_headers: dict[str, str], *, management: bool,
) -> None:
    """Opt into Reporting, with Management only for an enhanced write fixture."""
    route = "/api/v1/rig-well/rollout"
    current = client.get(route, headers=owner_headers)
    assert current.status_code == 200, current.text
    before = current.json()
    assert before["can_manage_rollout"] is True
    response = client.put(route, headers=owner_headers, json={
        "enhanced_reporting": True, "enhanced_writes": management,
        "expected_updated_at": before["updated_at"],
    })
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["organization_id"] == before["organization_id"]
    assert saved["enhanced_reporting"] is True
    assert saved["enhanced_writes"] is management


def start_scope(client: TestClient, headers: dict[str, str], well_id: str, *, scope: Scope) -> dict:
    """Start a configured scope through the same permission gate as the register."""
    response = client.post(f"/api/v1/rig-well/wells/{well_id}/transition", headers=headers, json={
        "scope": scope, "action": "start", "remarks": "Operations commenced",
    })
    assert response.status_code == 200, response.text
    well = response.json()
    prefix = "completion_" if scope == "completion" else ""
    assert well[f"{prefix}status"] == "active"
    assert well[f"{prefix}config_status"] == "configured"
    return well
