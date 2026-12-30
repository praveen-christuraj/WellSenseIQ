from uuid import uuid4

from fastapi.testclient import TestClient
from test_business_dashboard import fresh_database, login  # noqa: F401
from app.core.database import SessionLocal
from app.main import app
from app.models import AuditLog, ExportEvent


def test_client_receipts_are_bound_and_replay_safe():
    with TestClient(app) as client:
        owner = login(client)
        other = login(client, organization="south")
        invoices = "/api/v1/invoice-processing/export-audit"
        assert client.post(invoices, headers=owner, json={
            "module": "unknown", "format": "csv", "record_count": 1,
        }).status_code == 422
        cases = [(invoices, dict(module=module, format=fmt, detail="filter"))
                 for module in ("unified_register", "vendor_statements") for fmt in ("csv", "xlsx")]
        cases.extend([
            ("/api/v1/cost-intelligence/exports", dict(format="pdf", sections="summary,findings")),
            ("/api/v1/rig-well/export-audit", dict(format="csv", module="wells")),
        ])
        for route, payload in cases:
            payload["record_count"] = 4
            key = {"X-Export-Key": uuid4().hex}
            for _ in range(2):
                result = client.post(route, headers=owner | key, json=payload)
                assert result.status_code == 204, result.text
            assert client.post(route, headers=other | key, json=payload).status_code == 409
            assert client.post(route, headers=owner | key, json=payload | {"record_count": 5}).status_code == 409
            if "sections" in payload:
                assert client.post(route, headers=owner | key, json=payload | {"sections": "summary"}).status_code == 409
        with SessionLocal() as db:
            events = db.query(ExportEvent).all()
            assert len(events) == len(cases)
            assert db.query(AuditLog).filter_by(action="export").count() == len(cases)
            for event in events:
                assert event.stage == "client_generated" and event.row_count == 4
                entry = db.get(AuditLog, event.id)
                assert entry.actor_user_id == event.actor_user_id
                assert "client-reported count" in entry.summary
