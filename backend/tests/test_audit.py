import asyncio
import codecs
import csv
import io
import os
import secrets
import tempfile
from datetime import datetime, timedelta, timezone

# Set the database before importing app modules (engine is constructed at import).
_db_path = tempfile.mktemp(suffix=".sqlite3")
# Set TEST_DATABASE_URL (a PostgreSQL URL, as CI does) to run this suite against
# a real server instead of the throwaway SQLite file.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_db_path}"
os.environ["SECRET_KEY"] = "test-only-secret-do-not-deploy-12345"

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.requests import ClientDisconnect

from app.api import audit as audit_api
from app.core.database import Base, engine, SessionLocal
from app.main import app
from app.models import AuditLog, Organization, User, Role, Permission
from app.core.security import hash_password

AUDIT_CSV_URL = "/api/v1/audit/export.csv"
AUDIT_INSERT = AuditLog.__table__.insert()


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        org = Organization(slug="north", name="North Energy")
        db.add(org)
        db.flush()
        keys = ["users:read", "users:create", "users:update", "roles:read", "roles:create", "roles:update", "roles:delete", "permissions:read", "permissions:create", "permissions:update", "permissions:delete", "assignments:write", "audit:read"]
        owner_role = Role(organization_id=org.id, name="Owner", is_owner=True, permissions=[Permission(organization_id=org.id, key=key, description=key) for key in keys])
        db.add(User(organization_id=org.id, email="owner@example.com", full_name="Test Owner", password_hash=hash_password("correct-password-123"), roles=[owner_role]))
        db.commit()
    yield


