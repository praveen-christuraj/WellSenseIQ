"""Automated regression suite for Enterprise Invoice Management (Phases 1–9)."""

from __future__ import annotations

import os
import tempfile
from datetime import date
from decimal import Decimal

_db_path = tempfile.mktemp(suffix=".sqlite3")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_db_path}"
os.environ["SECRET_KEY"] = "test-only-secret-do-not-deploy-12345"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.domain.invoice_lifecycle import (
    bucket_age,
    calculate_outstanding,
    derive_due_status,
    derive_payment_status,
    is_active_inbox,
)
from app.main import app
from app.models import Organization, Permission, Role, User

NEW_CAPABILITIES = [
    "inbox-register", "inbox-screen", "duplicate-override", "idvs-cancel",
    "accounts-track", "epicor-track", "reconcile", "reconcile-commit",
    "payment-record", "payment-verify", "payment-reverse",
    "adjustment-manage", "adjustment-decide", "exception-manage", "followup-manage", "close",
]
BASE_CAPABILITIES = [
    *(f"master-data:{a}" for a in ("read", "create", "update", "delete", "restore", "permanent-delete", "import", "export")),
    *(f"rig-well:{a}" for a in ("read", "create", "update", "delete", "restore", "permanent-delete", "import", "export")),
    *(f"invoice-processing:{a}" for a in (
        "read", "create", "update", "delete", "restore", "permanent-delete", "import", "export",
        "configure", "submit", "verify", "epicor", "approve", "payment",
        "prepare", "check", "verify-approval", "approve-approval",
        "document-upload", "document-download", "document-delete",
        *NEW_CAPABILITIES,
    )),
    "audit:read",
]


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        for slug in ("alpha", "beta"):
            org = Organization(slug=slug, name=f"{slug.title()} Energy")
            db.add(org)
            db.flush()
            perms = [Permission(organization_id=org.id, key=k, description=k) for k in BASE_CAPABILITIES]
            owner = Role(organization_id=org.id, name="Owner", is_owner=True, permissions=perms)
            reader = Role(
                organization_id=org.id, name="Reader", is_owner=False,
                permissions=[p for p in perms if p.key == "invoice-processing:read"],
            )
            db.add_all([owner, reader])
            db.flush()
            db.add_all([
                User(
                    organization_id=org.id, email=f"owner@{slug}.example.com", full_name=f"{slug.title()} Owner",
                    password_hash=hash_password("Passw0rd!Strong"), roles=[owner], is_active=True,
                ),
                User(
                    organization_id=org.id, email=f"reader@{slug}.example.com", full_name=f"{slug.title()} Reader",
                    password_hash=hash_password("Passw0rd!Strong"), roles=[reader], is_active=True,
                ),
            ])
        db.commit()
    yield


