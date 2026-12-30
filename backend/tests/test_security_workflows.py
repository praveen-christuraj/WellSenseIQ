import os
import tempfile

_db_path = tempfile.mktemp(suffix=".sqlite3")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_db_path}"
os.environ["SECRET_KEY"] = "test-only-secret-do-not-deploy-12345"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.main import app
from app.models import Organization, PasswordResetRequest, Permission, Role, User, UserNotification, WorkflowTask


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        for slug in ("north", "south"):
            org = Organization(slug=slug, name=f"{slug.title()} Energy")
            db.add(org)
            db.flush()
            keys = ["security:read", "security:password-reset", "security:unlock", "notifications:manage", "tasks:read", "tasks:create", "tasks:manage"]
            permissions = [Permission(organization_id=org.id, key=key, description=key) for key in keys]
            owner = Role(organization_id=org.id, name="Owner", is_owner=True, permissions=permissions)
            db.add(User(organization_id=org.id, email="owner@example.com", full_name="Test Owner", password_hash=hash_password("correct-password-123"), roles=[owner]))
        db.commit()
    yield


def login(client: TestClient, org: str = "north", password: str = "correct-password-123") -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"organization": org, "email": "owner@example.com", "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_admin_approved_password_recovery_is_one_time_and_revokes_sessions():
    with TestClient(app) as client:
        headers = login(client)
        known = client.post("/api/v1/auth/forgot-password", json={"organization": "north", "email": "owner@example.com", "reason": "Lost password manager"})
        unknown = client.post("/api/v1/auth/forgot-password", json={"organization": "north", "email": "missing@example.com", "reason": "Unknown"})
        assert known.status_code == unknown.status_code == 202
        assert known.json() == unknown.json()

        requests = client.get("/api/v1/security/password-reset-requests", headers=headers).json()
        assert len(requests) == 1
        assert requests[0]["status"] == "pending"
        tasks = client.get("/api/v1/tasks?page_size=20", headers=headers).json()["items"]
        assert tasks[0]["task_type"] == "password_reset"

        approved = client.post(f"/api/v1/security/password-reset-requests/{requests[0]['id']}/approve", headers=headers, json={"notes": "Identity verified by supervisor"})
        assert approved.status_code == 200, approved.text
        code = approved.json()["reset_code"]
        reset = client.post("/api/v1/auth/reset-password", json={
            "organization": "north", "email": "owner@example.com", "reset_code": code,
            "new_password": "Safer-password-456!", "confirm_password": "Safer-password-456!",
        })
        assert reset.status_code == 204, reset.text
        assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
        assert client.post("/api/v1/auth/reset-password", json={
            "organization": "north", "email": "owner@example.com", "reset_code": code,
            "new_password": "Another-password-789!", "confirm_password": "Another-password-789!",
        }).status_code == 400
        login(client, password="Safer-password-456!")

        with SessionLocal() as db:
            row = db.scalar(select(PasswordResetRequest))
            assert row.status == "completed" and row.reset_token_hash is None
            assert db.scalar(select(WorkflowTask)).status == "completed"
            assert db.scalar(select(UserNotification).where(UserNotification.title == "Password reset completed"))


def test_notifications_tasks_and_tenant_boundaries():
    with TestClient(app) as client:
        north = login(client)
        south = login(client, "south")
        for _ in range(5):
            assert client.post("/api/v1/auth/login", json={"organization": "north", "email": "owner@example.com", "password": "wrong-password"}).status_code == 401
        accounts = client.get("/api/v1/security/users", headers=north).json()
        assert len(accounts) == 1 and accounts[0]["locked_until"]
        assert client.post(f"/api/v1/security/users/{accounts[0]['id']}/unlock", headers=south).status_code == 404
        assert client.post(f"/api/v1/security/users/{accounts[0]['id']}/unlock", headers=north).status_code == 204
        assert client.get("/api/v1/security/users", headers=north).json()[0]["locked_until"] is None
        created = client.post("/api/v1/tasks", headers=north, json={"title": "Review cost exception", "description": "Verify the supporting records", "priority": "high"})
        assert created.status_code == 201, created.text
        task_id = created.json()["id"]
        assert client.patch(f"/api/v1/tasks/{task_id}", headers=south, json={"status": "completed"}).status_code == 404
        assert client.patch(f"/api/v1/tasks/{task_id}", headers=north, json={"status": "in_progress", "notes": "Claimed"}).status_code == 200

        sent = client.post("/api/v1/notifications", headers=north, json={"title": "Maintenance notice", "message": "The workspace will be read-only tonight.", "severity": "warning", "recipient_user_ids": []})
        assert sent.status_code == 201 and len(sent.json()) == 1
        inbox = client.get("/api/v1/notifications", headers=north).json()
        assert inbox["unread_count"] == 1
        assert client.post("/api/v1/notifications/read-all", headers=north).status_code == 204
        assert client.get("/api/v1/notifications", headers=south).json()["items"] == []