def login(client):
    response = client.post("/api/v1/auth/login", json={"organization": "north", "email": "owner@example.com", "password": "correct-password-123"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def actions():
    with SessionLocal() as db:
        return list(db.scalars(select(AuditLog).order_by(AuditLog.created_at, AuditLog.id)).all())


def _receipts():
    with SessionLocal() as db:
        return db.scalars(select(AuditLog).where(AuditLog.action == "export", AuditLog.entity_type == "audit")).all()


def _event(org_id, index, **overrides):
    event_id = f"event-{index:06d}"
    return {
        "id": event_id,
        "organization_id": org_id,
        "action": "update",
        "entity_type": "role",
        "entity_label": event_id,  # Encode the exact identity without changing the CSV schema.
        "actor_name": "Emily Test",
        "summary": "",
        "created_at": datetime(2025, 1, 1, tzinfo=timezone.utc),
        **overrides,
    }


@pytest.fixture
def export_spools(monkeypatch):
    spools = []

    class TrackedSpool(tempfile.SpooledTemporaryFile):
        rolled = False

        def rollover(self):
            super().rollover()
            self.rolled = True

    def open_spool(*args, **kwargs):
        spool = TrackedSpool(*args, **kwargs)
        spools.append(spool)
        return spool

    monkeypatch.setattr(audit_api, "SpooledTemporaryFile", open_spool)
    return spools


def _audit_request():
    return Request({"type": "http", "path": AUDIT_CSV_URL, "method": "GET", "headers": []})


def test_mutations_write_column_wise_audit_entries():
    with TestClient(app) as client:
        headers = login(client)
        role = client.post("/api/v1/roles", headers=headers, json={"name": "Analyst", "description": "Cost analyst"}).json()
        client.patch(f"/api/v1/roles/{role['id']}", headers=headers, json={"description": "Updated description"})
        client.post("/api/v1/users", headers=headers, json={"email": "analyst@example.com", "full_name": "Cost Analyst", "password": "Aa7!" + secrets.token_hex(12)})
        entries = actions()
        kinds = [(e.action, e.entity_type) for e in entries]
        assert ("login", "auth") in kinds
        assert ("create", "role") in kinds
        assert ("update", "role") in kinds
        assert ("create", "user") in kinds
        create = next(e for e in entries if e.action == "create" and e.entity_type == "role")
        assert create.actor_email == "owner@example.com"
        assert create.entity_label == "Analyst"
        assert create.summary
        assert create.ip_address  # request metadata captured
        # Column-wise storage: the table must not carry a JSON payload column.
        assert not any(c.name in {"payload", "data", "details_json", "extra"} for c in AuditLog.__table__.columns)


def test_login_failures_are_audited_and_list_is_permission_gated():
    with TestClient(app) as client:
        client.post("/api/v1/auth/login", json={"organization": "north", "email": "owner@example.com", "password": "wrong-password"})
        headers = login(client)
        page = client.get("/api/v1/audit?page=1&page_size=20", headers=headers)
        assert page.status_code == 200, page.text
        payload = page.json()
        assert payload["page_size"] == 20
        assert any(e["action"] == "login_failed" for e in payload["items"])
        assert payload["total"] == len(payload["items"])
        filtered = client.get("/api/v1/audit?action=login", headers=headers).json()
        assert filtered["items"] and all(e["action"] == "login" for e in filtered["items"])
        # A user without audit:read cannot read the trail (owner bypass excluded).
        with SessionLocal() as db:
            org = db.scalar(select(Organization).where(Organization.slug == "north"))
            viewer = Role(organization_id=org.id, name="Viewer")
            db.add(User(organization_id=org.id, email="viewer@example.com", full_name="Plain Viewer", password_hash=hash_password("viewer-secret-123"), roles=[viewer]))
            db.commit()
        viewer_headers = {"Authorization": f"Bearer {client.post('/api/v1/auth/login', json={'organization': 'north', 'email': 'viewer@example.com', 'password': 'viewer-secret-123'}).json()['access_token']}"}
        assert client.get("/api/v1/audit", headers=viewer_headers).status_code == 403
        assert client.get(AUDIT_CSV_URL, headers=viewer_headers).status_code == 403
        assert not _receipts()


def test_audit_csv_uses_pre_event_snapshot_and_records_receipt(monkeypatch):
    with TestClient(app) as client:
        headers = login(client)
        before = actions()
        assert before
        # Even at the cap with no filters, the new receipt must not displace a row.
        monkeypatch.setattr(audit_api, "AUDIT_EXPORT_CAP", len(before))
        response = client.get(AUDIT_CSV_URL, headers=headers)
        assert response.status_code == 200, response.text
        rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"), newline="")))
        assert [(row["action"], row["summary"]) for row in rows] == [
            (entry.action, entry.summary) for entry in reversed(before)
        ]
        receipt, = _receipts()
        assert receipt.summary == f"Requested filtered audit CSV export ({len(before):,} rows)"
        assert receipt.organization_id == before[0].organization_id


def test_audit_export_allows_exact_limit_and_rejects_one_over(export_spools):
    cap = 250_000
    assert audit_api.AUDIT_EXPORT_CAP == cap

    def assert_membership(client, headers, count):
        response = client.get(AUDIT_CSV_URL, params={"entity_type": "role"}, headers=headers)
        assert response.status_code == 200, response.text
        with io.TextIOWrapper(io.BytesIO(response.content), encoding="utf-8-sig", newline="") as text:
            # All timestamps tie. Strict zip checks that no identity is omitted, duplicated, or added.
            for expected, row in zip(range(count - 1, -1, -1), csv.DictReader(text), strict=True):
                assert row["entity_label"] == f"event-{expected:06d}"

    with TestClient(app) as client:
        headers = login(client)
        with SessionLocal() as db:
            org_id = db.scalar(select(Organization.id).where(Organization.slug == "north"))
            for start in range(0, cap - 1, 2_000):
                db.execute(AUDIT_INSERT, [_event(org_id, i) for i in range(start, min(start + 2_000, cap - 1))])
            db.commit()
        assert_membership(client, headers, cap - 1)
        with SessionLocal() as db:
            db.execute(AUDIT_INSERT, _event(org_id, cap - 1))
            db.commit()
        assert_membership(client, headers, cap)
        with SessionLocal() as db:
            db.execute(AUDIT_INSERT, _event(org_id, cap))
            db.commit()
        over = client.get(AUDIT_CSV_URL, params={"entity_type": "role"}, headers=headers)
        assert over.status_code == 422
        assert over.json() == {"detail": "This audit export exceeds the 250,000-row safety limit. Narrow the filters."}
        assert sorted(row.summary for row in _receipts()) == [
            "Requested filtered audit CSV export (249,999 rows)",
            "Requested filtered audit CSV export (250,000 rows)",
        ]
        assert len(export_spools) == 3
        assert all(spool.rolled and spool.closed for spool in export_spools)


def test_audit_csv_preserves_wat_boundaries_tenant_filters_and_escaping():
    start = datetime(2025, 6, 30, 23, tzinfo=timezone.utc)  # July 1 midnight WAT.
    end = start + timedelta(days=1)
    tick = timedelta(microseconds=1)
    label = 'Quarterly, "North"\r\nRésumé'
    with TestClient(app) as client:
        headers = login(client)
        with SessionLocal() as db:
            org_id = db.scalar(select(Organization.id).where(Organization.slug == "north"))
            other_org = Organization(slug="south", name="South Energy")
            db.add(other_org)
            db.flush()
            db.execute(AUDIT_INSERT, [
                _event(org_id, 0, created_at=start - tick),
                _event(org_id, 1, created_at=start, entity_label=label, summary="- Review complete"),
                _event(org_id, 2, created_at=end - tick),
                _event(org_id, 3, created_at=end),
                _event(other_org.id, 4, created_at=start),
                _event(org_id, 5, created_at=start, action="create"),
                _event(org_id, 6, created_at=start, entity_type="user"),
                _event(org_id, 7, created_at=start, actor_name="Another User"),
            ])
            db.commit()
        response = client.get(AUDIT_CSV_URL, headers=headers, params={
            "action": "update", "entity_type": "role", "actor": "  eMiLy  ",
            "date_from": "2025-07-01", "date_to": "2025-07-01",
        })
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "text/csv; charset=utf-8"
        assert response.headers["content-disposition"] == 'attachment; filename="audit-log.csv"'
        assert response.content.startswith(codecs.BOM_UTF8 + (
            b"created_at,actor_name,actor_email,action,entity_type,entity_label,summary,ip_address\r\n"
        ))
        rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"), newline="")))
        assert [(row["created_at"], row["entity_label"], row["summary"]) for row in rows] == [
            ("2025-07-01 23:59:59 WAT", "event-000002", ""),
            ("2025-07-01 00:00:00 WAT", label, "'- Review complete"),
        ]
        receipt, = _receipts()
        assert receipt.summary == "Requested filtered audit CSV export (2 rows)"


def test_audit_csv_keeps_snapshot_across_concurrent_audit_insert(monkeypatch):
    monkeypatch.setattr(audit_api, "AUDIT_EXPORT_FETCH_ROWS", 1)
    original_cell = audit_api.safe_csv_cell
    original_record = audit_api.audit.record

    with TestClient(app) as client, SessionLocal() as competing_db:
        headers = login(client)
        with SessionLocal() as db:
            org_id = db.scalar(select(Organization.id).where(Organization.slug == "north"))
            db.execute(AUDIT_INSERT, [_event(org_id, 0), _event(org_id, 1)])
            db.commit()
        inserted = False

        def insert_during_first_row(value):
            nonlocal inserted
            if not inserted:
                competing_db.execute(AUDIT_INSERT, _event(org_id, 2))
                if engine.dialect.name == "postgresql":
                    competing_db.commit()
                inserted = True
            return original_cell(value)

        def commit_competing_write_before_receipt(db, **kwargs):
            assert inserted
            if engine.dialect.name == "sqlite":
                # The rollback-journal fixture permits the insert during the read,
                # but the writer commits only after the read cursor is closed.
                competing_db.commit()
            return original_record(db, **kwargs)

        monkeypatch.setattr(audit_api, "safe_csv_cell", insert_during_first_row)
        monkeypatch.setattr(audit_api.audit, "record", commit_competing_write_before_receipt)
        response = client.get(AUDIT_CSV_URL, headers=headers, params={"entity_type": "role"})
        assert response.status_code == 200, response.text
        rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"), newline="")))
        assert [row["entity_label"] for row in rows] == ["event-000001", "event-000000"]
        receipt, = _receipts()
        assert receipt.summary == "Requested filtered audit CSV export (2 rows)"
        assert any(row.id == "event-000002" for row in actions())


@pytest.mark.parametrize("failure", ["serialize", "commit"])
def test_audit_csv_closes_cursor_and_spool_when_preparation_fails(monkeypatch, export_spools, failure):
    monkeypatch.setattr(audit_api, "AUDIT_EXPORT_FETCH_ROWS", 1)

    def fail(*args):
        raise OSError("test preparation failure")

    with SessionLocal() as db:
        user = db.scalar(select(User))
        db.execute(AUDIT_INSERT, [_event(user.organization_id, i) for i in range(2)])
        db.commit()
        captured_results = []
        execute = db.execute

        def capture_result(statement):
            result = execute(statement)
            captured_results.append(result)
            return result

        monkeypatch.setattr(db, "execute", capture_result)
        if failure == "serialize":
            monkeypatch.setattr(audit_api, "safe_csv_cell", fail)
        else:
            monkeypatch.setattr(db, "commit", fail)
        with pytest.raises(OSError, match="test preparation failure"):
            audit_api.export_audit_csv(db, user, _audit_request())
        result, = captured_results
        assert result.closed
        spool, = export_spools
        assert spool.closed
    assert not _receipts()


@pytest.mark.parametrize("disconnect_at", ["headers", "body", "receive"])
def test_audit_csv_closes_spool_on_disconnect(monkeypatch, export_spools, disconnect_at):
    monkeypatch.setattr(audit_api, "AUDIT_EXPORT_SPOOL_BYTES", 1)
    with SessionLocal() as db:
        user = db.scalar(select(User))
        response = audit_api.export_audit_csv(db, user, _audit_request())
    spool, = export_spools
    assert spool.rolled and not spool.closed

    async def disconnect():
        body_started = asyncio.Event()
        scope = {"type": "http", "asgi": {"spec_version": "2.3" if disconnect_at == "receive" else "2.4"}}

        async def receive():
            await body_started.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.start" and disconnect_at == "headers":
                raise OSError("client disconnected")
            if message["type"] == "http.response.body":
                if disconnect_at == "body":
                    raise OSError("client disconnected")
                body_started.set()
                await asyncio.Future()  # ASGI 2.3 cancels the pending send on disconnect.

        if disconnect_at == "receive":
            await asyncio.wait_for(response(scope, receive, send), timeout=5)
        else:
            with pytest.raises(ClientDisconnect):
                await asyncio.wait_for(response(scope, receive, send), timeout=5)

    asyncio.run(disconnect())
    assert spool.closed
    receipt, = _receipts()
    assert receipt.summary == "Requested filtered audit CSV export (0 rows)"