def _login(client: TestClient, organization: str, email: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"organization": organization, "email": email, "password": "Passw0rd!Strong"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _seed_master_data(client: TestClient, headers: dict[str, str]) -> dict[str, str]:
    usd = client.post("/api/v1/master-data/currencies", headers=headers, json={
        "code": "USD", "name": "US Dollar", "symbol": "$", "description": "", "is_default": True,
    })
    assert usd.status_code == 201, usd.text
    ngn = client.post("/api/v1/master-data/currencies", headers=headers, json={
        "code": "NGN", "name": "Nigerian Naira", "symbol": "₦", "description": "", "is_default": False,
    })
    assert ngn.status_code == 201, ngn.text
    vendor = client.post("/api/v1/master-data/vendors", headers=headers, json={
        "vendor_code": "V-100", "vendor_name": "Apex Drilling Services", "vendor_type": "Third party",
        "category": "Drilling", "status": "active", "credit_terms_days": 30, "description": "",
    })
    assert vendor.status_code == 201, vendor.text
    loc = client.post("/api/v1/invoice-processing/config/locations", headers=headers, json={
        "name": "Lagos HQ", "description": "Head office", "is_active": True,
    })
    assert loc.status_code == 201, loc.text
    return {"vendor_id": vendor.json()["id"], "location_id": loc.json()["id"]}


def test_domain_lifecycle_invariants():
    assert calculate_outstanding(Decimal("1000"), Decimal("-150"), Decimal("400")) == Decimal("450.000")
    assert derive_due_status(
        due_date=date(2026, 12, 1), due_date_confirmed=False,
        payment_status="unpaid", intake_status="received", is_closed=False,
        as_of=date(2026, 12, 15), due_soon_days=7,
    ) == ("due_date_unknown", None)
    assert bucket_age(None, basis="due_date") == "due_date_unknown"
    assert bucket_age(-5, basis="due_date") == "not_due"
    assert is_active_inbox("ready_for_idvs", False) is True
    assert is_active_inbox("handed_over", False) is False
    assert derive_payment_status(currency_balances=[], legacy_paid_unreconciled=True) == "unknown_unreconciled"


def test_end_to_end_inbox_idvs_reconciliation_payments_and_closure():
    with TestClient(app) as client:
        h = _login(client, "alpha", "owner@alpha.example.com")
        md = _seed_master_data(client, h)

        # 1. Partial intake registration
        reg = client.post("/api/v1/invoice-processing/canonical", headers=h, json={
            "vendor_id": md["vendor_id"],
            "invoice_number": "APX-2026-001",
            "invoice_date": "2026-12-01",
            "receipt_date": "2026-12-02",
            "receipt_method": "email",
            "currency_code": "USD",
            "original_amount": "10000.000",
            "location_id": md["location_id"],
            "service_description": "Directional drilling services",
            "due_date": "2027-01-01",
            "due_date_confirmed": True,
            "due_date_source": "manual_confirmed",
        })
        assert reg.status_code == 201, reg.text
        inv = reg.json()
        cid = inv["id"]
        assert inv["tracking_number"].startswith("INV-")

        # 2. Exact duplicate blocked without override
        dup = client.post("/api/v1/invoice-processing/canonical", headers=h, json={
            "vendor_id": md["vendor_id"], "invoice_number": "apx-2026-001",
            "currency_code": "USD", "original_amount": "10000.000",
        })
        assert dup.status_code == 409, dup.text

        # 3. Upload shared attachment to canonical invoice
        pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
        up = client.post(
            f"/api/v1/invoice-processing/canonical/{cid}/attachments",
            headers=h,
            files=[("files", ("invoice.pdf", pdf, "application/pdf"))],
            data={"document_type": "original_invoice"},
        )
        assert up.status_code == 201, up.text
        att_id = up.json()[0]["id"]
        dl = client.get(f"/api/v1/invoice-processing/attachments/{att_id}/content", headers=h)
        assert dl.status_code == 200 and dl.content == pdf

        # 4. Transition to ready_for_idvs and Create IDVS (idempotent double-click)
        tr = client.post(f"/api/v1/invoice-processing/canonical/{cid}/intake-transition", headers=h, json={
            "target_status": "ready_for_idvs", "remarks": "Screened OK",
        })
        assert tr.status_code == 200, tr.text

        c1 = client.post(f"/api/v1/invoice-processing/canonical/{cid}/create-idvs", headers=h, json={
            "location_id": md["location_id"], "idempotency_key": "idem-1",
        })
        assert c1.status_code == 200, c1.text
        c2 = client.post(f"/api/v1/invoice-processing/canonical/{cid}/create-idvs", headers=h, json={
            "location_id": md["location_id"], "idempotency_key": "idem-2",
        })
        assert c2.status_code == 200, c2.text
        assert c1.json()["idvs_id"] == c2.json()["idvs_id"]
        assert c2.json()["already_existed"] is True

        # 5. Confirmed obligation, partial payment, verify, credit note, closure
        ob = client.post("/api/v1/invoice-processing/obligations", headers=h, json={
            "canonical_invoice_id": cid, "currency_code": "USD",
            "obligation_amount": "10000.000", "obligation_basis": "manual_confirmed", "confirm_now": True,
        })
        assert ob.status_code == 201, ob.text

        pay = client.post("/api/v1/invoice-processing/payments", headers=h, json={
            "vendor_id": md["vendor_id"], "payment_reference": "WIRE-001",
            "payment_date": "2026-12-10", "currency_code": "USD", "gross_amount": "9000.000",
            "allocations": [{"canonical_invoice_id": cid, "allocated_amount": "9000.000"}],
        })
        assert pay.status_code == 201, pay.text
        pid = pay.json()["id"]
        # Unverified payment must NOT reduce outstanding
        d_unv = client.get(f"/api/v1/invoice-processing/canonical/{cid}", headers=h).json()
        assert d_unv["balances"][0]["outstanding_amount"] == "10000.000"

        ver = client.post(f"/api/v1/invoice-processing/payments/{pid}/verify", headers=h, json={"decision": "verified"})
        assert ver.status_code == 200, ver.text

        adj = client.post("/api/v1/invoice-processing/adjustments", headers=h, json={
            "canonical_invoice_id": cid, "adjustment_type": "credit_note",
            "currency_code": "USD", "signed_amount": "-1000.000",
            "adjustment_date": "2026-12-11", "reason": "Agreed rebate",
        })
        assert adj.status_code == 201, adj.text
        url = f"/api/v1/invoice-processing/adjustments/{adj.json()['id']}/decide"
        assert not adj.json()["can_decide"]
        assert client.post(url, headers=h, json={"decision": "approved"}).status_code == 403
        reviewer = _login(client, "alpha", "reader@alpha.example.com")
        assert client.post(url, headers=reviewer, json={"decision": "approved"}).status_code == 403
        with SessionLocal() as db:
            account = db.scalar(select(User).where(User.email == "reader@alpha.example.com"))
            account.roles[0].permissions.append(db.scalar(select(Permission).where(
                Permission.organization_id == account.organization_id,
                Permission.key == "invoice-processing:adjustment-decide",
            )))
            db.commit()
        dec = client.post(url, headers=reviewer, json={"decision": "approved"})
        assert dec.status_code == 200, dec.text

        d_paid = client.get(f"/api/v1/invoice-processing/canonical/{cid}", headers=h).json()
        assert d_paid["payment_status"] == "fully_settled"
        assert d_paid["balances"][0]["outstanding_amount"] == "0.000"

        # 6. Epicor CSV reconciliation upload -> preview -> commit -> idempotent re-commit blocked
        csv_bytes = (
            "AP Ref,Invoice Number,Vendor Code,Currency,Amount,Status,Registered Date\n"
            "EP-9001,APX-2026-001,V-100,USD,10000.000,Approved,2026-12-05\n"
        ).encode("utf-8")
        up_b = client.post(
            "/api/v1/invoice-processing/reconciliation/batches/upload",
            headers=h, files={"file": ("epicor.csv", csv_bytes, "text/csv")},
        )
        assert up_b.status_code == 201, up_b.text
        bid = up_b.json()["id"]
        assert up_b.json()["matched_rows"] == 1
        cm = client.post(f"/api/v1/invoice-processing/reconciliation/batches/{bid}/commit", headers=h, json={})
        assert cm.status_code == 200, cm.text
        assert cm.json()["committed_rows"] == 1
        cm2 = client.post(f"/api/v1/invoice-processing/reconciliation/batches/{bid}/commit", headers=h, json={})
        assert cm2.status_code == 200 and cm2.json()["status"] == "committed"

        # 7. Cross-tenant isolation & RBAC
        hb = _login(client, "beta", "owner@beta.example.com")
        assert client.get(f"/api/v1/invoice-processing/canonical/{cid}", headers=hb).status_code == 404
        assert client.get(f"/api/v1/invoice-processing/statements/{md['vendor_id']}", headers=hb).status_code == 404
        hr = _login(client, "alpha", "reader@alpha.example.com")
        assert client.post("/api/v1/invoice-processing/canonical", headers=hr, json={"invoice_number": "X"}).status_code == 403

        # 8. SLA sweep idempotency & no hardcoded active rules
        rules = client.get("/api/v1/invoice-processing/sla-rules", headers=h).json()
        assert all(not r["is_active"] and r["target_days"] is None for r in rules)
        sw = client.post("/api/v1/invoice-processing/sla/sweep", headers=h)
        assert sw.status_code == 200, sw.text

        # 9. Vendor statement disclaimer & 5-basis ageing
        st = client.get(f"/api/v1/invoice-processing/statements/{md['vendor_id']}", headers=h)
        assert st.status_code == 200 and "departmental" in st.json()["disclaimer"].lower()
        for basis in ("due_date", "receipt_date", "stage_entry", "submission_date", "last_update"):
            ag = client.get(f"/api/v1/invoice-processing/ageing?basis={basis}&open_only=false", headers=h)
            assert ag.status_code == 200, ag.text