def login_as(client: TestClient, email: str, password: str, org: str = "north") -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"organization": org, "email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def make_member(client: TestClient, owner: dict[str, str], email: str = "member@example.com") -> dict:
    """A plain account with no special capabilities, used to prove the barriers."""
    created = client.post("/api/v1/users", headers=owner, json={
        "email": email, "full_name": "Member One", "password": "Member-pass-123!",
    })
    assert created.status_code == 201, created.text
    return created.json()


def test_administrator_issues_reset_codes_without_a_user_request():
    with TestClient(app) as client:
        owner = login(client)
        account = client.get("/api/v1/security/users", headers=owner).json()[0]
        issued = client.post(
            f"/api/v1/security/users/{account['id']}/reset-code", headers=owner,
            json={"notes": "Suspected mailbox compromise"},
        )
        assert issued.status_code == 200, issued.text
        payload = issued.json()
        assert payload["request"]["initiated_by"] == "administrator"
        assert "Suspected mailbox compromise" in payload["request"]["review_notes"]
        # The account holder is told, so the action is never silent.
        inbox = client.get("/api/v1/notifications", headers=owner).json()
        assert any("reset code" in item["title"].lower() for item in inbox["items"])
        reset = client.post("/api/v1/auth/reset-password", json={
            "organization": "north", "email": "owner@example.com", "reset_code": payload["reset_code"],
            "new_password": "Rotated-password-789!", "confirm_password": "Rotated-password-789!",
        })
        assert reset.status_code == 204, reset.text
        login(client, password="Rotated-password-789!")
        audit_rows = client.get("/api/v1/audit?entity_type=password_reset", headers=login(client, password="Rotated-password-789!")).json()["items"]
        assert any("without a user request" in row["summary"] for row in audit_rows)


@pytest.mark.parametrize("bulk", [False, True])
def test_admin_lock_retires_approved_code_across_unlock(bulk):
    with TestClient(app) as client:
        headers = login(client)
        member = make_member(client, headers)
        path = f"/api/v1/security/users/{member['id']}"
        issued = client.post(f"{path}/reset-code", headers=headers, json={"notes": "Verified"}).json()

        def transition(action):
            if bulk:
                result = client.post("/api/v1/security/users/bulk", headers=headers, json={
                    "user_ids": [member["id"]], "action": action, "notes": "",
                })
                assert result.status_code == 200 and result.json()["affected"] == 1
            else:
                result = client.post(f"{path}/{action}", headers=headers, json={"notes": ""})
                assert result.status_code == (200 if action == "lock" else 204)

        transition("lock")
        with SessionLocal() as db:
            row = db.get(PasswordResetRequest, issued["request"]["id"])
            assert row.status == "expired" and row.reset_token_hash is None
        transition("unlock")
        payload = {
            "organization": "north", "email": member["email"], "reset_code": issued["reset_code"],
            "new_password": "Rotated-password-789!", "confirm_password": "Rotated-password-789!",
        }
        assert client.post("/api/v1/auth/reset-password", json=payload).status_code == 400
        fresh = client.post(f"{path}/reset-code", headers=headers, json={"notes": "Verified again"})
        assert fresh.status_code == 200
        payload["reset_code"] = fresh.json()["reset_code"]
        assert client.post("/api/v1/auth/reset-password", json=payload).status_code == 204


@pytest.mark.parametrize("minutes,failures,blocked", [(36500 * 1440, 0, True), (2880, 5, True), (15, 5, False)])
def test_password_recovery_respects_pre_upgrade_holds(minutes, failures, blocked):
    from datetime import datetime, timedelta, timezone

    with TestClient(app) as client:
        headers = login(client)
        member = make_member(client, headers)
        path = f"/api/v1/security/users/{member['id']}"
        issued = client.post(f"{path}/reset-code", headers=headers, json={"notes": "Verified"}).json()
        with SessionLocal() as db:
            account = db.get(User, member["id"])
            account.failed_logins = failures
            account.locked_until = datetime.now(timezone.utc) + timedelta(minutes=minutes)
            db.commit()
        payload = {
            "organization": "north", "email": member["email"], "reset_code": issued["reset_code"],
            "new_password": "Rotated-password-789!", "confirm_password": "Rotated-password-789!",
        }
        assert client.post("/api/v1/auth/reset-password", json=payload).status_code == (409 if blocked else 204)
        with SessionLocal() as db:
            assert (db.get(User, member["id"]).locked_until is not None) == blocked
        if blocked:
            assert client.post(f"{path}/reset-code", headers=headers, json={"notes": ""}).status_code == 409
            assert client.post(f"{path}/unlock", headers=headers).status_code == 204
            assert client.post("/api/v1/auth/reset-password", json=payload).status_code == 400


