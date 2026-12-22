import os
import tempfile
from decimal import Decimal
from io import BytesIO

_db_path = tempfile.mktemp(suffix=".sqlite3")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_db_path}"
os.environ["SECRET_KEY"] = "test-only-secret-do-not-deploy-12345"

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.main import app
from app.models import AuditLog, Organization, Permission, Role, User
from app.schemas.invoice_processing import InvoiceApprovalCategoryOut, InvoiceApprovalQueueItem, InvoiceDetailOut

CAPABILITIES = [
    *(f"master-data:{action}" for action in ("read", "create", "update", "delete", "restore", "permanent-delete", "import", "export")),
    *(f"rig-well:{action}" for action in ("read", "create", "update", "delete", "restore", "permanent-delete", "import", "export")),
    *(f"invoice-processing:{action}" for action in (
        "read", "create", "update", "delete", "restore", "permanent-delete", "import", "export",
        "configure", "submit", "verify", "epicor", "approve", "payment",
        "prepare", "check", "verify-approval", "approve-approval",
        "document-upload", "document-download", "document-delete",
    )),
    "audit:read",
]


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        for slug in ("north", "south"):
            organization = Organization(slug=slug, name=f"{slug.title()} Energy")
            db.add(organization)
            db.flush()
            permissions = [Permission(organization_id=organization.id, key=key, description=key) for key in CAPABILITIES]
            owner = Role(organization_id=organization.id, name="Owner", is_owner=True, permissions=permissions)
            db.add(User(
                organization_id=organization.id, email="owner@example.com", full_name="Test Owner",
                password_hash=hash_password("correct-password-123"), roles=[owner],
            ))
        db.commit()
    yield


def login(client: TestClient, organization: str = "north") -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={
        "organization": organization, "email": "owner@example.com", "password": "correct-password-123",
    })
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_currency(client, headers, code="USD", default=False):
    response = client.post("/api/v1/master-data/currencies", headers=headers, json={
        "code": code, "name": "US Dollar" if code == "USD" else "Nigerian Naira",
        "symbol": "$" if code == "USD" else "₦", "description": "", "is_default": default,
    })
    assert response.status_code == 201, response.text
    return response.json()


def create_commercial_scope(client, headers):
    create_currency(client, headers, "USD", True)
    create_currency(client, headers, "NGN")
    vendor = client.post("/api/v1/master-data/vendors", headers=headers, json={
        "vendor_code": "VEND-01", "vendor_name": "Example Oilfield Services", "vendor_type": "Third party",
        "category": "Drilling", "status": "active", "credit_terms_days": 45, "description": "",
    })
    assert vendor.status_code == 201, vendor.text
    vendor = vendor.json()
    order = client.post("/api/v1/master-data/po-so-orders", headers=headers, json={
        "order_number": "PO-001", "order_type": "PO", "vendor_id": vendor["id"],
        "issue_date": "2026-01-01", "expiry_date": "2026-12-31", "status": "open", "description": "",
    })
    assert order.status_code == 201, order.text
    order = order.json()
    block = client.post("/api/v1/rig-well/blocks", headers=headers, json={
        "block_code": "OML-01", "block_name": "Example Block", "description": "",
    }).json()
    rig = client.post("/api/v1/rig-well/rigs", headers=headers, json={
        "rig_code": "RIG-01", "rig_name": "Example Rig", "remarks": "",
    }).json()
    well = client.post("/api/v1/rig-well/wells", headers=headers, json={
        "rig_id": rig["id"], "block_id": block["id"], "well_code": "WELL-01", "well_name": "Example Well",
        "well_location": "Example Location", "objective": "Production", "remarks": "",
    })
    assert well.status_code == 201, well.text
    return vendor, order, block, rig, well.json()


def create_configuration(client, headers, vendor, block):
    location = client.post("/api/v1/invoice-processing/config/locations", headers=headers, json={
        "name": "Port Harcourt", "description": "Main base", "is_active": True,
    })
    assert location.status_code == 201, location.text
    location = location.json()
    category = client.post("/api/v1/invoice-processing/config/categories", headers=headers, json={
        "name": "Completion Services", "description": "", "is_active": True,
    }).json()
    vat = client.post("/api/v1/invoice-processing/config/taxes", headers=headers, json={
        "tax_code": "VAT", "tax_name": "VAT", "rate_percent": "7.5", "direction": "addition",
        "is_common": True, "description": "", "is_active": True, "vendor_ids": [],
    })
    assert vat.status_code == 201, vat.text
    wht = client.post("/api/v1/invoice-processing/config/taxes", headers=headers, json={
        "tax_code": "WHT", "tax_name": "Withholding Tax", "rate_percent": "5", "direction": "deduction",
        "is_common": False, "description": "", "is_active": True, "vendor_ids": [vendor["id"]],
    })
    assert wht.status_code == 201, wht.text
    rate = client.post("/api/v1/invoice-processing/config/exchange-rates", headers=headers, json={
        "base_currency": "USD", "quote_currency": "NGN", "rate": "1600", "description": "Budget rate", "is_active": True,
    })
    assert rate.status_code == 201, rate.text
    term = client.post("/api/v1/invoice-processing/config/payment-terms", headers=headers, json={
        "term_code": "30-60-40", "term_name": "30 days · 60% USD / 40% NGN", "payment_days": 30,
        "description": "Standard split", "is_active": True,
        "splits": [{"currency_code": "USD", "percentage": "60"}, {"currency_code": "NGN", "percentage": "40"}],
        "vendor_ids": [vendor["id"]],
    })
    assert term.status_code == 201, term.text
    # Replacing unique child currencies/vendor links on configuration edit must
    # flush removals before reinserting the same keys.
    updated_wht = client.patch(f"/api/v1/invoice-processing/config/taxes/{wht.json()['id']}", headers=headers, json={
        "tax_code": "WHT", "tax_name": "Withholding Tax", "rate_percent": "5", "direction": "deduction",
        "is_common": False, "description": "", "is_active": True, "vendor_ids": [vendor["id"]],
    })
    assert updated_wht.status_code == 200, updated_wht.text
    updated_term = client.patch(f"/api/v1/invoice-processing/config/payment-terms/{term.json()['id']}", headers=headers, json={
        "term_code": "30-60-40", "term_name": "30 days · 60% USD / 40% NGN", "payment_days": 30,
        "description": "Standard split", "is_active": True,
        "splits": [{"currency_code": "USD", "percentage": "60"}, {"currency_code": "NGN", "percentage": "40"}],
        "vendor_ids": [vendor["id"]],
    })
    assert updated_term.status_code == 200, updated_term.text
    assert len(updated_term.json()["splits"]) == 2 and updated_term.json()["vendor_ids"] == [vendor["id"]]
    classified = client.put(f"/api/v1/invoice-processing/config/blocks/{block['id']}", headers=headers, json={"category": "jv"})
    assert classified.status_code == 200, classified.text
    return location, category, term.json()


def test_master_data_uom_and_currency_are_visible_in_register_and_idvs_reference():
    with TestClient(app) as client:
        headers = login(client)
        uom = client.post("/api/v1/master-data/uom", headers=headers, json={
            "code": "bbl", "name": "Barrel", "symbol": "bbl",
        })
        currency = client.post("/api/v1/master-data/currencies", headers=headers, json={
            "code": "idvs", "name": "IDVS Test Currency", "symbol": "¤",
        })
        assert uom.status_code == 201, uom.text
        assert currency.status_code == 201, currency.text

        uom_rows = client.get("/api/v1/master-data/uom", headers=headers)
        currency_rows = client.get("/api/v1/master-data/currencies", headers=headers)
        assert [row["code"] for row in uom_rows.json()] == ["BBL"]
        assert [(row["code"], row["is_default"]) for row in currency_rows.json()] == [("IDVS", True)]

        reference = client.get("/api/v1/invoice-processing/reference", headers=headers)
        assert reference.status_code == 200, reference.text
        assert [(row["currency_code"], row["is_default"]) for row in reference.json()["currencies"]] == [("IDVS", True)]


def invoice_payload(vendor, order, block, rig, well, location, category, term):
    return {
        "idvs_date": "2026-01-03", "invoice_number": "INV-001", "invoice_date": "2026-01-01",
        "invoice_received_date": "2026-01-03", "vendor_id": vendor["id"], "order_id": order["id"],
        "block_id": block["id"], "rig_id": rig["id"], "well_id": well["id"], "location_id": location["id"],
        "field_name": "Example Field", "phase": "Completion", "description_category_id": category["id"],
        "service_description": "Completion equipment", "detailed_description": "Two verification lines",
        "concerned_person": "Cost Engineer", "service_from": "2025-12-01", "service_to": "2025-12-31",
        "currency_code": "USD", "payment_term_id": term["id"], "payment_tenure_days": None,
        "disallowed_amount": "4.5", "advance_amount": "10", "remarks": "Initial IDVS",
        "lines": [{
            "description": "Packers", "invoice_quantity": "2", "invoice_unit_price": "100",
            "verified_quantity": "2", "verified_unit_price": "90", "remarks": "Contract rate",
        }],
        "taxes": None, "payment_splits": None,
    }