def test_forced_password_change_closes_the_workspace_until_completed():
    with TestClient(app) as client:
        owner = login(client)
        member = make_member(client, owner)
        member_headers = login_as(client, member["email"], "Member-pass-123!")
        assert client.get("/api/v1/notifications", headers=member_headers).status_code == 200

        forced = client.post(f"/api/v1/security/users/{member['id']}/force-password-change", headers=owner, json={"notes": "Laptop stolen"})
        assert forced.status_code == 200, forced.text
        assert forced.json()["must_change_password"] is True
        # The old access token dies immediately because the token version moved.
        assert client.get("/api/v1/notifications", headers=member_headers).status_code == 401

        fresh = login_as(client, member["email"], "Member-pass-123!")
        blocked = client.get("/api/v1/notifications", headers=fresh)
        assert blocked.status_code == 403
        assert "requires a new password" in blocked.json()["detail"]
        me = client.get("/api/v1/auth/me", headers=fresh).json()
        assert me["must_change_password"] is True

        changed = client.post("/api/v1/auth/change-password", headers=fresh, json={
            "current_password": "Member-pass-123!", "new_password": "Member-pass-456!",
        })
        assert changed.status_code == 204, changed.text
        reopened = login_as(client, member["email"], "Member-pass-456!")
        assert client.get("/api/v1/notifications", headers=reopened).status_code == 200
        assert client.get("/api/v1/auth/me", headers=reopened).json()["must_change_password"] is False


def test_password_reuse_is_refused():
    with TestClient(app) as client:
        owner = login(client)
        member = make_member(client, owner)
        first = login_as(client, member["email"], "Member-pass-123!")
        assert client.post("/api/v1/auth/change-password", headers=first, json={
            "current_password": "Member-pass-123!", "new_password": "Member-pass-456!",
        }).status_code == 204
        second = login_as(client, member["email"], "Member-pass-456!")
        # The password the account just replaced may not be restored.
        reused = client.post("/api/v1/auth/change-password", headers=second, json={
            "current_password": "Member-pass-456!", "new_password": "Member-pass-123!",
        })
        assert reused.status_code == 422
        assert "not used before" in reused.json()["detail"]


def test_lock_unlock_bulk_and_capability_boundaries():
    with TestClient(app) as client:
        owner = login(client)
        member = make_member(client, owner)
        member_headers = login_as(client, member["email"], "Member-pass-123!")
        # A plain account may not lock or force anything, not even itself.
        assert client.post(f"/api/v1/security/users/{member['id']}/lock", headers=member_headers, json={"notes": ""}).status_code == 403
        assert client.post("/api/v1/security/users/bulk", headers=member_headers, json={"user_ids": [member["id"]], "action": "lock", "notes": ""}).status_code == 403

        locked = client.post(f"/api/v1/security/users/{member['id']}/lock", headers=owner, json={"notes": "Under investigation"})
        assert locked.status_code == 200, locked.text
        # An administrator lock is indefinite and recorded as admin_locked_at;
        # locked_until is reserved for automatic failed-login lockouts.
        assert locked.json()["admin_locked_at"] is not None
        assert client.post("/api/v1/auth/login", json={
            "organization": "north", "email": member["email"], "password": "Member-pass-123!"}).status_code == 429
        assert client.post(f"/api/v1/security/users/{member['id']}/unlock", headers=owner).status_code == 204
        login_as(client, member["email"], "Member-pass-123!")

        bulk = client.post("/api/v1/security/users/bulk", headers=owner, json={
            "user_ids": [member["id"]], "action": "force-password-change", "notes": "Quarterly rotation",
        })
        assert bulk.status_code == 200 and bulk.json()["affected"] == 1
        accounts = {row["email"]: row for row in client.get("/api/v1/security/users", headers=owner).json()}
        assert accounts[member["email"]]["must_change_password"] is True
        assert accounts[member["email"]]["active_sessions"] == 0

        # The other workspace cannot see or act on this account at all.
        south = login(client, "south")
        assert client.post(f"/api/v1/security/users/{member['id']}/lock", headers=south, json={"notes": ""}).status_code == 404
        assert client.get("/api/v1/security/users", headers=south).json()[0]["email"] == "owner@example.com"


def test_notification_centre_filters_announcements_and_recall():
    with TestClient(app) as client:
        owner = login(client)
        member = make_member(client, owner)
        role = client.post("/api/v1/roles", headers=owner, json={"name": "Estimators", "description": ""}).json()
        client.put(f"/api/v1/users/{member['id']}/roles", headers=owner, json={"ids": [role["id"]]})

        sent = client.post("/api/v1/notifications", headers=owner, json={
            "title": "Month-end closing", "message": "Submit your daily sheets by Friday.",
            "severity": "warning", "recipient_role_ids": [role["id"]],
        })
        assert sent.status_code == 201, sent.text
        announcement = client.get("/api/v1/notifications/announcements", headers=owner).json()["items"][0]
        assert announcement["audience"] == "roles" and announcement["recipient_count"] == 1
        assert "Estimators" in announcement["audience_label"]

        member_headers = login_as(client, member["email"], "Member-pass-123!")
        inbox = client.get("/api/v1/notifications?status=unread", headers=member_headers).json()
        assert inbox["total"] == 1 and inbox["unread_count"] == 1
        assert client.get("/api/v1/notifications?status=read", headers=member_headers).json()["total"] == 0
        assert client.get("/api/v1/notifications?severity=error", headers=member_headers).json()["total"] == 0
        assert client.get("/api/v1/notifications?search=closing", headers=member_headers).json()["total"] == 1
        notification_id = inbox["items"][0]["id"]
        assert client.post(f"/api/v1/notifications/{notification_id}/read", headers=member_headers).status_code == 204
        assert client.get("/api/v1/notifications/overview", headers=member_headers).json()["unread"] == 0
        assert client.post(f"/api/v1/notifications/{notification_id}/unread", headers=member_headers).status_code == 204
        assert client.get("/api/v1/notifications", headers=member_headers).json()["unread_count"] == 1

        # Recall withdraws copies that were never read; a copy the recipient has
        # already read stays in their inbox as the record of what they saw.
        recalled = client.post(f"/api/v1/notifications/announcements/{announcement['id']}/recall", headers=owner)
        assert recalled.status_code == 200 and recalled.json()["recalled_at"]
        assert recalled.json()["read_count"] == 1
        assert client.get("/api/v1/notifications", headers=member_headers).json()["total"] == 1
        assert client.post(f"/api/v1/notifications/announcements/{announcement['id']}/recall", headers=owner).status_code == 409

        # Only the recipient can act on a personal notification, and a missing one
        # explains itself instead of answering a bare "Not found".
        empty = client.get("/api/v1/notifications", headers=owner).json()["items"]
        missing = client.post(f"/api/v1/notifications/{notification_id}/read", headers=owner)
        assert missing.status_code == 404 and "not in your inbox" in missing.json()["detail"]
        assert empty is not None


def grant_permissions(client: TestClient, owner: dict[str, str], member: dict, keys: tuple[str, ...], role_name: str):
    """Give a plain account exactly the capabilities a test needs, through the normal RBAC API."""
    permissions = {row["key"]: row["id"] for row in client.get("/api/v1/permissions", headers=owner).json()}
    role = client.post("/api/v1/roles", headers=owner, json={"name": role_name, "description": ""}).json()
    client.put(f"/api/v1/roles/{role['id']}/permissions", headers=owner, json={"ids": [permissions[key] for key in keys]})
    client.put(f"/api/v1/users/{member['id']}/roles", headers=owner, json={"ids": [role["id"]]})