DIGITAL_PERMISSIONS = {
    "prepared": "invoice-processing:prepare",
    "checked": "invoice-processing:check",
    "verified": "invoice-processing:verify-approval",
    "approved": "invoice-processing:approve-approval",
}
APPROVAL_CATEGORY_BASE = "/api/v1/invoice-processing/config/approval-categories"
STAGE_PASSWORD = "correct-password-123"


def create_workspace_user(organization_slug, email, full_name, permission_keys):
    with SessionLocal() as db:
        organization = db.query(Organization).filter_by(slug=organization_slug).one()
        permissions = db.query(Permission).filter(
            Permission.organization_id == organization.id,
            Permission.key.in_(permission_keys),
        ).all()
        role = Role(organization_id=organization.id, name=f"{full_name} role", permissions=permissions)
        user = User(
            organization_id=organization.id, email=email, full_name=full_name,
            password_hash=hash_password(STAGE_PASSWORD), roles=[role],
        )
        db.add(user)
        db.commit()
        return user.id


def login_workspace_user(client, organization_slug, email):
    response = client.post("/api/v1/auth/login", json={
        "organization": organization_slug, "email": email, "password": STAGE_PASSWORD,
    })
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def workspace_owner(client, headers):
    # Both workspaces deliberately have an owner with the same email.
    response = client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 200, response.text
    owner = response.json()
    assert owner["is_owner"] is True and owner["email"] == "owner@example.com"
    return owner


def create_approval_categories(client, headers, role_users=None, designations=None):
    """Configure one member per stage; the owner may legitimately hold all four."""
    role_users = role_users or {}
    designations = designations or {
        "prepared": "Cost Engineer", "checked": "Senior Cost Analyst",
        "verified": "Finance Manager", "approved": "Country Manager",
    }
    owner_id = workspace_owner(client, headers)["id"]
    people = {}
    for role in DIGITAL_PERMISSIONS:
        user_id = role_users.get(role, owner_id)
        response = client.put(f"{APPROVAL_CATEGORY_BASE}/{role}", headers=headers, json={"members": [{
            "user_id": user_id,
            "designation": designations.get(role, ""),
            "is_active": True,
        }]})
        assert response.status_code == 200, response.text
        category = InvoiceApprovalCategoryOut.model_validate(response.json())
        assert category.signoff_role == role
        assert [member.user_id for member in category.members] == [user_id]
        people[role] = response.json()["members"][0]
    return people


def all_approvals(people):
    return [{
        "role": role, "user_id": people[role]["user_id"],
        "designation": people[role]["designation"],
    } for role in DIGITAL_PERMISSIONS]


def invoice_detail(response, invoice_id, status_code=200):
    assert response.status_code == status_code, response.text
    payload = response.json()
    detail = InvoiceDetailOut.model_validate(payload)
    assert detail.id == invoice_id
    return payload


def approval_queue(client, headers, scope="pending"):
    response = client.get(f"/api/v1/invoice-processing/approvals?scope={scope}", headers=headers)
    assert response.status_code == 200, response.text
    return [InvoiceApprovalQueueItem.model_validate(item) for item in response.json()]


def complete_digital_approval(client, headers, invoice_id):
    url = f"/api/v1/invoice-processing/invoices/{invoice_id}"
    current = invoice_detail(client.get(url, headers=headers), invoice_id)
    for action, expected in (
        ("submit", "pending_check"),
        ("approve", "pending_verification"),
        ("approve", "pending_approval"),
        ("approve", "approved"),
    ):
        revision = current["revision"]
        response = client.post(f"{url}/approval", headers=headers, json={
            "action": action, "expected_revision": revision, "remarks": expected,
        })
        current = invoice_detail(response, invoice_id)
        assert current["approval_status"] == expected and current["revision"] == revision + 1
    return current


def test_idvs_calculations_workflow_documents_dashboard_and_tenant_isolation():
    with TestClient(app) as client:
        north = login(client)
        south = login(client, "south")
        vendor, order, block, rig, well = create_commercial_scope(client, north)
        location, category, term = create_configuration(client, north, vendor, block)
        references = client.get("/api/v1/invoice-processing/reference", headers=north)
        assert references.status_code == 200, references.text
        assert references.json()["vendors"][0]["payment_term_id"] == term["id"]
        assert {item["currency_code"] for item in references.json()["currencies"]} == {"USD", "NGN"}
        configuration = client.get("/api/v1/invoice-processing/configuration", headers=north)
        assert configuration.status_code == 200
        assert configuration.json()["vendors"][0]["id"] == vendor["id"]
        people = create_approval_categories(client, north)
        payload = invoice_payload(vendor, order, block, rig, well, location, category, term)
        payload["approvals"] = all_approvals(people)
        created = client.post("/api/v1/invoice-processing/invoices", headers=north, json=payload)
        assert created.status_code == 201, created.text
        row = created.json()
        assert row["idvs_number"] == "IDVS-2026-00001"
        assert row["due_date"] == "2026-01-31"
        assert Decimal(row["invoice_subtotal"]) == Decimal("200")
        assert Decimal(row["verified_subtotal"]) == Decimal("180")
        assert Decimal(row["invoice_tax_total"]) == Decimal("5")
        assert Decimal(row["verified_tax_total"]) == Decimal("4.5")
        assert Decimal(row["invoice_total"]) == Decimal("205")
        assert Decimal(row["verified_total"]) == Decimal("184.5")
        assert Decimal(row["adjusted_verified_amount"]) == Decimal("170")
        assert Decimal(row["difference_amount"]) == Decimal("20.5")
        assert {tax["source"] for tax in row["taxes"]} == {"common", "vendor"}
        splits = {split["currency_code"]: split for split in row["payment_splits"]}
        assert Decimal(splits["USD"]["amount"]) == Decimal("102")
        assert Decimal(splits["NGN"]["amount"]) == Decimal("108800")
        assert row["block_category"] == "jv"
        assert row["approval_status"] == "draft"
        assert client.post(f"/api/v1/invoice-processing/invoices/{row['id']}/workflow", headers=north, json={
            "action": "submit", "action_date": "2026-01-04", "remarks": "Too early",
        }).status_code == 409
        # A draft remains editable before approval, including replacement of its
        # unique-per-invoice payment split rows; the revision guard still applies.
        draft_update = {**payload, "service_description": "Corrected completion equipment", "expected_revision": row["revision"]}
        updated = client.put(f"/api/v1/invoice-processing/invoices/{row['id']}", headers=north, json=draft_update)
        assert updated.status_code == 200, updated.text
        row = updated.json()
        assert row["revision"] == 1 and row["service_description"] == "Corrected completion equipment"
        assert len(row["payment_splits"]) == 2
        stale = client.put(f"/api/v1/invoice-processing/invoices/{row['id']}", headers=north, json={**draft_update, "expected_revision": 0})
        assert stale.status_code == 409
        invoice_url = f"/api/v1/invoice-processing/invoices/{row['id']}"
        approved = complete_digital_approval(client, north, row["id"])
        assert {item["role"]: item["user_id"] for item in approved["approval_assignments"]} == {
            role: people[role]["user_id"] for role in DIGITAL_PERMISSIONS
        }
        assert approved["signatures"][0]["name"] == "Test Owner"
        approved_locked = client.put(invoice_url, headers=north, json={**draft_update, "expected_revision": approved["revision"]})
        assert approved_locked.status_code == 409, approved_locked.text
        reopened = client.post(f"{invoice_url}/approval", headers=north, json={
            "action": "reopen", "expected_revision": approved["revision"], "remarks": "Correct source detail",
        })
        row = invoice_detail(reopened, approved["id"])
        assert row["approval_status"] == "returned" and row["approval_cycle"] == 1
        assert [event["action"] for event in row["approval_events"]] == ["submitted", "checked", "verified", "approved", "reopened"]
        blocked = client.post(f"{invoice_url}/workflow", headers=north, json={
            "action": "submit", "action_date": "2026-01-04", "remarks": "Approval was reopened",
        })
        assert blocked.status_code == 409, blocked.text
        row = complete_digital_approval(client, north, row["id"])
        assert row["approval_cycle"] == 2

        # Cross-tenant identifiers never resolve, and workflow order is server-enforced.
        assert client.get(f"/api/v1/invoice-processing/invoices/{row['id']}", headers=south).status_code == 404
        wrong = client.post(f"/api/v1/invoice-processing/invoices/{row['id']}/workflow", headers=north, json={
            "action": "approve_epicor", "action_date": "2026-01-05", "remarks": "Too early",
        })
        assert wrong.status_code == 409
        for action, day, expected in (
            ("submit", "2026-01-04", "submitted"),
            ("send_to_accounts", "2026-01-06", "sent_to_accounts"),
            ("receive_epicor", "2026-01-08", "epicor_pending"),
            ("approve_epicor", "2026-01-10", "approved"),
        ):
            moved = client.post(f"/api/v1/invoice-processing/invoices/{row['id']}/workflow", headers=north, json={
                "action": action, "action_date": day, "remarks": f"{action} checked",
            })
            assert moved.status_code == 200, moved.text
            assert moved.json()["status"] == expected
        locked = client.put(f"/api/v1/invoice-processing/invoices/{row['id']}", headers=north, json=payload)
        assert locked.status_code == 409
        assert client.post(f"/api/v1/invoice-processing/invoices/{row['id']}/approval", headers=north, json={
            "action": "reopen", "expected_revision": moved.json()["revision"], "remarks": "Milestone started",
        }).status_code == 409
        paid = client.post(f"/api/v1/invoice-processing/invoices/{row['id']}/payment", headers=north, json={
            "paid_date": "2026-01-15", "payment_reference": "EPICOR-PAY-01", "remarks": "Settled",
        })
        assert paid.status_code == 200, paid.text
        assert paid.json()["display_status"] == "paid"
        assert len(paid.json()["history"]) == 5

        document = client.post(f"/api/v1/invoice-processing/invoices/{row['id']}/attachments", headers=north,
            files={"files": ("support.pdf", b"%PDF-1.4 supporting document", "application/pdf")},
            data={"label": "Signed field ticket", "notes": "Source document"},
        )
        assert document.status_code == 201, document.text
        attachment = document.json()[0]
        assert attachment["is_pdf"] is True and attachment["can_inline"] is True
        opened = client.get(f"/api/v1/invoice-processing/attachments/{attachment['id']}/content?inline=true", headers=north)
        assert opened.status_code == 200
        assert opened.headers["content-disposition"].startswith("inline")
        assert opened.content.startswith(b"%PDF")
        workbook = Workbook()
        workbook.active.append(["Item", "Quantity"])
        workbook.active.append(["Packers", 2])
        with BytesIO() as stream:
            workbook.save(stream)
            workbook_bytes = stream.getvalue()
        spreadsheet = client.post(f"/api/v1/invoice-processing/invoices/{row['id']}/attachments", headers=north,
            files={"files": ("support.xlsx", workbook_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert spreadsheet.status_code == 201, spreadsheet.text
        assert spreadsheet.json()[0]["is_pdf"] is False and spreadsheet.json()[0]["can_inline"] is False
        downloaded = client.get(f"/api/v1/invoice-processing/attachments/{spreadsheet.json()[0]['id']}/content?inline=true", headers=north)
        assert downloaded.status_code == 200, downloaded.text
        assert downloaded.headers["content-disposition"].startswith("attachment")
        assert downloaded.content == workbook_bytes
        oversized = client.post(
            f"/api/v1/invoice-processing/invoices/{row['id']}/attachments", headers=north,
            files={"files": ("too-large.pdf", b"x" * (25 * 1024 * 1024 + 1), "application/pdf")},
        )
        assert oversized.status_code == 413

        dashboard = client.get("/api/v1/invoice-processing/dashboard", headers=north)
        assert dashboard.status_code == 200, dashboard.text
        data = dashboard.json()
        assert data["total_invoices"] == 1 and data["paid_count"] == 1
        assert data["jv_block_count"] == 1 and data["attachment_count"] == 2
        assert data["currency_totals"][0]["currency_code"] == "USD"
        assert data["vendor_rows"][0]["verified_total"] == "184.500"
        assert data["block_rows"][0]["block_code"] == "OML-01"
        assert len(data["ageing_rows"]) == 5
        assert {row["currency_code"] for row in data["ageing_rows"]} == {"USD"}
        assert data["recent_activity"][0]["action_label"] == "Paid date recorded"
        assert data["recent_activity"][0]["invoice_id"] == row["id"]
        assert data["approval_approved_count"] == 1 and data["approval_pending_check_count"] == 0
        approval_counts = {item["status"]: item["count"] for item in data["approval_status_counts"]}
        assert approval_counts["approved"] == 1 and sum(approval_counts.values()) == 1
        assert data["approval_awaiting_me_count"] == 0
        assert data["approval_awaiting_me_rows"] == []
        events = [item for item in reversed(data["recent_approval_activity"]) if item["invoice_id"] == row["id"]]
        assert [(event["cycle"], event["action"]) for event in events] == [
            (1, "submitted"), (1, "checked"), (1, "verified"), (1, "approved"), (1, "reopened"),
            (2, "submitted"), (2, "checked"), (2, "verified"), (2, "approved"),
        ]
        assert approval_queue(client, north) == []
        register = client.get("/api/v1/invoice-processing/invoices", headers=north)
        assert register.status_code == 200, register.text
        assert [(item["id"], item["approval_status"], item["current_approval_assignee"]) for item in register.json()] == [
            (row["id"], "approved", ""),
        ]
        assert client.post("/api/v1/invoice-processing/export-audit", headers=north, json={
            "module": "idvs", "format": "pdf", "record_count": 1, "detail": row["idvs_number"],
        }).status_code == 204
        with SessionLocal() as db:
            actions = {entry.action for entry in db.query(AuditLog).all()}
            assert {"create", "submit", "send_to_accounts", "receive_epicor", "approve_epicor", "payment", "document_upload", "document_download", "export"}.issubset(actions)
        assert client.post("/api/v1/invoice-processing/invoices/bulk-delete", headers=north, json={"ids": [row["id"]]}).status_code == 200
        deleted_detail = client.get(f"/api/v1/invoice-processing/invoices/{row['id']}", headers=north)
        assert deleted_detail.status_code == 200 and deleted_detail.json()["is_deleted"] is True
        assert client.delete(f"/api/v1/invoice-processing/attachments/{spreadsheet.json()[0]['id']}", headers=north).status_code == 409
        assert client.post("/api/v1/invoice-processing/invoices/bulk-restore", headers=north, json={"ids": [row["id"]]}).status_code == 200


def test_inverse_payment_split_rate_that_would_round_to_zero_is_rejected():
    with TestClient(app) as client:
        headers = login(client)
        vendor, order, block, rig, well = create_commercial_scope(client, headers)
        location, category, term = create_configuration(client, headers, vendor, block)
        rate_url = "/api/v1/invoice-processing/config/exchange-rates"
        rate_id = client.get("/api/v1/invoice-processing/configuration", headers=headers).json()["exchange_rates"][0]["id"]
        rate = {"base_currency": "USD", "quote_currency": "NGN", "rate": "2000.001", "is_active": True}
        assert client.patch(f"{rate_url}/{rate_id}", headers=headers, json=rate).is_success
        payload = invoice_payload(vendor, order, block, rig, well, location, category, term)
        payload.update(currency_code="NGN", payment_splits=[{"currency_code": "USD", "percentage": "100"}])
        invoice_url = "/api/v1/invoice-processing/invoices"
        rejected = client.post(invoice_url, headers=headers, json=payload)
        assert rejected.status_code == 422 and "too small for three decimal places" in rejected.json()["detail"]
        assert client.patch(f"{rate_url}/{rate_id}", headers=headers, json={**rate, "rate": "2000"}).is_success
        accepted = client.post(invoice_url, headers=headers, json=payload)
        assert accepted.status_code == 201, accepted.text
        assert Decimal(accepted.json()["payment_splits"][0]["exchange_rate"]) == Decimal("0.001")


def test_multiline_import_lifecycle_and_row_errors():
    with TestClient(app) as client:
        headers = login(client)
        vendor, order, block, rig, well = create_commercial_scope(client, headers)
        location, category, term = create_configuration(client, headers, vendor, block)
        base = {
            "idvs_number": "IDVS-IMPORT-01", "idvs_date": "2026-02-03", "invoice_received_date": "2026-02-03",
            "vendor_code": "VEND-01", "order_number": "PO-001", "invoice_number": "INV-IMPORT",
            "invoice_date": "2026-02-01", "block_code": "OML-01", "rig_code": "RIG-01", "well_code": "WELL-01",
            "location": "Port Harcourt", "description_category": "Completion Services",
            "service_description": "Imported services", "detailed_description": "", "concerned_person": "",
            "field_name": "", "phase": "Drilling", "service_from": "", "service_to": "", "currency_code": "USD",
            "payment_term_code": "30-60-40", "payment_tenure_days": "", "disallowed_amount": 0,
            "advance_amount": 0, "line_remarks": "", "remarks": "",
        }
        rows = [
            {**base, "description": "Line one", "invoice_quantity": 2, "invoice_unit_price": 50, "verified_quantity": 2, "verified_unit_price": 50},
            {**base, "description": "Line two", "invoice_quantity": 1, "invoice_unit_price": 25, "verified_quantity": 1, "verified_unit_price": 20},
        ]
        imported = client.post("/api/v1/invoice-processing/import", headers=headers, json={"rows": rows})
        assert imported.status_code == 200, imported.text
        assert imported.json() == {"imported_count": 2, "invoice_count": 1, "errors": [], "success": True}
        listing = client.get("/api/v1/invoice-processing/invoices", headers=headers).json()
        assert len(listing) == 1 and listing[0]["line_count"] == 2
        invoice_id = listing[0]["id"]
        detail = client.get(f"/api/v1/invoice-processing/invoices/{invoice_id}", headers=headers).json()
        assert Decimal(detail["invoice_subtotal"]) == Decimal("125")
        assert Decimal(detail["verified_subtotal"]) == Decimal("120")

        bad = client.post("/api/v1/invoice-processing/import", headers=headers, json={"rows": [
            {**base, "invoice_number": "INV-BAD", "location": "Missing", "description": "Bad", "invoice_quantity": 1, "invoice_unit_price": 1},
        ]})
        assert bad.json()["success"] is False and "Row 2" in bad.json()["errors"][0]
        assert len(client.get("/api/v1/invoice-processing/invoices", headers=headers).json()) == 1

        assert client.post("/api/v1/invoice-processing/invoices/bulk-delete", headers=headers, json={"ids": [invoice_id]}).status_code == 200
        assert client.get("/api/v1/invoice-processing/invoices", headers=headers).json() == []
        assert len(client.get("/api/v1/invoice-processing/invoices/deleted", headers=headers).json()) == 1
        assert client.post("/api/v1/invoice-processing/invoices/bulk-restore", headers=headers, json={"ids": [invoice_id]}).status_code == 200
        assert client.post("/api/v1/invoice-processing/invoices/bulk-delete", headers=headers, json={"ids": [invoice_id]}).status_code == 200
        assert client.post("/api/v1/invoice-processing/invoices/bulk-permanent-delete", headers=headers, json={"ids": [invoice_id]}).status_code == 200
        assert client.get("/api/v1/invoice-processing/invoices/deleted", headers=headers).json() == []


def test_invoice_capabilities_are_independently_enforced():
    with SessionLocal() as db:
        organization = db.query(Organization).filter_by(slug="north").one()
        read = db.query(Permission).filter_by(organization_id=organization.id, key="invoice-processing:read").one()
        reviewer_role = Role(organization_id=organization.id, name="Invoice read only", permissions=[read])
        db.add(User(
            organization_id=organization.id, email="reviewer@example.com", full_name="Invoice Reviewer",
            password_hash=hash_password("correct-password-123"), roles=[reviewer_role],
        ))
        db.commit()
    with TestClient(app) as client:
        response = client.post("/api/v1/auth/login", json={
            "organization": "north", "email": "reviewer@example.com", "password": "correct-password-123",
        })
        headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        assert client.get("/api/v1/invoice-processing/dashboard", headers=headers).status_code == 200
        assert client.get("/api/v1/invoice-processing/configuration", headers=headers).status_code == 403
        assert client.post("/api/v1/invoice-processing/invoices", headers=headers, json={}).status_code == 403
        assert client.post("/api/v1/invoice-processing/invoices/not-an-id/workflow", headers=headers, json={
            "action": "submit", "action_date": "2026-01-01", "remarks": "",
        }).status_code == 403
        assert client.post("/api/v1/invoice-processing/export-audit", headers=headers, json={
            "module": "idvs", "format": "csv", "record_count": 0, "detail": "",
        }).status_code == 403
        assert client.post("/api/v1/invoice-processing/invoices/bulk-delete", headers=headers, json={"ids": ["not-an-id"]}).status_code == 403


def test_idvs_day_count_digital_approval_categories_and_shared_signers():
    with TestClient(app) as client:
        headers = login(client)
        vendor, order, block, rig, well = create_commercial_scope(client, headers)
        location, category, term = create_configuration(client, headers, vendor, block)
        people = create_approval_categories(client, headers)
        # Creator memberships default each stage to the owner; any role may be changed to another eligible workspace user.
        owner = workspace_owner(client, headers)
        assert owner["organization_slug"] == "north"
        owner_id = owner["id"]
        configuration = client.get("/api/v1/invoice-processing/configuration", headers=headers)
        assert configuration.status_code == 200, configuration.text
        assert {
            category.signoff_role: [member.user_id for member in category.members]
            for category in map(InvoiceApprovalCategoryOut.model_validate, configuration.json()["approval_categories"])
        } == {role: [owner_id] for role in DIGITAL_PERMISSIONS}
        duplicate = client.put(f"{APPROVAL_CATEGORY_BASE}/prepared", headers=headers, json={"members": [{
            "user_id": owner_id, "designation": "Cost Engineer", "is_active": True,
        }, {"user_id": owner_id, "designation": "Duplicate", "is_active": True}]})
        assert duplicate.status_code == 422, duplicate.text
        assert client.put(f"{APPROVAL_CATEGORY_BASE}/not-a-role", headers=headers, json={"members": []}).status_code == 404
        south = login(client, "south")
        south_owner = workspace_owner(client, south)
        assert south_owner["organization_slug"] == "south" and south_owner["id"] != owner_id
        cross_tenant = client.put(f"{APPROVAL_CATEGORY_BASE}/checked", headers=south, json={"members": [{
            "user_id": owner_id, "designation": "Outside workspace", "is_active": True,
        }]})
        assert cross_tenant.status_code == 422, cross_tenant.text
        reference = client.get("/api/v1/invoice-processing/reference", headers=headers)
        assert reference.status_code == 200, reference.text
        assert {
            category.signoff_role: [(member.user_id, member.full_name) for member in category.members]
            for category in map(InvoiceApprovalCategoryOut.model_validate, reference.json()["approval_categories"])
        } == {role: [(owner_id, "Test Owner")] for role in DIGITAL_PERMISSIONS}

        # Days are ignored (stored as 1) while the IDVS day count is off, so totals keep the qty × price pattern.
        payload = invoice_payload(vendor, order, block, rig, well, location, category, term)
        payload["lines"] = [{
            "description": "Packers", "invoice_quantity": "2", "invoice_days": "5", "invoice_unit_price": "100",
            "verified_quantity": "2", "verified_days": "3", "verified_unit_price": "90", "remarks": "",
        }]
        payload["approvals"] = all_approvals(people)
        created = client.post("/api/v1/invoice-processing/invoices", headers=headers, json=payload)
        assert created.status_code == 201, created.text
        row = created.json()
        InvoiceDetailOut.model_validate(row)
        invoice_url = f"/api/v1/invoice-processing/invoices/{row['id']}"
        assert row["day_count_enabled"] is False
        line = row["lines"][0]
        assert Decimal(line["invoice_days"]) == Decimal("1") and Decimal(line["verified_days"]) == Decimal("1")
        assert Decimal(row["invoice_subtotal"]) == Decimal("200") and Decimal(row["verified_subtotal"]) == Decimal("180")
        signatures = {item["role"]: item for item in row["signatures"]}
        assert signatures["prepared"]["name"] == "Test Owner" and signatures["prepared"]["designation"] == "Cost Engineer"
        assert signatures["approved"]["user_id"] == people["approved"]["user_id"]
        assert signatures["prepared"]["status"] == "pending"
        # Shared users are valid, but every sign-off remains unsigned until its own action.
        assert {item["role"]: item["user_id"] for item in row["approval_assignments"]} == dict.fromkeys(DIGITAL_PERMISSIONS, owner_id)
        assert all(item["status"] == "pending" and item["signed_at"] is None for item in row["signatures"])
        other = create_workspace_user("north", "prepare-only-member@example.com", "Other Preparer", [
            DIGITAL_PERMISSIONS["prepared"], DIGITAL_PERMISSIONS["checked"],
        ])
        prepared_category = client.put(f"{APPROVAL_CATEGORY_BASE}/prepared", headers=headers, json={"members": [
            {"user_id": owner_id, "designation": "Cost Engineer"}, {"user_id": other},
        ]})
        assert prepared_category.status_code == 200, prepared_category.text
        wrong_role = {**payload, "expected_revision": row["revision"], "approvals": [
            {"role": "checked", "user_id": other},
        ]}
        wrong_role_response = client.put(invoice_url, headers=headers, json=wrong_role)
        assert wrong_role_response.status_code == 422, wrong_role_response.text
        assert "not configured under Checked By" in wrong_role_response.json()["detail"]
        repeated = {**payload, "expected_revision": row["revision"], "approvals": [
            {"role": "prepared", "user_id": owner_id}, {"role": "prepared", "user_id": other},
        ]}
        duplicate_assignment = client.put(invoice_url, headers=headers, json=repeated)
        assert duplicate_assignment.status_code == 422, duplicate_assignment.text
        assert "Each sign-off role can be assigned only once" in duplicate_assignment.text

        # With the day count on, total = qty × days × unit price on both sides.
        payload.update({"day_count_enabled": True, "expected_revision": row["revision"]})
        payload["lines"][0].update({"invoice_days": "3", "verified_days": "2"})
        updated = client.put(f"/api/v1/invoice-processing/invoices/{row['id']}", headers=headers, json=payload)
        assert updated.status_code == 200, updated.text
        row = updated.json()
        assert row["day_count_enabled"] is True and row["revision"] == 1
        line = row["lines"][0]
        assert Decimal(line["invoice_total"]) == Decimal("600") and Decimal(line["verified_total"]) == Decimal("360")
        assert Decimal(row["invoice_subtotal"]) == Decimal("600") and Decimal(row["verified_subtotal"]) == Decimal("360")
        assert Decimal(line["difference_amount"]) == Decimal("240")

        # Verified days default to invoice days when omitted; zero invoice days is rejected.
        payload["lines"][0].pop("verified_days")
        defaulted = client.put(f"/api/v1/invoice-processing/invoices/{row['id']}", headers=headers, json={**payload, "expected_revision": row["revision"]})
        assert defaulted.status_code == 200, defaulted.text
        assert Decimal(defaulted.json()["lines"][0]["verified_days"]) == Decimal("3")
        payload["lines"][0]["invoice_days"] = "0"
        assert client.put(f"/api/v1/invoice-processing/invoices/{row['id']}", headers=headers, json={**payload, "expected_revision": row["revision"] + 1}).status_code == 422
        payload["lines"][0]["invoice_days"] = "3"

        # An incomplete assignment list can be saved as a draft, but it cannot be submitted.
        current = invoice_detail(defaulted, row["id"])
        for omitted_role, expected_code, message in (
            ("prepared", 403, "Only the assigned Prepared By user"),
            ("checked", 422, "Assign Checked By"),
        ):
            saved = client.put(invoice_url, headers=headers, json={
                **payload, "expected_revision": current["revision"],
                "approvals": [item for item in all_approvals(people) if item["role"] != omitted_role],
            })
            current = invoice_detail(saved, row["id"])
            blocked = client.post(f"{invoice_url}/approval", headers=headers, json={
                "action": "submit", "expected_revision": current["revision"], "remarks": "Incomplete chain",
            })
            assert blocked.status_code == expected_code, blocked.text
            assert message in blocked.json()["detail"]
            unchanged = invoice_detail(client.get(invoice_url, headers=headers), row["id"])
            assert unchanged["approval_status"] == "draft" and unchanged["approval_events"] == []
            assert unchanged["revision"] == current["revision"]
        saved = client.put(invoice_url, headers=headers, json={**payload, "expected_revision": current["revision"]})
        current = invoice_detail(saved, row["id"])
        submitted = client.post(f"{invoice_url}/approval", headers=headers, json={
            "action": "submit", "expected_revision": current["revision"], "remarks": "Complete chain",
        })
        current = invoice_detail(submitted, row["id"])
        assert current["approval_status"] == "pending_check"
        assert [item["status"] for item in current["signatures"]] == ["signed", "pending", "pending", "pending"]
        assert current["signatures"][0]["signed_at"] is not None
        for expected in ("pending_verification", "pending_approval", "approved"):
            response = client.post(f"{invoice_url}/approval", headers=headers, json={
                "action": "approve", "expected_revision": current["revision"], "remarks": expected,
            })
            current = invoice_detail(response, row["id"])
            assert current["approval_status"] == expected
        assert all(item["status"] == "signed" for item in current["signatures"])
        assert [event["action"] for event in current["approval_events"]] == ["submitted", "checked", "verified", "approved"]
        assert {event["actor_name"] for event in current["approval_events"]} == {"Test Owner"}
        assert [item["name"] for item in current["signatures"]] == ["Test Owner"] * 4

        # Return reaches the preparer; resubmission starts at checking and preserves the old cycle.
        denied_reopen = client.post(f"/api/v1/invoice-processing/invoices/{row['id']}/approval", headers=login(client, "south"), json={
            "action": "reopen", "expected_revision": current["revision"], "remarks": "Wrong workspace",
        })
        assert denied_reopen.status_code == 404, denied_reopen.text
        returned = client.post(f"/api/v1/invoice-processing/invoices/{row['id']}/approval", headers=headers, json={
            "action": "reopen", "expected_revision": current["revision"], "remarks": "Correct source detail",
        })
        assert returned.status_code == 200, returned.text
        current = returned.json()
        assert current["approval_status"] == "returned" and current["can_submit_approval"] is True
        resubmitted = client.post(f"/api/v1/invoice-processing/invoices/{row['id']}/approval", headers=headers, json={
            "action": "submit", "expected_revision": current["revision"], "remarks": "Resubmitted",
        })
        assert resubmitted.status_code == 200, resubmitted.text
        current = resubmitted.json()
        assert current["approval_status"] == "pending_check" and current["approval_cycle"] == 2
        assert [item["status"] for item in current["signatures"]] == ["signed", "pending", "pending", "pending"]
        assert [event["action"] for event in current["approval_events"]] == [
            "submitted", "checked", "verified", "approved", "reopened", "submitted",
        ]
        stale_action = client.post(f"/api/v1/invoice-processing/invoices/{row['id']}/approval", headers=headers, json={
            "action": "approve", "expected_revision": current["revision"] - 1, "remarks": "Stale",
        })
        assert stale_action.status_code == 409, stale_action.text
        empty_return = client.post(f"{invoice_url}/approval", headers=headers, json={
            "action": "return", "expected_revision": current["revision"], "remarks": "  ",
        })
        assert empty_return.status_code == 422, empty_return.text
        returned_stage = client.post(f"{invoice_url}/approval", headers=headers, json={
            "action": "return", "expected_revision": current["revision"], "remarks": "Check the rate",
        })
        current = invoice_detail(returned_stage, row["id"])
        assert current["approval_status"] == "returned" and current["current_approval_role"] == "prepared"
        assert current["approval_events"][-1]["remarks"] == "Check the rate"
        repeated_return = client.post(f"{invoice_url}/approval", headers=headers, json={
            "action": "return", "expected_revision": current["revision"], "remarks": "Already returned",
        })
        assert repeated_return.status_code == 409, repeated_return.text

        # Configuring an inactive membership prevents new assignments without changing the stored ones.
        inactivated = client.put(f"{APPROVAL_CATEGORY_BASE}/approved", headers=headers, json={"members": [{
            "user_id": owner_id, "designation": people["approved"]["designation"], "is_active": False,
        }]})
        assert inactivated.status_code == 200, inactivated.text
        denied = client.post("/api/v1/invoice-processing/invoices", headers=headers, json={**payload, "invoice_number": "INV-INACTIVE"})
        assert denied.status_code == 422, denied.text
        assert "not configured under Approved By" in denied.json()["detail"]
        stored = invoice_detail(client.get(invoice_url, headers=headers), row["id"])
        assert stored["revision"] == current["revision"] and stored["signatures"] == current["signatures"]
        assert stored["signatures"][-1]["name"] == "Test Owner"
        assert stored["signatures"][-1]["status"] == "pending"
        with SessionLocal() as db:
            audited = {(entry.action, entry.entity_type) for entry in db.query(AuditLog).all()}
            assert {("approval_submit", "invoice_idvs"), ("approval_checked", "invoice_idvs"),
                    ("approval_verified", "invoice_idvs"), ("approval_approved", "invoice_idvs")}.issubset(audited)


def test_digital_approval_roles_access_reassignment_and_return():
    with TestClient(app) as client:
        headers = login(client)
        vendor, order, block, rig, well = create_commercial_scope(client, headers)
        location, category, term = create_configuration(client, headers, vendor, block)
        role_users = {}
        for role, permission in DIGITAL_PERMISSIONS.items():
            role_users[role] = create_workspace_user("north", f"{role}@example.com", f"{role.title()} User", [permission])
        people = create_approval_categories(client, headers, role_users=role_users)
        role_headers = {role: login_workspace_user(client, "north", f"{role}@example.com") for role in DIGITAL_PERMISSIONS}
        payload = invoice_payload(vendor, order, block, rig, well, location, category, term)
        payload["approvals"] = all_approvals(people)
        created = client.post("/api/v1/invoice-processing/invoices", headers=role_headers["prepared"], json=payload)
        assert created.status_code == 403, created.text
        created = client.post("/api/v1/invoice-processing/invoices", headers=headers, json=payload)
        assert created.status_code == 201, created.text
        invoice_id, invoice_url = created.json()["id"], f"/api/v1/invoice-processing/invoices/{created.json()['id']}"
        assert created.json()["approval_status"] == "draft"
        for auth in role_headers.values():
            assert client.get(invoice_url, headers=auth).status_code == 200
            assert client.get("/api/v1/invoice-processing/invoices", headers=auth).status_code == 403
            assert client.get("/api/v1/invoice-processing/dashboard", headers=auth).status_code == 403
        assert client.get(invoice_url, headers=login_workspace_user(client, "south", "owner@example.com")).status_code == 404

        submitted = client.post(f"{invoice_url}/approval", headers=role_headers["prepared"], json={
            "action": "submit", "expected_revision": 0, "remarks": "Ready for checking",
        })
        current = invoice_detail(submitted, invoice_id)
        assert current["approval_status"] == "pending_check" and current["revision"] == 1
        pending = approval_queue(client, role_headers["checked"])
        assert [(item.invoice_id, item.assignment_role, item.current_role, item.is_current) for item in pending] == [
            (invoice_id, "checked", "checked", True),
        ]
        assert approval_queue(client, role_headers["verified"]) == []
        assert client.get("/api/v1/invoice-processing/approvals?scope=invalid", headers=role_headers["checked"]).status_code == 422
        assert client.post(f"{invoice_url}/approval", headers=role_headers["prepared"], json={
            "action": "approve", "expected_revision": current["revision"], "remarks": "Wrong stage",
        }).status_code == 403
        assert client.post(f"{invoice_url}/workflow", headers=role_headers["checked"], json={
            "action": "submit", "action_date": "2026-01-04", "remarks": "Stage grant is not a milestone grant",
        }).status_code == 403

        attachment = client.post(f"{invoice_url}/attachments", headers=headers, files={
            "files": ("evidence.pdf", b"%PDF-1.4 evidence", "application/pdf"),
        })
        assert attachment.status_code == 201, attachment.text
        document_url = f"/api/v1/invoice-processing/attachments/{attachment.json()[0]['id']}/content"
        assert client.get(document_url, headers=role_headers["checked"]).status_code == 200
        assert client.get(document_url, headers=role_headers["verified"]).status_code == 200
        assert client.post(f"{invoice_url}/attachments", headers=role_headers["checked"], files={
            "files": ("denied.pdf", b"%PDF-1.4", "application/pdf"),
        }).status_code == 403

        replacement = create_workspace_user("north", "replacement@example.com", "Replacement Checker", ["invoice-processing:check"])
        people["checked"] = client.put(f"{APPROVAL_CATEGORY_BASE}/checked", headers=headers, json={"members": [{
            "user_id": replacement, "designation": "Senior Cost Analyst", "is_active": True,
        }]}).json()["members"][0]
        checked = client.post(f"{invoice_url}/approval", headers=role_headers["checked"], json={
            "action": "approve", "expected_revision": current["revision"], "remarks": "Checked",
        })
        assert checked.status_code == 200, checked.text
        current = checked.json()
        assert current["approval_status"] == "pending_verification"
        replaced = client.post(f"{invoice_url}/approval", headers=role_headers["prepared"], json={
            "action": "reassign", "role": "checked", "user_id": replacement,
            "designation": "Senior Cost Analyst", "expected_revision": current["revision"], "remarks": "Coverage change",
        })
        assert replaced.status_code == 409, replaced.text
        assert client.post(f"{invoice_url}/approval", headers=role_headers["checked"], json={
            "action": "reassign", "role": "verified", "user_id": role_users["verified"],
            "expected_revision": current["revision"],
        }).status_code == 403

        verified = client.post(f"{invoice_url}/approval", headers=role_headers["verified"], json={
            "action": "approve", "expected_revision": current["revision"], "remarks": "Verified",
        })
        assert verified.status_code == 200, verified.text
        current = verified.json()
        assert current["approval_status"] == "pending_approval"
        new_approver = create_workspace_user("north", "new-approver@example.com", "New Approver", ["invoice-processing:approve-approval"])
        people["approved"] = client.put(f"{APPROVAL_CATEGORY_BASE}/approved", headers=headers, json={"members": [{
            "user_id": new_approver, "designation": "Country Manager", "is_active": True,
        }]}).json()["members"][0]
        replaced = client.post(f"{invoice_url}/approval", headers=role_headers["prepared"], json={
            "action": "reassign", "role": "approved", "user_id": new_approver,
            "designation": "Country Manager", "expected_revision": current["revision"], "remarks": "Approver on leave",
        })
        previous_revision = current["revision"]
        current = invoice_detail(replaced, invoice_id)
        assert current["approval_status"] == "pending_approval" and current["revision"] == previous_revision + 1
        assert [item["status"] for item in current["signatures"]] == ["signed", "signed", "signed", "pending"]
        assert current["signatures"][-1]["name"] == "New Approver"
        assert current["approval_events"][-1]["action"] == "reassigned"
        assert current["can_reassign_approval"] is True
        assert client.get(invoice_url, headers=role_headers["approved"]).status_code == 403
        assert approval_queue(client, role_headers["approved"]) == []
        new_approver_headers = login_workspace_user(client, "north", "new-approver@example.com")
        assert [(item.invoice_id, item.assignment_role) for item in approval_queue(client, new_approver_headers)] == [
            (invoice_id, "approved"),
        ]
        completed = client.post(f"{invoice_url}/approval", headers=new_approver_headers, json={
            "action": "approve", "expected_revision": current["revision"], "remarks": "Approved",
        })
        current = invoice_detail(completed, invoice_id)
        assert current["approval_status"] == "approved" and current["approval_completed_at"]
        approval_time = next(item.acted_at for item in InvoiceDetailOut.model_validate(current).approval_assignments
                             if item.role == "approved")
        assert approval_time is not None and approval_time.utcoffset() is not None
        assert [(item.invoice_id, item.assignment_role, item.assignment_status, item.acted_at)
                for item in approval_queue(client, new_approver_headers, "completed")] == [
            (invoice_id, "approved", "signed", approval_time),
        ]
        assert approval_queue(client, new_approver_headers) == []

        # Milestones are independent and still require their own capability plus digital approval.
        assert client.post(f"{invoice_url}/workflow", headers=role_headers["approved"], json={
            "action": "submit", "action_date": "2026-01-04", "remarks": "No milestone grant",
        }).status_code == 403
        moved = client.post(f"{invoice_url}/workflow", headers=headers, json={
            "action": "submit", "action_date": "2026-01-04", "remarks": "Submit",
        })
        assert moved.status_code == 200, moved.text
        assert moved.json()["status"] == "submitted"


def test_import_day_columns_and_approval_refresh_keep_selections():
    with TestClient(app) as client:
        headers = login(client)
        vendor, order, block, rig, well = create_commercial_scope(client, headers)
        create_configuration(client, headers, vendor, block)
        people = create_approval_categories(client, headers)
        base = {
            "idvs_number": "IDVS-DAYS-01", "idvs_date": "2026-03-03", "invoice_received_date": "2026-03-03",
            "vendor_code": "VEND-01", "order_number": "PO-001", "invoice_number": "INV-DAYS",
            "invoice_date": "2026-03-01", "block_code": "OML-01", "rig_code": "RIG-01", "well_code": "WELL-01",
            "location": "Port Harcourt", "description_category": "Completion Services",
            "service_description": "Rental tools", "detailed_description": "", "concerned_person": "",
            "field_name": "", "phase": "Drilling", "service_from": "", "service_to": "", "currency_code": "USD",
            "payment_term_code": "30-60-40", "payment_tenure_days": "", "disallowed_amount": 0,
            "advance_amount": 0, "line_remarks": "", "remarks": "", "invoice_days": "", "verified_days": "",
        }
        rows = [
            {**base, "description": "Rig rental", "invoice_quantity": 2, "invoice_days": 3, "invoice_unit_price": 100,
             "verified_quantity": 2, "verified_days": 2, "verified_unit_price": 90},
            {**base, "description": "Crew hire", "invoice_quantity": 1, "invoice_unit_price": 50,
             "verified_quantity": 1, "verified_unit_price": 50},
        ]
        imported = client.post("/api/v1/invoice-processing/import", headers=headers, json={"rows": rows})
        assert imported.status_code == 200, imported.text
        assert imported.json()["success"] is True, imported.text
        invoice_id = client.get("/api/v1/invoice-processing/invoices", headers=headers).json()[0]["id"]
        detail = client.get(f"/api/v1/invoice-processing/invoices/{invoice_id}", headers=headers).json()
        assert detail["day_count_enabled"] is True
        lines = sorted(detail["lines"], key=lambda item: item["sort_order"])
        assert Decimal(lines[0]["invoice_total"]) == Decimal("600") and Decimal(lines[0]["verified_total"]) == Decimal("360")
        assert Decimal(lines[1]["invoice_days"]) == Decimal("1") and Decimal(lines[1]["verified_days"]) == Decimal("1")
        assert Decimal(detail["invoice_subtotal"]) == Decimal("650") and Decimal(detail["verified_subtotal"]) == Decimal("410")

        # Digital assignments are set on the IDVS; a spreadsheet refresh (approvals omitted) must keep them.
        signed = client.put(f"/api/v1/invoice-processing/invoices/{invoice_id}", headers=headers, json={
            **{key: detail[key] for key in ("idvs_date", "invoice_number", "invoice_date", "invoice_received_date", "vendor_id",
                                             "location_id", "field_name", "phase", "service_description", "currency_code")},
            "expected_revision": detail["revision"], "idvs_number": detail["idvs_number"],
            "description_category_id": detail["description_category_id"], "detailed_description": "",
            "concerned_person": "", "remarks": "", "disallowed_amount": "0", "advance_amount": "0",
            "order_id": detail["order_id"], "block_id": detail["block_id"], "rig_id": detail["rig_id"],
            "well_id": detail["well_id"], "payment_term_id": detail["payment_term_id"], "payment_tenure_days": None,
            "lines": [{"description": "Rig rental", "invoice_quantity": "2", "invoice_days": "3", "invoice_unit_price": "100",
                       "verified_quantity": "2", "verified_days": "2", "verified_unit_price": "90", "remarks": ""}],
            "approvals": all_approvals(people),
        })
        assert signed.status_code == 200, signed.text
        assert len(signed.json()["signatures"]) == 4

        refreshed = client.post("/api/v1/invoice-processing/import", headers=headers, json={"rows": [
            {**base, "description": "Rig rental", "invoice_quantity": 2, "invoice_unit_price": 100,
             "verified_quantity": 2, "verified_unit_price": 100},
        ]})
        assert refreshed.status_code == 200 and refreshed.json()["success"] is True, refreshed.text
        after = client.get(f"/api/v1/invoice-processing/invoices/{invoice_id}", headers=headers).json()
        assert after["day_count_enabled"] is False and len(after["lines"]) == 1
        assert Decimal(after["invoice_subtotal"]) == Decimal("200")
        assert {item["role"] for item in after["signatures"]} == {"prepared", "checked", "verified", "approved"}


def test_register_only_taxes_and_net_payable_amount():
    """A tax may be printed on the IDVS, recorded on the register, both, or neither."""
    with TestClient(app) as client:
        headers = login(client)
        vendor, order, block, rig, well = create_commercial_scope(client, headers)
        location, category, term = create_configuration(client, headers, vendor, block)

        # Withholdings and levies that are deducted from the payable are often kept
        # off the printed IDVS but still recorded in the register.
        levy = client.post("/api/v1/invoice-processing/config/taxes", headers=headers, json={
            "tax_code": "LEVY", "tax_name": "NCDMB Levy", "rate_percent": "1", "direction": "deduction",
            "is_report_visible": False, "is_net_payable": True,
            "is_common": True, "description": "", "is_active": True, "vendor_ids": [],
        })
        assert levy.status_code == 201, levy.text
        assert levy.json()["is_report_visible"] is False and levy.json()["is_net_payable"] is True

        # A reference-only tax is stored on the IDVS but changes no amount anywhere.
        memo = client.post("/api/v1/invoice-processing/config/taxes", headers=headers, json={
            "tax_code": "MEMO", "tax_name": "Reference only", "rate_percent": "2", "direction": "addition",
            "is_report_visible": False, "is_net_payable": False,
            "is_common": True, "description": "", "is_active": True, "vendor_ids": [],
        })
        assert memo.status_code == 201, memo.text

        payload = invoice_payload(vendor, order, block, rig, well, location, category, term)
        # VAT 7.5% common (report + register), WHT 5% vendor-linked (report + register),
        # the 1% register-only levy and the 2% reference-only tax.
        created = client.post("/api/v1/invoice-processing/invoices", headers=headers, json=payload)
        assert created.status_code == 201, created.text
        row = created.json()
        taxes = {tax["tax_code"] if "tax_code" in tax else tax["tax_name"]: tax for tax in row["taxes"]}
        assert len(row["taxes"]) == 4
        assert taxes["VAT"]["is_report_visible"] is True and taxes["VAT"]["is_net_payable"] is True
        assert taxes["NCDMB Levy"]["is_report_visible"] is False and taxes["NCDMB Levy"]["is_net_payable"] is True
        assert taxes["Reference only"]["is_report_visible"] is False and taxes["Reference only"]["is_net_payable"] is False

        # IDVS report totals keep only the report-visible taxes: 180 + 13.5 - 9 = 184.5.
        assert Decimal(row["invoice_subtotal"]) == Decimal("200")
        assert Decimal(row["verified_subtotal"]) == Decimal("180")
        assert Decimal(row["verified_tax_total"]) == Decimal("4.5")
        assert Decimal(row["invoice_total"]) == Decimal("205")
        assert Decimal(row["verified_total"]) == Decimal("184.5")
        assert Decimal(row["adjusted_verified_amount"]) == Decimal("170")
        # The register adds the register-only levy (1% deducted) but not the reference-only tax.
        assert Decimal(row["net_payable_amount"]) == Decimal("168.2")
        # Payment splits follow the IDVS report amount, not the register amount.
        splits = {split["currency_code"]: split for split in row["payment_splits"]}
        assert Decimal(splits["USD"]["amount"]) == Decimal("102")
        assert Decimal(splits["NGN"]["amount"]) == Decimal("108800")

        # A manual tax line that overrides the configuration switches is stored as sent.
        manual = {**payload, "expected_revision": row["revision"], "invoice_number": "INV-MANUAL"}
        manual["taxes"] = [{
            "tax_configuration_id": None, "tax_name": "Manual levy", "rate_percent": "1",
            "direction": "deduction", "is_report_visible": False, "is_net_payable": True,
        }]
        manual_row = client.post("/api/v1/invoice-processing/invoices", headers=headers, json=manual)
        assert manual_row.status_code == 201, manual_row.text
        manual_row = manual_row.json()
        assert manual_row["taxes"][0]["is_report_visible"] is False
        assert Decimal(manual_row["verified_total"]) == Decimal("180")
        assert Decimal(manual_row["adjusted_verified_amount"]) == Decimal("165.5")
        assert Decimal(manual_row["net_payable_amount"]) == Decimal("163.7")

        # Making the levy report-visible re-enters the report total on the next save.
        patched = client.patch(f"/api/v1/invoice-processing/config/taxes/{levy.json()['id']}", headers=headers, json={
            "tax_code": "LEVY", "tax_name": "NCDMB Levy", "rate_percent": "1", "direction": "deduction",
            "is_report_visible": True, "is_net_payable": True,
            "is_common": True, "description": "", "is_active": True, "vendor_ids": [],
        })
        assert patched.status_code == 200, patched.text
        refreshed = client.put(f"/api/v1/invoice-processing/invoices/{row['id']}", headers=headers, json={
            **payload, "expected_revision": row["revision"],
        })
        assert refreshed.status_code == 200, refreshed.text
        refreshed = refreshed.json()
        # Now the deduction is printed too: 180 + 13.5 - 9 - 1.8 = 182.7 verified.
        assert Decimal(refreshed["verified_total"]) == Decimal("182.7")
        assert Decimal(refreshed["adjusted_verified_amount"]) == Decimal("168.2")
        assert Decimal(refreshed["net_payable_amount"]) == Decimal("168.2")

        # The dashboard keeps both register amounts per currency.
        dashboard = client.get("/api/v1/invoice-processing/dashboard", headers=headers).json()
        totals = dashboard["currency_totals"][0]
        assert Decimal(totals["adjusted_verified_amount"]) == Decimal("333.7")
        assert Decimal(totals["net_payable_amount"]) == Decimal("331.9")
        assert all("net_payable_amount" in ageing for ageing in dashboard["ageing_rows"])


def test_signature_space_is_saved_and_validated():
    with TestClient(app) as client:
        headers = login(client)
        vendor, order, block, rig, well = create_commercial_scope(client, headers)
        location, category, term = create_configuration(client, headers, vendor, block)
        payload = invoice_payload(vendor, order, block, rig, well, location, category, term)

        # The default leaves a 15 mm signing gap between the role row and the names.
        created = client.post("/api/v1/invoice-processing/invoices", headers=headers, json=payload)
        assert created.status_code == 201, created.text
        row = created.json()
        assert row["signature_space_mm"] == 15

        for value, expected in ((25, 200), (0, 200), (61, 422), (-1, 422)):
            response = client.put(f"/api/v1/invoice-processing/invoices/{row['id']}", headers=headers, json={
                **payload, "expected_revision": row["revision"], "signature_space_mm": value,
            })
            assert response.status_code == expected, (value, response.text)
            if expected == 200:
                row = response.json()
                assert row["signature_space_mm"] == value

        # A spreadsheet refresh that omits the field keeps the stored signing space.
        refreshed = client.post("/api/v1/invoice-processing/import", headers=headers, json={"rows": [{
            "idvs_number": row["idvs_number"], "idvs_date": "2026-01-03", "invoice_received_date": "2026-01-03",
            "vendor_code": "VEND-01", "order_number": "PO-001", "invoice_number": "INV-001",
            "invoice_date": "2026-01-01", "block_code": "OML-01", "rig_code": "RIG-01", "well_code": "WELL-01",
            "location": "Port Harcourt", "description_category": "Completion Services",
            "service_description": "Completion equipment", "currency_code": "USD", "payment_term_code": "30-60-40",
            "description": "Packers", "invoice_quantity": 2, "invoice_unit_price": 100,
            "verified_quantity": 2, "verified_unit_price": 90,
        }]})
        assert refreshed.status_code == 200 and refreshed.json()["success"] is True, refreshed.text
        after = client.get(f"/api/v1/invoice-processing/invoices/{row['id']}", headers=headers).json()
        assert after["signature_space_mm"] == 0

def test_bulk_configuration_is_atomic_and_tenant_scoped():
    with TestClient(app) as client:
        north, south = login(client), login(client, 'south')
        for kind in ('locations', 'categories', 'descriptions'):
            rows = [{"name": "Alpha", "description": "Reusable text"},
                    {"name": "Beta", "description": "Second", "is_active": False}]
            result = client.post(f'/api/v1/invoice-processing/config/{kind}/import', headers=north, json={"rows": rows})
            assert result.status_code == 200, result.text
            assert result.json()['affected_count'] == 2
            with SessionLocal() as db:
                audit_count = db.query(AuditLog).count()
            invalid = client.post(f'/api/v1/invoice-processing/config/{kind}/import', headers=north,
                                  json={"rows": [{**rows[0], "name": "New entry"}, rows[0]]})
            assert invalid.status_code == 409, invalid.text
            assert 'Row 3' in invalid.json()['detail']
            with SessionLocal() as db:
                assert db.query(AuditLog).count() == audit_count
            config = client.get('/api/v1/invoice-processing/configuration', headers=north).json()
            assert [item['name'] for item in config[kind]] == ['Alpha', 'Beta']
            refs = client.get('/api/v1/invoice-processing/reference', headers=north).json()
            assert [item['name'] for item in refs[kind]] == ['Alpha']
            assert client.get('/api/v1/invoice-processing/configuration', headers=south).json()[kind] == []
        assert client.post('/api/v1/invoice-processing/config/locations/import', json={"rows": [{"name": "Denied"}]}).status_code == 401
        with SessionLocal() as db:
            org = db.query(Organization).filter_by(slug='north').one()
            permission = db.query(Permission).filter_by(organization_id=org.id, key='invoice-processing:read').one()
            role = Role(organization_id=org.id, name='Invoice reader', permissions=[permission])
            db.add(User(organization_id=org.id, email='reader@example.com', full_name='Reader', password_hash=hash_password('reader-password-123'), roles=[role]))
            db.commit()
        auth = client.post('/api/v1/auth/login', json={"organization": "north", "email": "reader@example.com", "password": "reader-password-123"}).json()
        denied = client.post('/api/v1/invoice-processing/config/locations/import', headers={"Authorization": f"Bearer {auth['access_token']}"}, json={"rows": [{"name": "Denied"}]})
        assert denied.status_code == 403


def test_invoice_classification_filters_and_digital_assignment_snapshots():
    with TestClient(app) as client:
        north, south = login(client), login(client, 'south')
        vendor, order, block, rig, well = create_commercial_scope(client, north)
        location, category, term = create_configuration(client, north, vendor, block)
        payload = invoice_payload(vendor, order, block, rig, well, location, category, term)
        people = create_approval_categories(client, north, designations={"prepared": "Cost Engineer", "checked": "", "verified": "", "approved": ""})
        payload.update(block_category='jv', approvals=all_approvals(people))
        created = client.post('/api/v1/invoice-processing/invoices', headers=north, json=payload)
        assert created.status_code == 201, created.text
        invoice = created.json()
        assert invoice['block_category'] == 'jv'
        assert invoice['signatures'][0]['designation'] == 'Cost Engineer'
        for classification, expected in [('jv', 1), ('own', 0), ('common', 0), ('unclassified', 0)]:
            result = client.get(f'/api/v1/invoice-processing/invoices?block_category={classification}', headers=north)
            assert result.status_code == 200
            assert len(result.json()) == expected
        assert client.get('/api/v1/invoice-processing/invoices?block_category=jv', headers=south).json() == []
        assert client.get('/api/v1/invoice-processing/invoices?block_category=invalid', headers=north).status_code == 422
        url = f"/api/v1/invoice-processing/invoices/{invoice['id']}"
        owner_id = people['prepared']['user_id']
        # The category's current designation is not the saved assignment override.
        configured = client.put(f"{APPROVAL_CATEGORY_BASE}/prepared", headers=north, json={"members": [{
            "user_id": owner_id, "designation": "Senior Engineer", "is_active": True,
        }]})
        assert configured.status_code == 200, configured.text
        category_update = InvoiceApprovalCategoryOut.model_validate(configured.json())
        assert category_update.signoff_role == 'prepared'
        assert [(member.user_id, member.designation) for member in category_update.members] == [(owner_id, 'Senior Engineer')]
        old = invoice_detail(client.get(url, headers=north), invoice['id'])
        assert old['revision'] == invoice['revision']
        assert {item['role']: item['designation'] for item in old['signatures']}['prepared'] == 'Cost Engineer'
        updated = invoice_detail(client.put(url, headers=north, json={
            **payload, 'expected_revision': old['revision'], 'block_category': 'own',
        }), invoice['id'])
        assert updated['block_category'] == 'own' and updated['revision'] == old['revision'] + 1
        assert {item['role']: item['designation'] for item in updated['signatures']}['prepared'] == 'Cost Engineer'
        signed = complete_digital_approval(client, north, invoice['id'])
        signed_preparer = {item['role']: item for item in signed['signatures']}['prepared']
        assert (signed_preparer['user_id'], signed_preparer['name'], signed_preparer['designation']) == (
            owner_id, 'Test Owner', 'Cost Engineer',
        )
        assert signed_preparer['status'] == 'signed' and signed_preparer['signed_at'] is not None
        assert all(item.signed_at is not None and item.signed_at.utcoffset() is not None
                   for item in InvoiceDetailOut.model_validate(signed).signatures)

        # The account profile has a live name; job title lives on the stage category.
        with SessionLocal() as db:
            organization = db.query(Organization).filter_by(slug='north').one()
            profile = db.query(User).filter_by(id=owner_id, organization_id=organization.id).one()
            profile.full_name = 'Renamed Owner'
            db.commit()
        live_profile = workspace_owner(client, north)
        assert live_profile['id'] == owner_id and live_profile['full_name'] == 'Renamed Owner'
        stored = invoice_detail(client.get(url, headers=north), invoice['id'])
        assert stored['revision'] == signed['revision'] and stored['approval_status'] == 'approved'
        assert {item['role']: item for item in stored['signatures']}['prepared'] == signed_preparer
        assert stored['approval_events'] == signed['approval_events']

        people['prepared'] = configured.json()['members'][0]
        second = client.post('/api/v1/invoice-processing/invoices', headers=north, json={
            **payload, 'invoice_number': 'INV-SECOND', 'idvs_number': '', 'approvals': all_approvals(people),
        })
        assert second.status_code == 201, second.text
        second_detail = InvoiceDetailOut.model_validate(second.json())
        new_preparer = {item.role: item for item in second_detail.signatures}['prepared']
        assert (new_preparer.user_id, new_preparer.name, new_preparer.designation) == (
            owner_id, 'Renamed Owner', 'Senior Engineer',
        )
        assert new_preparer.status == 'pending' and new_preparer.signed_at is None
        dashboard = client.get('/api/v1/invoice-processing/dashboard', headers=north)
        assert dashboard.status_code == 200, dashboard.text
        assert dashboard.json()['own_block_count'] == dashboard.json()['jv_block_count'] == 1
        assert {row['block_category'] for row in dashboard.json()['block_rows']} == {'own', 'jv'}
        deleted = client.post('/api/v1/invoice-processing/invoices/bulk-delete', headers=north, json={"ids": [invoice['id']]})
        assert deleted.status_code == 200
        assert len(client.get('/api/v1/invoice-processing/invoices/deleted?block_category=own', headers=north).json()) == 1
        assert client.get('/api/v1/invoice-processing/invoices/deleted?block_category=jv', headers=north).json() == []