def test_task_manager_filters_comments_and_bulk_actions():
    with TestClient(app) as client:
        owner = login(client)
        member = make_member(client, owner)
        grant_permissions(client, owner, member, ("tasks:read",), "Task readers")
        created = client.post("/api/v1/tasks", headers=owner, json={
            "title": "Reconcile mud stock", "description": "Check the closing balance", "priority": "high",
            "assignee_user_id": member["id"], "due_at": "2020-01-01T00:00:00Z",
        })
        assert created.status_code == 201, created.text
        task = created.json()
        assert task["assignee_name"] == "Member One" and task["overdue"] is True

        member_headers = login_as(client, member["email"], "Member-pass-123!")
        mine = client.get("/api/v1/tasks?assignee=me", headers=member_headers).json()
        assert mine["total"] == 1 and mine["items"][0]["is_mine"] is True
        assert client.get("/api/v1/tasks?due=overdue", headers=owner).json()["total"] == 1
        assert client.get("/api/v1/tasks?search=mud", headers=owner).json()["total"] == 1
        assert client.get("/api/v1/tasks?priority=low", headers=owner).json()["total"] == 0
        overview = client.get("/api/v1/tasks/overview", headers=owner).json()
        assert overview["open"] == 1 and overview["overdue"] == 1 and overview["by_priority"]["high"] == 1

        comment = client.post(f"/api/v1/tasks/{task['id']}/comments", headers=member_headers, json={"notes": "Balance checked"})
        assert comment.status_code == 201, comment.text
        events = client.get(f"/api/v1/tasks/{task['id']}/events", headers=member_headers).json()
        assert [event["event_type"] for event in events] == ["created", "comment"]

        bulk = client.post("/api/v1/tasks/bulk", headers=owner, json={"task_ids": [task["id"]], "action": "complete", "notes": "Closed"})
        assert bulk.status_code == 200 and bulk.json()["affected"] == 1
        assert client.get("/api/v1/tasks?status=completed", headers=owner).json()["total"] == 1
        reopened = client.patch(f"/api/v1/tasks/{task['id']}", headers=owner, json={"status": "open", "notes": "Not reconciled"})
        assert reopened.status_code == 200 and reopened.json()["status"] == "open"

        # A member who is not assigned sees no tasks and gets a helpful refusal.
        other = make_member(client, owner, email="other@example.com")
        other_headers = login_as(client, other["email"], "Member-pass-123!")
        # Without tasks:read the queue is not even listed, and a named task is invisible.
        assert client.get("/api/v1/tasks", headers=other_headers).status_code == 403
        grant_permissions(client, owner, other, ("tasks:read",), "Task observers")
        other_headers = login_as(client, other["email"], "Member-pass-123!")
        assert client.get("/api/v1/tasks", headers=other_headers).json()["total"] == 0
        denied = client.patch(f"/api/v1/tasks/{task['id']}", headers=other_headers, json={"status": "completed"})
        assert denied.status_code == 404


def test_not_found_answers_explain_themselves():
    with TestClient(app) as client:
        owner = login(client)
        unknown = client.get("/api/v1/security/not-a-real-endpoint", headers=owner)
        assert unknown.status_code == 404
        detail = unknown.json()["detail"]
        assert "not-a-real-endpoint" in detail and detail.strip().lower() != "not found"
        missing_user = client.patch("/api/v1/users/00000000-0000-0000-0000-000000000000", headers=owner, json={"full_name": "Ghost"})
        assert missing_user.status_code == 404
        assert "user account" in missing_user.json()["detail"]
        assert "refresh the list" in missing_user.json()["detail"]
        # An unsupported method is a different sentence from a missing route: the
        # user needs to know the action is not offered here, not that the address
        # does not exist.
        wrong_method = client.get("/api/v1/users/00000000-0000-0000-0000-000000000000", headers=owner)
        assert wrong_method.status_code == 405
        assert "GET" in wrong_method.json()["detail"] and "not offered" in wrong_method.json()["detail"]
        health = client.get("/api/health").json()
        assert health["api_version"]


def test_reset_reviewer_reaches_the_queue_without_the_account_register():
    """security:password-reset alone must open the queue it is meant to work on.

    A reviewer hired to clear recovery requests has no business reading every
    account, and must not be shown a page that can only answer 403.
    """
    with TestClient(app) as client:
        owner = login(client)
        with SessionLocal() as db:
            org = db.scalar(select(Organization).where(Organization.slug == "north"))
            capability = db.scalar(select(Permission).where(
                Permission.organization_id == org.id, Permission.key == "security:password-reset"))
            reviewer_role = Role(organization_id=org.id, name="Reset reviewer", permissions=[capability])
            db.add(User(
                organization_id=org.id, email="reviewer@example.com", full_name="Reset Reviewer",
                password_hash=hash_password("Reviewer-pass-123!"), roles=[reviewer_role],
            ))
            db.commit()
        reviewer = login_as(client, "reviewer@example.com", "Reviewer-pass-123!")
        # An ordinary account asks for help. (A request for an *owner* account is
        # visible to the reviewer but only an owner may decide it — see
        # test_a_delegated_reviewer_cannot_approve_a_reset_for_an_owner.)
        make_member(client, owner)

        assert client.post("/api/v1/auth/forgot-password", json={
            "organization": "north", "email": "member@example.com", "reason": "Locked out"}).status_code == 202

        summary = client.get("/api/v1/security/overview", headers=reviewer)
        assert summary.status_code == 200, summary.text
        assert summary.json()["pending_requests"] == 1
        queue = client.get("/api/v1/security/password-reset-requests", headers=reviewer)
        assert queue.status_code == 200 and len(queue.json()) == 1
        approved = client.post(
            f"/api/v1/security/password-reset-requests/{queue.json()[0]['id']}/approve",
            headers=reviewer, json={"notes": "Verified by phone"},
        )
        assert approved.status_code == 200, approved.text

        # Reading every account, or locking one, still needs its own capability.
        denied = client.get("/api/v1/security/users", headers=reviewer)
        assert denied.status_code == 403
        assert "security:read" in denied.json()["detail"]
        assert client.post(
            f"/api/v1/security/users/{queue.json()[0]['user_id']}/lock", headers=reviewer, json={"notes": ""},
        ).status_code == 403


def _forgot(client: TestClient, organization: str = "north", email: str = "member@example.com"):
    response = client.post("/api/v1/auth/forgot-password", json={"organization": organization, "email": email, "reason": "Locked out"})
    assert response.status_code == 202, response.text


def test_recovery_forms_tolerate_how_people_type_and_paste():
    with TestClient(app) as client:
        owner = login(client)
        make_member(client, owner)
        # Workspace typed by its name, e-mail in capitals with a stray blank.
        _forgot(client, organization=" North Energy ", email=" Member@Example.com ")
        queue = client.get("/api/v1/security/password-reset-requests", headers=owner).json()
        assert [row["user_email"] for row in queue] == ["member@example.com"]

        approved = client.post(f"/api/v1/security/password-reset-requests/{queue[0]['id']}/approve", headers=owner, json={"notes": ""})
        code = approved.json()["reset_code"]
        # Pasted with a line break in the middle and a trailing blank.
        pasted = f" {code[:20]}\n{code[20:]} "
        done = client.post("/api/v1/auth/reset-password", json={
            "organization": "NORTH ", "email": "member@example.com ", "reset_code": pasted,
            "new_password": "Pasted-code-pass-2026!", "confirm_password": "Pasted-code-pass-2026!",
        })
        assert done.status_code == 204, done.text
        assert login_as(client, "member@example.com", "Pasted-code-pass-2026!")


def test_a_pending_reset_always_has_open_work_for_reviewers():
    with TestClient(app) as client:
        owner = login(client)
        make_member(client, owner)
        _forgot(client)
        tasks = client.get("/api/v1/tasks?status=active&type=password_reset", headers=owner).json()["items"]
        assert len(tasks) == 1 and tasks[0]["action_path"] == "/security"
        # The reviewer's notice opens the Security Centre, which they can always reach.
        with SessionLocal() as db:
            notice = db.scalar(select(UserNotification).where(UserNotification.notification_type == "task"))
            assert notice.action_path == "/security"

        # Somebody cancels the task while the request is still undecided.
        cancelled = client.patch(f"/api/v1/tasks/{tasks[0]['id']}", headers=owner, json={"status": "cancelled", "notes": "closed by mistake"})
        assert cancelled.status_code == 200, cancelled.text
        _forgot(client)
        queue = client.get("/api/v1/security/password-reset-requests?status=pending", headers=owner).json()
        assert len(queue) == 1, "asking twice must not open a second request"
        tasks = client.get("/api/v1/tasks?status=active&type=password_reset", headers=owner).json()["items"]
        assert len(tasks) == 1, "the pending request must be back in the Task Manager"
        # Asking a third time changes nothing.
        _forgot(client)
        assert client.get("/api/v1/tasks?status=active&type=password_reset", headers=owner).json()["total"] == 1


def test_a_lost_code_is_replaced_and_only_the_newest_code_works():
    with TestClient(app) as client:
        owner = login(client)
        make_member(client, owner)
        _forgot(client)
        row = client.get("/api/v1/security/password-reset-requests", headers=owner).json()[0]
        assert client.post(f"/api/v1/security/password-reset-requests/{row['id']}/reissue", headers=owner, json={"notes": ""}).status_code == 409
        first = client.post(f"/api/v1/security/password-reset-requests/{row['id']}/approve", headers=owner, json={"notes": "verified"}).json()["reset_code"]
        second = client.post(f"/api/v1/security/password-reset-requests/{row['id']}/reissue", headers=owner, json={"notes": ""})
        assert second.status_code == 200, second.text
        payload = {"organization": "north", "email": "member@example.com",
                   "new_password": "Newest-code-pass-2026!", "confirm_password": "Newest-code-pass-2026!"}
        assert client.post("/api/v1/auth/reset-password", json={**payload, "reset_code": first}).status_code == 400
        # A code issued from the Accounts tab retires the one issued from the queue.
        member_id = next(item["id"] for item in client.get("/api/v1/security/users", headers=owner).json() if item["email"] == "member@example.com")
        third = client.post(f"/api/v1/security/users/{member_id}/reset-code", headers=owner, json={"notes": "replaced"}).json()["reset_code"]
        assert client.post("/api/v1/auth/reset-password", json={**payload, "reset_code": second.json()["reset_code"]}).status_code == 400
        assert client.post("/api/v1/auth/reset-password", json={**payload, "reset_code": third}).status_code == 204
        # Used once, never again; and a completed request cannot be re-issued.
        assert client.post("/api/v1/auth/reset-password", json={**payload, "reset_code": third, "new_password": "Another-pass-2027!", "confirm_password": "Another-pass-2027!"}).status_code == 400
        completed = next(item for item in client.get("/api/v1/security/password-reset-requests?status=completed", headers=owner).json())
        assert client.post(f"/api/v1/security/password-reset-requests/{completed['id']}/reissue", headers=owner, json={"notes": ""}).status_code == 409


def test_a_delegated_reviewer_cannot_approve_a_reset_for_an_owner():
    with TestClient(app) as client:
        owner = login(client)
        member = make_member(client, owner)
        grant_permissions(client, owner, member, ("security:password-reset", "tasks:read"), "Reset reviewer")
        reviewer = login_as(client, "member@example.com", "Member-pass-123!")
        _forgot(client, email="owner@example.com")
        row = client.get("/api/v1/security/password-reset-requests", headers=reviewer).json()[0]
        # The reviewer sees the work in the Task Manager too...
        assert client.get("/api/v1/tasks?status=active", headers=reviewer).json()["total"] == 1
        # ...but taking over the owner account is not theirs to do.
        for action in ("approve", "reject"):
            refused = client.post(f"/api/v1/security/password-reset-requests/{row['id']}/{action}", headers=reviewer, json={"notes": ""})
            assert refused.status_code == 403, refused.text
        assert client.post(f"/api/v1/security/password-reset-requests/{row['id']}/approve", headers=owner, json={"notes": ""}).status_code == 200


def test_reviewer_cannot_issue_approve_or_reissue_own_reset():
    with TestClient(app) as client:
        admin = login(client)
        member = make_member(client, admin)
        grant_permissions(client, admin, member, ("security:password-reset",), "Reset reviewers")
        reviewer = login_as(client, "member@example.com", "Member-pass-123!")
        root = "/api/v1/security"
        notes = {"notes": "Validate separation of duties"}
        assert client.post(f"{root}/users/{member['id']}/reset-code", headers=reviewer, json=notes).status_code == 403
        assert client.get(root + "/password-reset-requests", headers=admin).json() == []
        assert client.post("/api/v1/auth/forgot-password", json={
            "organization": "north", "email": "member@example.com", "reason": "Lost my password"
        }).status_code == 202
        row = client.get(root + "/password-reset-requests", headers=admin).json()[0]
        path = f"{root}/password-reset-requests/{row['id']}"
        assert client.post(path + "/approve", headers=reviewer, json=notes).status_code == 403
        assert client.post(path + "/approve", headers=admin, json=notes).status_code == 200
        assert client.post(path + "/reissue", headers=reviewer, json=notes).status_code == 403


def test_both_activation_transitions_revoke_once():
    with TestClient(app) as client:
        admin = login(client)
        member = make_member(client, admin)
        previous = login_as(client, "member@example.com", "Member-pass-123!")
        with SessionLocal() as db:
            initial = db.get(User, member["id"]).token_version
        for active, bumps in ((False, 1), (False, 1), (True, 2)):
            response = client.patch("/api/v1/users/" + member["id"], headers=admin, json={"is_active": active})
            assert response.status_code == 200, response.text
            with SessionLocal() as db:
                target = db.get(User, member["id"])
                assert target.token_version == initial + bumps and not target.sessions
        assert client.get("/api/v1/auth/me", headers=previous).status_code == 401


def test_withdrawn_notifications_cannot_gain_read_receipts():
    inbox = "/api/v1/notifications"
    with TestClient(app) as client:
        owner = login(client)

        def send(title):
            response = client.post(inbox, headers=owner, json={"title": title, "message": "Check the schedule"})
            assert response.status_code == 201, response.text
            return response.json()[0]

        recalled = send("Withdrawn announcement")
        dismissed = send("Dismissed announcement")
        active = send("Current announcement")
        recall = client.post(f"{inbox}/announcements/{recalled['announcement_id']}/recall", headers=owner)
        assert recall.status_code == 200 and recall.json()["read_count"] == 0
        assert client.delete(f"{inbox}/{dismissed['id']}", headers=owner).status_code == 204

        for item in (recalled, dismissed):
            url = f"{inbox}/{item['id']}"
            assert client.get(url, headers=owner).status_code == 404
            assert client.post(f"{url}/read", headers=owner).status_code == 404
            assert client.post(f"{url}/unread", headers=owner).status_code == 404

        ids = [item["id"] for item in (recalled, dismissed, active)]
        assert client.post(f"{inbox}/read", json={"ids": ids}, headers=owner).status_code == 204
        with SessionLocal() as db:
            first_read = db.get(UserNotification, active["id"]).first_read_at
            assert first_read is not None
        assert client.post(f"{inbox}/{active['id']}/unread", headers=owner).status_code == 204
        assert client.post(f"{inbox}/read-all", headers=owner).status_code == 204
        with SessionLocal() as db:
            for item in (recalled, dismissed):
                row = db.get(UserNotification, item["id"])
                assert row.dismissed_at and row.first_read_at is None and row.read_at is None
            row = db.get(UserNotification, active["id"])
            assert row.read_at and row.first_read_at == first_read
        sent = client.get(f"{inbox}/announcements", headers=owner).json()["items"]
        assert {item["id"]: item["read_count"] for item in sent} == {
            recalled["announcement_id"]: 0, dismissed["announcement_id"]: 0, active["announcement_id"]: 1,
        }


def test_wat_calendar_boundaries_across_audit_notifications_and_tasks(monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.api import security
    from app.models import AuditLog

    # Lagos midnight at the year boundary is still the previous UTC day.
    start = datetime(2026, 12, 31, 23, tzinfo=timezone.utc)
    day = timedelta(days=1)
    tick = timedelta(microseconds=1)
    with TestClient(app) as client:
        headers = login(client)
        monkeypatch.setattr(security, "utcnow", lambda: start + timedelta(minutes=30))
        with SessionLocal() as db:
            owner = db.scalar(select(User).join(Organization).where(Organization.slug == "north"))
            org = owner.organization_id
            for title, stamp in [
                ("previous", start - tick), ("first", start), ("last", start + day - tick),
                ("tomorrow", start + day), ("seventh", start + 7 * day - tick), ("eighth", start + 7 * day),
            ]:
                db.add(AuditLog(organization_id=org, action="create", entity_type="calendar",
                                entity_label=title, created_at=stamp))
                db.add(UserNotification(organization_id=org, recipient_user_id=owner.id, title=title,
                                        message=title, created_at=stamp))
                db.add(WorkflowTask(organization_id=org, task_number=title, title=title,
                                    created_at=stamp, due_at=stamp))
            for i, stamp in enumerate((start - 6 * day - tick, start - 6 * day, start)):
                db.add(WorkflowTask(organization_id=org, task_number=f"closed-{i}", title="closed",
                                    status="completed", created_at=start - 8 * day, completed_at=stamp,
                                    due_at=start - day))
            db.commit()

        def get(path, **params):
            response = client.get(f"/api/v1/{path}", headers=headers, params=params)
            assert response.status_code == 200, response.text
            return response.json()

        interval = dict(date_from="2027-01-01", date_to="2027-01-01")
        audit = get("audit", entity_type="calendar", **interval)
        assert {row["entity_label"] for row in audit["items"]} == {"first", "last"}
        for route in ("notifications", "tasks"):
            assert {row["title"] for row in get(route, **interval)["items"]} == {"first", "last"}
        assert get("notifications/overview")["oldest_unread_days"] == 1
        today = get("tasks", due="today")
        overdue = get("tasks", due="overdue")
        assert {row["title"] for row in today["items"]} == {"first", "last"}
        assert not any(row["overdue"] for row in today["items"])
        assert [row["title"] for row in overdue["items"]] == ["previous"]
        assert overdue["items"][0]["overdue"]
        assert {row["title"] for row in get("tasks", due="week")["items"]} == {
            "first", "last", "tomorrow", "seventh",
        }
        overview = get("tasks/overview")
        assert overview["due_today"] == today["total"] == 2
        assert overview["overdue"] == overdue["total"] == 1
        assert overview["completed_7d"] == 2
