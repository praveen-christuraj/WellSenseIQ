"""Backdated Records: datasets, the server-paged grid, the upload pipeline,
entity matching, exports, RBAC and Report Builder correlation.

The suite runs over a real SQLite schema with two workspaces so that every
"north" assertion also proves "south" cannot see the same thing.
"""

import json
import os
import tempfile
from datetime import datetime

_db_path = tempfile.mktemp(suffix=".sqlite3")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_db_path}"
os.environ["SECRET_KEY"] = "test-only-secret-do-not-deploy-12345"
os.environ.setdefault("BACKUP_DIRECTORY", tempfile.mkdtemp(prefix="wcp-backups-"))
os.environ.setdefault("BACKUP_SCHEDULER_ENABLED", "false")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.main import app
from app.models import (
    AuditLog,
    Block,
    Organization,
    Permission,
    Rig,
    Role,
    User,
    Well,
)
from app.services.report_catalog import build_catalog

PASSWORD = "correct-password-123"
CUSTOM_DATA_ACTIONS = (
    "read", "create", "update", "delete", "import", "export", "restore", "permanent-delete",
)
PERMISSIONS = [f"custom-data:{action}" for action in CUSTOM_DATA_ACTIONS]

BASE = "/api/v1/custom-data"

COLUMNS = [
    {"key": "well_name", "label": "Well", "data_type": "text", "required": True, "is_key": True},
    {"key": "spud_date", "label": "Spud Date", "data_type": "date"},
    {"key": "planned_days", "label": "Planned Days", "data_type": "number"},
    {"key": "remarks", "label": "Remarks", "data_type": "text"},
]


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        north = Organization(slug="north", name="North Energy")
        south = Organization(slug="south", name="South Energy")
        db.add_all([north, south])
        db.flush()
        # Permission rows are unique per (organization, key) and shared by every
        # role that grants them, so build them through one cache.
        permission_cache: dict[tuple[str, str], Permission] = {}

        def perm(organization_id: str, key: str) -> Permission:
            cached = permission_cache.get((organization_id, key))
            if cached is None:
                cached = Permission(organization_id=organization_id, key=key, description=key)
                permission_cache[(organization_id, key)] = cached
                db.add(cached)
            return cached

        owner_roles = {}
        for organization in (north, south):
            role = Role(
                organization_id=organization.id, name="Owner", is_owner=True,
                permissions=[perm(organization.id, key) for key in PERMISSIONS],
            )
            db.add(role)
            owner_roles[organization.id] = role
        db.flush()
        db.add(User(
            organization_id=north.id, email="owner@example.com", full_name="Test Owner",
            password_hash=hash_password(PASSWORD), roles=[owner_roles[north.id]],
        ))
        # A loader may import but never create or edit the library.
        loader_role = Role(
            organization_id=north.id, name="Loader",
            permissions=[perm(north.id, key) for key in
                         ("custom-data:read", "custom-data:import", "custom-data:export")],
        )
        db.add(User(
            organization_id=north.id, email="loader@example.com", full_name="Data Loader",
            password_hash=hash_password(PASSWORD), roles=[loader_role],
        ))
        # A report designer with no Backdated Records grant at all.
        designer_role = Role(
            organization_id=north.id, name="Designer",
            permissions=[perm(north.id, key) for key in (
                "report-builder:read", "report-builder:create", "report-builder:update",
                "report-builder:publish", "custom-reports:read", "rig-well:read",
            )],
        )
        db.add(User(
            organization_id=north.id, email="designer@example.com", full_name="Report Designer",
            password_hash=hash_password(PASSWORD), roles=[designer_role],
        ))
        # The south owner exists only to prove isolation.
        db.add(User(
            organization_id=south.id, email="south@example.com", full_name="South Owner",
            password_hash=hash_password(PASSWORD), roles=[owner_roles[south.id]],
        ))

        block = Block(organization_id=north.id, block_code="NB1", block_name="North Block")
        rig = Rig(organization_id=north.id, rig_code="NR1", rig_name="North Rig")
        south_block = Block(organization_id=south.id, block_code="SB1", block_name="South Block")
        south_rig = Rig(organization_id=south.id, rig_code="SR1", rig_name="South Rig")
        db.add_all([block, rig, south_block, south_rig])
        db.flush()
        db.add_all([
            Well(organization_id=north.id, rig_id=rig.id, block_id=block.id, well_code="W1",
                 well_name="Alpha", well_location="Onshore", objective="Appraisal", status="active"),
            Well(organization_id=north.id, rig_id=rig.id, block_id=block.id, well_code="W2",
                 well_name="Beta", well_location="Offshore", objective="Development", status="active"),
            Well(organization_id=north.id, rig_id=rig.id, block_id=block.id, well_code="W3",
                 well_name="Gamma", well_location="Onshore", objective="Exploration", status="active"),
            Well(organization_id=south.id, rig_id=south_rig.id, block_id=south_block.id,
                 well_code="SW1", well_name="Secret", well_location="South",
                 objective="Unknown", status="active"),
        ])
        db.commit()
    yield


def login(client: TestClient, email: str = "owner@example.com", organization: str = "north") -> dict:
    response = client.post("/api/v1/auth/login", json={
        "organization": organization, "email": email, "password": PASSWORD,
    })
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def make_dataset(client, headers, *, name="Well Summary 2016", columns=None, template=""):
    payload = {"name": name, "description": "Historical planned vs actual.", "columns": columns or []}
    if template:
        payload["template"] = template
        payload["columns"] = []
    response = client.post(f"{BASE}/datasets", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def csv_bytes(headers: list[str], rows: list[list]) -> bytes:
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def upload(client, headers, dataset_id, content: bytes, *, filename="history.csv", mode="append",
           mapping=None, error_policy="skip", date_order="dmy", commit=True,
           idempotency_key="", expected_schema_version=None,
           confirm_replace=False, expected_deletions=None):
    path = f"{BASE}/datasets/{dataset_id}/imports/{'commit' if commit else 'preview'}"
    data = {"date_order": date_order}
    if commit and mode == "replace" and not idempotency_key:
        review = upload(client, headers, dataset_id, content, filename=filename,
                        mapping=mapping, date_order=date_order, commit=False)
        if review.status_code == 200:
            idempotency_key = review.json()["replacement_token"]
            expected_schema_version = review.json()["schema_version"]
    if not commit:
        data["mapping"] = json.dumps(mapping or {})
    if commit:
        data.update({
            "mapping": json.dumps(mapping or {}),
            "mode": mode,
            "error_policy": error_policy,
            "idempotency_key": idempotency_key,
            "confirm_replace": "true" if confirm_replace else "false",
        })
        if expected_schema_version is not None:
            data["expected_schema_version"] = str(expected_schema_version)
        if expected_deletions is not None:
            data["expected_deletions"] = str(expected_deletions)
    return client.post(
        path, headers=headers,
        data=data,
        files=[("file", (filename, content, "text/csv"))],
    )


# ---------------------------------------------------------------------------#
# Library & designer
# ---------------------------------------------------------------------------#
def test_starter_templates_and_create_from_template():
    with TestClient(app) as client:
        headers = login(client)
        templates = client.get(f"{BASE}/starter-templates", headers=headers)
        assert templates.status_code == 200, templates.text
        keys = {item["key"] for item in templates.json()}
        assert keys == {"well_summary", "npt_upa", "rig_availability"}

        dataset = make_dataset(client, headers, name="Well Summary 2016", template="well_summary")
        assert dataset["status"] == "draft"
        assert dataset["row_count"] == 0
        assert dataset["column_count"] == 16
        column_keys = [column["key"] for column in dataset["columns"]]
        assert "well_name" in column_keys and "spud_date" in column_keys
        well_column = next(column for column in dataset["columns"] if column["key"] == "well_name")
        assert well_column["is_key"] is True
        assert well_column["link_target"] == "wells"
        assert dataset["slug"]

        # The name is unique per workspace.
        duplicate = client.post(f"{BASE}/datasets", headers=headers, json={
            "name": "Well Summary 2016", "template": "well_summary", "columns": [],
        })
        assert duplicate.status_code == 409

        # South cannot see north's dataset.
        south = login(client, email="south@example.com", organization="south")
        hidden = client.get(f"{BASE}/datasets/{dataset['id']}", headers=south)
        assert hidden.status_code == 404


def test_manual_rows_grid_and_soft_delete():
    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="Manual Backlog", columns=COLUMNS)
        dataset_id = dataset["id"]

        created = client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
            "values": {"well_name": "Alpha", "spud_date": "2016-03-14", "planned_days": "45"},
        })
        assert created.status_code == 201, created.text
        row_id = created.json()["id"]

        # Validation: a bad date, a missing key, a duplicate key.
        bad_date = client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
            "values": {"well_name": "Beta", "spud_date": "31/02/2016"},
        })
        assert bad_date.status_code == 409
        assert "Spud Date" in bad_date.json()["detail"]
        missing_key = client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
            "values": {"spud_date": "2016-01-01"},
        })
        assert missing_key.status_code == 409
        duplicate_key = client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
            "values": {"well_name": "alpha"},
        })
        assert duplicate_key.status_code == 409

        second = client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
            "values": {"well_name": "Beta", "spud_date": "2015-07-01", "planned_days": "120"},
        })
        assert second.status_code == 201, second.text

        # The server-paged grid: page, search, typed filter, sort.
        page = client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=headers, json={
            "page": 1, "page_size": 1,
        }).json()
        assert page["total"] == 2 and page["pages"] == 2 and len(page["items"]) == 1
        found = client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=headers, json={
            "search": "bet",
        }).json()
        assert found["total"] == 1 and found["items"][0]["values"]["well_name"] == "Beta"
        filtered = client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=headers, json={
            "filters": [{"column": "planned_days", "operator": "gt", "value": "50"}],
        }).json()
        assert filtered["total"] == 1
        assert filtered["items"][0]["values"]["well_name"] == "Beta"
        dated = client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=headers, json={
            "filters": [{"column": "spud_date", "operator": "between",
                         "value": "2016-01-01", "value2": "2016-12-31"}],
        }).json()
        assert dated["total"] == 1 and dated["items"][0]["values"]["well_name"] == "Alpha"
        sorted_page = client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=headers, json={
            "sorts": [{"column": "planned_days", "direction": "desc"}],
        }).json()
        assert [item["values"]["well_name"] for item in sorted_page["items"]] == ["Beta", "Alpha"]

        # Edit, soft-delete (recycle bin), restore.
        updated = client.put(f"{BASE}/datasets/{dataset_id}/rows/{row_id}", headers=headers, json={
            "expected_revision": created.json()["revision"],
            "values": {"well_name": "Alpha", "spud_date": "2016-03-14", "planned_days": "47",
                       "remarks": "revised"},
        })
        assert updated.status_code == 200, updated.text
        assert updated.json()["values"]["planned_days"] == 47

        assert client.delete(f"{BASE}/datasets/{dataset_id}/rows/{row_id}?expected_revision=2", headers=headers).status_code == 204
        after_delete = client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()
        assert after_delete["row_count"] == 1
        visible = client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=headers, json={}).json()
        assert visible["total"] == 1
        with_deleted = client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=headers, json={
            "include_deleted": True,
        }).json()
        assert with_deleted["total"] == 2

        restored = client.post(f"{BASE}/datasets/{dataset_id}/rows/{row_id}/restore?expected_revision=3", headers=headers)
        assert restored.status_code == 200, restored.text
        assert client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["row_count"] == 2

        # Writes are audited.
        with SessionLocal() as db:
            actions = set(db.scalars(
                select(AuditLog.action).where(
                    AuditLog.organization_id == (db.scalar(select(Organization.id).where(Organization.slug == "north"))),
                    AuditLog.entity_type.in_(["custom_dataset", "custom_dataset_row"]),
                )
            ))
        assert {"create", "update", "delete", "restore"} <= actions


def test_schema_is_frozen_once_the_dataset_holds_rows():
    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="Schema Rules", columns=COLUMNS)
        dataset_id = dataset["id"]

        stale = client.put(f"{BASE}/datasets/{dataset_id}/schema", headers=headers, json={
            "expected_schema_version": dataset["schema_version"] + 1,
            "metadata": {"name": "Uncommitted"}, "columns": COLUMNS,
        })
        assert stale.status_code == 409
        assert client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["name"] == dataset["name"]
        # A draft with no rows may change anything.
        renamed = client.put(f"{BASE}/datasets/{dataset_id}/schema", headers=headers, json={
            "expected_schema_version": client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["schema_version"],
            "columns": [
                {"key": "well_name", "label": "Well Name", "data_type": "text", "required": True, "is_key": True},
                {"key": "spud_date", "label": "Spud Date", "data_type": "date"},
            ],
        })
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["column_count"] == 2

        # Put the full set back, then add a row.
        assert client.put(f"{BASE}/datasets/{dataset_id}/schema", headers=headers, json={
            "expected_schema_version": client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["schema_version"],
            "columns": COLUMNS,
        }).status_code == 200
        assert client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
            "values": {"well_name": "Alpha", "spud_date": "2016-03-14", "planned_days": "45"},
        }).status_code == 201

        # With rows: keys and types are frozen, columns cannot be dropped,
        # but labels, order, visibility and new columns stay editable.
        frozen = client.put(f"{BASE}/datasets/{dataset_id}/schema", headers=headers, json={
            "expected_schema_version": client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["schema_version"],
            "columns": [
                {"key": "well_name", "label": "Well", "data_type": "number", "required": True, "is_key": True},
                {"key": "spud_date", "label": "Spud Date", "data_type": "date"},
                {"key": "planned_days", "label": "Planned Days", "data_type": "number"},
                {"key": "remarks", "label": "Remarks", "data_type": "text"},
            ],
        })
        assert frozen.status_code == 409
        assert "cannot change while the dataset holds rows" in frozen.json()["detail"]

        dropped = client.put(f"{BASE}/datasets/{dataset_id}/schema", headers=headers, json={
            "expected_schema_version": client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["schema_version"],
            "columns": COLUMNS[:3],
        })
        assert dropped.status_code == 409

        edited = client.put(f"{BASE}/datasets/{dataset_id}/schema", headers=headers, json={
            "expected_schema_version": client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["schema_version"],
            "columns": [
                {"key": "remarks", "label": "Notes", "data_type": "text", "default_visible": False},
                {"key": "well_name", "label": "Well", "data_type": "text", "required": True, "is_key": True},
                {"key": "spud_date", "label": "Spud Date", "data_type": "date"},
                {"key": "planned_days", "label": "Planned Days", "data_type": "number"},
                {"key": "actual_days", "label": "Actual Days", "data_type": "number"},
            ],
        })
        assert edited.status_code == 200, edited.text
        assert edited.json()["column_count"] == 5
        assert [column["key"] for column in edited.json()["columns"]][0] == "remarks"

        # A number column cannot become a link column.
        bad_link = client.put(f"{BASE}/datasets/{dataset_id}/schema", headers=headers, json={
            "expected_schema_version": client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["schema_version"],
            "columns": [
                {"key": "well_name", "label": "Well", "data_type": "text", "required": True, "is_key": True},
                {"key": "spud_date", "label": "Spud Date", "data_type": "date"},
                {"key": "planned_days", "label": "Planned Days", "data_type": "number", "link_target": "wells"},
                {"key": "remarks", "label": "Remarks", "data_type": "text"},
                {"key": "actual_days", "label": "Actual Days", "data_type": "number"},
            ],
        })
        assert bad_link.status_code == 409
        assert "text or select" in bad_link.json()["detail"]


# ---------------------------------------------------------------------------#
# The upload pipeline
# ---------------------------------------------------------------------------#
def test_import_preview_commit_update_upsert_and_replace():
    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="Imported Summary", columns=COLUMNS)
        dataset_id = dataset["id"]
        file_csv = csv_bytes(
            ["Well", "Spud Date", "Planned Days", "Remarks"],
            [
                ["W1", "14/03/2016", "45", "from the old tracker"],
                ["W2", "01/07/2015", "120", ""],
                ["Ghost", "not a date", "x", "bad row"],
            ],
        )

        preview = upload(client, headers, dataset_id, file_csv, commit=False)
        assert preview.status_code == 200, preview.text
        body = preview.json()
        assert body["total_rows"] == 3 and body["valid_rows"] == 2
        assert body["error_rows"] == 1
        assert body["mapping"]["Well"] == "well_name"
        assert body["mapping"]["Spud Date"] == "spud_date"
        assert body["date_order"] == "dmy"
        assert len(body["sample"]) == 2
        assert body["errors"][0]["row"] == 3
        assert "Spud Date" in body["errors"][0]["label"] or body["errors"][0]["column"] == "spud_date"
        assert body["same_file_warning"] == ""

        # skip keeps going; block refuses the whole file.
        blocked = upload(client, headers, dataset_id, file_csv, mode="append", error_policy="block")
        assert blocked.status_code == 409
        assert client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["row_count"] == 0

        committed = upload(client, headers, dataset_id, file_csv, mode="append", error_policy="skip")
        assert committed.status_code == 200, committed.text
        result = committed.json()
        assert result["imported_rows"] == 2
        assert result["skipped_rows"] == 1
        assert result["status"] == "committed"
        dataset_after = client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()
        assert dataset_after["row_count"] == 2
        assert dataset_after["status"] == "active"

        grid = client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=headers, json={}).json()
        assert grid["total"] == 2
        alpha = next(item for item in grid["items"] if item["values"]["well_name"] == "W1")
        assert alpha["values"]["spud_date"] == "2016-03-14"
        assert alpha["values"]["planned_days"] == 45
        assert alpha["import_batch_id"]

        # The identical file warns on the next preview.
        again = upload(client, headers, dataset_id, file_csv, commit=False)
        assert "identical" in again.json()["same_file_warning"]

        history = client.get(f"{BASE}/datasets/{dataset_id}/imports", headers=headers).json()
        assert history["total"] == 1
        assert history["items"][0]["mode"] == "append"
        assert history["items"][0]["imported_rows"] == 2

        # Update by key: change W1's planned days, keep everything else.
        updated_csv = csv_bytes(
            ["Well", "Spud Date", "Planned Days", "Remarks"],
            [["W1", "14/03/2016", "52", "corrected"], ["NewCo", "01/02/2014", "30", "not in file key set"]],
        )
        updated = upload(client, headers, dataset_id, updated_csv, mode="update", error_policy="skip")
        assert updated.status_code == 200, updated.text
        assert updated.json()["imported_rows"] == 1
        assert updated.json()["skipped_rows"] == 1  # no existing row matches NewCo
        grid = client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=headers, json={}).json()
        assert grid["total"] == 2
        alpha = next(item for item in grid["items"] if item["values"]["well_name"] == "W1")
        assert alpha["values"]["planned_days"] == 52
        assert alpha["values"]["remarks"] == "corrected"

        # Upsert appends the new key and updates the existing one.
        upsert_csv = csv_bytes(
            ["Well", "Spud Date", "Planned Days", "Remarks"],
            [["W1", "14/03/2016", "55", ""], ["NewCo", "01/02/2014", "30", "new well row"]],
        )
        upserted = upload(client, headers, dataset_id, upsert_csv, mode="upsert")
        assert upserted.status_code == 200, upserted.text
        assert upserted.json()["imported_rows"] == 2
        assert client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["row_count"] == 3

        # Append with a key that already exists skips with a readable reason.
        appended = upload(client, headers, dataset_id, csv_bytes(
            ["Well", "Spud Date", "Planned Days"], [["W1", "14/03/2016", "99"]],
        ), mode="append")
        assert appended.status_code == 200
        assert appended.json()["imported_rows"] == 0
        assert appended.json()["skipped_rows"] == 1
        assert "already exists" in appended.json()["errors"][0]["problem"]

        # Replace: the file becomes the dataset — gated on the replace right,
        # an explicit confirmation and the exact live-row count.
        replace_csv = csv_bytes(
            ["Well", "Spud Date", "Planned Days"], [["Only", "05/05/2015", "10"]],
        )
        unconfirmed = upload(client, headers, dataset_id, replace_csv, mode="replace")
        assert unconfirmed.status_code == 409
        live = client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["row_count"]
        stale_count = upload(
            client, headers, dataset_id, replace_csv, mode="replace",
            confirm_replace=True, expected_deletions=live + 5,
        )
        assert stale_count.status_code == 409
        replaced = upload(
            client, headers, dataset_id, replace_csv, mode="replace",
            confirm_replace=True, expected_deletions=live,
        )
        assert replaced.status_code == 200, replaced.text
        assert replaced.json()["deleted_rows"] == live
        grid = client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=headers, json={}).json()
        assert grid["total"] == 1
        assert grid["items"][0]["values"]["well_name"] == "Only"

        # Exports carry the filtered grid.
        export = client.get(
            f"{BASE}/datasets/{dataset_id}/export/csv",
            headers=headers,
            params={"q": json.dumps({"page": 1, "page_size": 50})},
        )
        assert export.status_code == 200, export.text
        assert export.headers["content-type"].startswith("text/csv")
        assert "attachment" in export.headers["content-disposition"]
        assert "Well,Spud Date,Planned Days,Remarks" in export.text
        assert "Only" in export.text
        export_xlsx = client.get(
            f"{BASE}/datasets/{dataset_id}/export/xlsx",
            headers=headers,
            params={"q": json.dumps({})},
        )
        assert export_xlsx.status_code == 200
        assert "spreadsheetml" in export_xlsx.headers["content-type"]

        with SessionLocal() as db:
            actions = list(db.scalars(
                select(AuditLog.action).where(
                    AuditLog.entity_type == "custom_dataset",
                    AuditLog.action.in_(["import", "export"]),
                )
            ))
        assert "import" in actions and "export" in actions


def test_import_rejects_unknown_modes_and_bad_files():
    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="Guarded Import", columns=COLUMNS)
        dataset_id = dataset["id"]

        # Update needs a key column: strip is_key first.
        assert client.put(f"{BASE}/datasets/{dataset_id}/schema", headers=headers, json={
            "expected_schema_version": client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["schema_version"],
            "columns": [
                {"key": "well_name", "label": "Well", "data_type": "text", "required": True},
                {"key": "spud_date", "label": "Spud Date", "data_type": "date"},
                {"key": "planned_days", "label": "Planned Days", "data_type": "number"},
                {"key": "remarks", "label": "Remarks", "data_type": "text"},
            ],
        }).status_code == 200
        response = upload(client, headers, dataset_id, csv_bytes(["Well"], [["Alpha"]]), mode="update")
        assert response.status_code == 409
        assert "key column" in response.json()["detail"]

        # Not a spreadsheet.
        wrong = client.post(
            f"{BASE}/datasets/{dataset_id}/imports/preview",
            headers=headers,
            data={"date_order": "dmy"},
            files=[("file", ("legacy.xls", b"old binary", "application/vnd.ms-excel"))],
        )
        assert wrong.status_code == 409
        assert ".xlsx or .csv" in wrong.json()["detail"]

        # A file with only headers has no data rows.
        empty = client.post(
            f"{BASE}/datasets/{dataset_id}/imports/preview",
            headers=headers,
            data={"date_order": "dmy"},
            files=[("file", ("empty.csv", b"Well,Spud Date\r\n", "text/csv"))],
        )
        assert empty.status_code == 409


# ---------------------------------------------------------------------------#
# Entity matching — match, never create
# ---------------------------------------------------------------------------#
def test_entity_matching_links_and_never_creates_wells():
    with TestClient(app) as client:
        headers = login(client)
        link_columns = [
            {"key": "well_name", "label": "Well", "data_type": "text", "required": True,
             "is_key": True, "link_target": "wells"},
            {"key": "spud_date", "label": "Spud Date", "data_type": "date"},
            {"key": "planned_days", "label": "Planned Days", "data_type": "number"},
            {"key": "remarks", "label": "Remarks", "data_type": "text"},
        ]
        dataset = make_dataset(client, headers, name="Matched Summary", columns=link_columns)
        dataset_id = dataset["id"]

        wells_before = None
        with SessionLocal() as db:
            wells_before = len(list(db.scalars(select(Well))))

        result = upload(client, headers, dataset_id, csv_bytes(
            ["Well", "Spud Date", "Planned Days"],
            [
                ["W1", "14/03/2016", "45"],        # matches by well code
                ["Beta", "01/07/2015", "120"],     # matches by name
                ["Phantom", "02/02/2014", "60"],   # matches nothing
            ],
        ), mode="append")
        assert result.status_code == 200, result.text
        assert result.json()["links_matched"] >= 2

        entities = client.get(
            f"{BASE}/datasets/{dataset_id}/entities", headers=headers, params={"column": "well_name"},
        )
        assert entities.status_code == 200, entities.text
        body = entities.json()
        by_value = {item["value"]: item for item in body["entities"]}
        assert by_value["W1"]["match_status"] == "auto"
        assert by_value["W1"]["target_label"] == "Alpha"   # the well's name, matched via its code
        assert by_value["Beta"]["match_status"] == "auto"
        assert by_value["Phantom"]["match_status"] == "unmatched"
        assert body["unmatched"] == 1

        # Rows carry the matched well id, so reports can join on it.
        grid = client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=headers, json={}).json()
        linked = [item for item in grid["items"] if item["links"].get("wells")]
        assert len(linked) == 2

        # Manual link: Phantom → Gamma's well id.
        with SessionLocal() as db:
            gamma = db.scalar(select(Well).where(Well.well_code == "W3"))
            gamma_id = gamma.id
        manual = client.put(
            f"{BASE}/datasets/{dataset_id}/rows/{grid['items'][0]['id']}/target",
            headers=headers,
            json={"column": "well_name", "value": "Phantom", "target_id": gamma_id},
        )
        assert manual.status_code == 200, manual.text
        by_value = {item["value"]: item for item in manual.json()["entities"]}
        assert by_value["Phantom"]["match_status"] == "manual"
        assert by_value["Phantom"]["target_id"] == gamma_id

        # Clearing the match goes back to unmatched.
        cleared = client.put(
            f"{BASE}/datasets/{dataset_id}/rows/{grid['items'][0]['id']}/target",
            headers=headers,
            json={"column": "well_name", "value": "Phantom", "target_id": None},
        )
        assert cleared.status_code == 200
        by_value = {item["value"]: item for item in cleared.json()["entities"]}
        assert by_value["Phantom"]["match_status"] == "unmatched"

        # Two wells with the same name → ambiguous, flagged, still not created.
        with SessionLocal() as db:
            north = db.scalar(select(Organization).where(Organization.slug == "north"))
            rig = db.scalar(select(Rig).where(Rig.organization_id == north.id))
            block = db.scalar(select(Block).where(Block.organization_id == north.id))
            db.add(Well(organization_id=north.id, rig_id=rig.id, block_id=block.id,
                        well_code="W9", well_name="Alpha2",
                        well_location="Onshore", objective="Appraisal", status="active"))
            db.add(Well(organization_id=north.id, rig_id=rig.id, block_id=block.id,
                        well_code="W10", well_name="Alpha2",
                        well_location="Onshore", objective="Appraisal", status="active"))
            db.commit()
        assert upload(client, headers, dataset_id, csv_bytes(
            ["Well", "Spud Date", "Planned Days"], [["Alpha2", "03/03/2013", "77"]],
        ), mode="append").status_code == 200
        entities = client.get(
            f"{BASE}/datasets/{dataset_id}/entities", headers=headers, params={"column": "well_name"},
        ).json()
        by_value = {item["value"]: item for item in entities["entities"]}
        assert by_value["Alpha2"]["match_status"] == "ambiguous"
        assert by_value["Alpha2"]["target_id"] is None

        # Nothing was ever created: the well register grew only by our two seeds.
        with SessionLocal() as db:
            wells_after = len(list(db.scalars(select(Well))))
            phantom = db.scalar(select(Well).where(Well.well_name == "Phantom"))
        assert phantom is None
        assert wells_after == wells_before + 2


# ---------------------------------------------------------------------------#
# RBAC
# ---------------------------------------------------------------------------#
def test_permissions_gate_every_surface():
    with TestClient(app) as client:
        owner = login(client)
        dataset = make_dataset(client, owner, name="Permission Test", columns=COLUMNS)
        dataset_id = dataset["id"]
        upload(client, owner, dataset_id, csv_bytes(
            ["Well", "Spud Date", "Planned Days"], [["W1", "14/03/2016", "45"]],
        ))

        loader = login(client, email="loader@example.com")
        # New datasets default to restricted (creator + administrators): the
        # loader is denied through 404 until the owner shares the dataset.
        assert client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=loader, json={}).status_code == 404
        with SessionLocal() as db:
            loader_id = db.scalar(select(User).where(User.email == "loader@example.com")).id
        share = client.put(f"{BASE}/datasets/{dataset_id}/grants", headers=owner, json={
            "grants": [{"user_id": loader_id, "level": "write"}],
        })
        assert share.status_code == 200, share.text
        # Read and import and export — but never create or edit.
        assert client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=loader, json={}).status_code == 200
        preview = upload(client, loader, dataset_id, csv_bytes(["Well"], [["W2"]]), commit=False)
        assert preview.status_code == 200
        assert client.post(f"{BASE}/datasets", headers=loader, json={
            "name": "Loader attempt", "columns": COLUMNS,
        }).status_code == 403
        assert client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=loader, json={
            "values": {"well_name": "Nope"},
        }).status_code == 403
        assert client.delete(f"{BASE}/datasets/{dataset_id}", headers=loader).status_code == 403
        assert client.get(
            f"{BASE}/datasets/{dataset_id}/export/csv", headers=loader, params={"q": "{}"},
        ).status_code == 200

        # No custom-data grant at all: the module is invisible.
        designer = login(client, email="designer@example.com")
        assert client.get(f"{BASE}/overview", headers=designer).status_code == 403
        assert client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=designer, json={}).status_code == 403
        assert client.get(
            f"{BASE}/datasets/{dataset_id}/export/csv", headers=designer, params={"q": "{}"},
        ).status_code == 403

        # Soft delete needs its own hand, restore another, purge another.
        assert client.delete(f"{BASE}/datasets/{dataset_id}", headers=loader).status_code == 403
        assert client.delete(f"{BASE}/datasets/{dataset_id}", headers=owner).status_code == 204
        deleted = client.get(f"{BASE}/datasets/deleted", headers=owner).json()
        assert deleted and deleted[0]["name"] == "Permission Test"
        assert client.post(f"{BASE}/datasets/{dataset_id}/restore", headers=loader).status_code == 403
        assert client.post(f"{BASE}/datasets/{dataset_id}/restore", headers=owner).status_code == 200
        # Purge only erases what is already in the bin.
        assert client.delete(f"{BASE}/datasets/{dataset_id}/permanent", headers=owner).status_code == 409
        assert client.delete(f"{BASE}/datasets/{dataset_id}", headers=owner).status_code == 204
        assert client.delete(f"{BASE}/datasets/{dataset_id}/permanent", headers=loader).status_code == 403
        assert client.delete(f"{BASE}/datasets/{dataset_id}/permanent", headers=owner).status_code == 204
        assert client.get(f"{BASE}/datasets/{dataset_id}", headers=owner).status_code == 404


# ---------------------------------------------------------------------------#
# Report Builder correlation (§7)
# ---------------------------------------------------------------------------#
def _column(key, column_name, *, label=None, kind="DATA", data_type=None, aggregate="NONE",
            show_total=False, related_key="", related_table="", formula="", conditions=None, decimals=2):
    return {
        "key": key, "label": label or key.replace("_", " ").title(), "kind": kind,
        "column_name": column_name, "related_table": related_table, "related_key_column": related_key,
        "formula": formula, "data_type": data_type or "text", "decimals": decimals, "prefix": "",
        "suffix": "", "aggregate": aggregate, "show_total": show_total, "hidden": False,
        "condition_logic": "AND", "width": 0, "conditions": conditions or [],
    }


def _report_design(**overrides):
    base = {
        "name": "Spud history", "description": "Backdated correlation", "report_type": "TABULAR",
        "source_table": "", "date_basis": "COLUMN", "date_column": "spud_date",
        "filter_logic": "AND", "show_totals": True, "page_size": 50, "empty_text": "",
        "matrix_value_key": "", "matrix_aggregate": "SUM", "matrix_show_totals": True,
        "visibility": "private",
        "columns": [
            _column("well", "well_name", label="Well"),
            _column("days", "planned_days", label="Planned Days", data_type="number",
                    aggregate="SUM", show_total=True),
        ],
        "filters": [], "runtime_filters": [], "groupings": [], "sorts": [], "grants": [],
    }
    base.update(overrides)
    return base


def test_report_builder_reads_a_dataset_as_a_virtual_source():
    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="Correlate Me", columns=COLUMNS)
        dataset_id = dataset["id"]
        upload(client, headers, dataset_id, csv_bytes(
            ["Well", "Spud Date", "Planned Days"],
            [
                ["W1", "14/03/2016", "45"],
                ["W2", "01/07/2015", "120"],
                ["W3", "20/11/2017", "60"],
            ],
        ))
        source = f"cd:{dataset['slug']}"

        # The catalogue lists the dataset as one Backdated Records source.
        catalog = client.get("/api/v1/report-builder/catalog", headers=headers).json()
        tables = {item["table"]: item for item in catalog["tables"]}
        assert source in tables
        assert tables[source]["group"] == "Backdated Records"
        assert tables[source]["label"] == "Correlate Me"

        detail = client.get(f"/api/v1/report-builder/catalog/{source}", headers=headers).json()
        labels = {item["column"]: item["label"] for item in detail["columns"]}
        assert labels["well_name"] == "Well"       # the designer's own label
        assert labels["spud_date"] == "Spud Date"
        assert "created_at" in labels              # system timestamps stay date-basis-able

        # A report over the dataset runs and returns the imported values.
        definition = client.post("/api/v1/report-builder/definitions", headers=headers, json=_report_design(
            source_table=source,
        ))
        assert definition.status_code == 201, definition.text
        record = definition.json()
        run = client.post(
            f"/api/v1/report-builder/definitions/{record['id']}/run",
            headers=headers,
            json={"page_size": 50, "date_from": "2016-01-01", "date_to": "2016-12-31"},
        )
        assert run.status_code == 200, run.text
        body = run.json()
        assert body["total_rows"] == 1
        row = body["rows"][0]
        assert row["well"] == "W1"
        assert float(row["days"]) == 45

        # A wider window sees every row; the date pushdown really ran.
        full = client.post(
            f"/api/v1/report-builder/definitions/{record['id']}/run",
            headers=headers,
            json={"page_size": 50, "date_from": "2015-01-01", "date_to": "2018-12-31"},
        )
        assert full.status_code == 200, full.text
        assert full.json()["total_rows"] == 3
        outside = client.post(
            f"/api/v1/report-builder/definitions/{record['id']}/run",
            headers=headers,
            json={"page_size": 50, "date_from": "2020-01-01", "date_to": "2020-12-31"},
        )
        assert outside.status_code == 200
        assert outside.json()["total_rows"] == 0

        # A designer without custom-data:read never sees the source.
        designer = login(client, email="designer@example.com")
        designer_catalog = client.get("/api/v1/report-builder/catalog", headers=designer).json()
        designer_tables = {item["table"] for item in designer_catalog["tables"]}
        assert source not in designer_tables
        denied = client.post("/api/v1/report-builder/definitions", headers=designer, json=_report_design(
            source_table=source,
        ))
        assert denied.status_code in {403, 409, 422}

        # And another workspace's owner never sees this dataset either.
        south = login(client, email="south@example.com", organization="south")
        south_catalog = client.get("/api/v1/report-builder/catalog", headers=south).json()
        south_tables = {item["table"] for item in south_catalog["tables"]}
        assert source not in south_tables

        # The service-level gate agrees with the HTTP one.
        with SessionLocal() as db:
            north = db.scalar(select(Organization).where(Organization.slug == "north"))
            caps = {f"custom-data:{action}" for action in CUSTOM_DATA_ACTIONS} | {"report-builder:read"}
            index = build_catalog(engine, capabilities=caps, user_id=None, organization_id=north.id)
            assert source in index
            gated = build_catalog(engine, capabilities={"report-builder:read"}, user_id=None,
                                  organization_id=north.id)
            assert source not in gated


# ---------------------------------------------------------------------------#
# Package D — typed cells, exact decimals, grants, backfill
# ---------------------------------------------------------------------------#
def _org_and_user(email="owner@example.com"):
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        return user.organization_id, user.id


def test_exact_decimals_overflow_scale_and_bounds_rejected_visibly():
    from decimal import Decimal

    from app.models import CustomDatasetCell, CustomDatasetColumn
    from app.services.custom_data import _api_number

    # Pure-function exactness (PostgreSQL stores NUMERIC natively; SQLite
    # floats cannot prove the widest case, so the string fallback is pinned
    # here directly).
    assert _api_number(Decimal("9999999999999999.99999999")) == "9999999999999999.99999999"
    assert _api_number(Decimal("45.50")) == 45.5

    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="Exact Money", columns=[
            {"key": "line", "label": "Line", "data_type": "text", "required": True, "is_key": True},
            {"key": "amount", "label": "Amount", "data_type": "number",
             "semantic": "money", "min_value": "0", "max_value": "99999999999999999999"},
            {"key": "qty", "label": "Qty", "data_type": "number", "semantic": "integer"},
            {"key": "flag", "label": "Flag", "data_type": "boolean"},
        ])
        dataset_id = dataset["id"]

        ok = client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
            "values": {"line": "L1", "amount": "123456789.12345678", "qty": "3", "flag": False},
        })
        assert ok.status_code == 201, ok.text
        body = ok.json()
        assert body["values"]["amount"] == 123456789.12345678
        assert body["values"]["flag"] is False
        assert body["revision"] == 1

        # Nine decimal places cannot be held exactly at NUMERIC(28, 8) scale.
        scale = client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
            "values": {"line": "L2", "amount": "0.123456789"},
        })
        assert scale.status_code == 409 and "decimal places" in scale.text

        # Twenty-one integer digits overflow NUMERIC(28, 8).
        big = client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
            "values": {"line": "L3", "amount": "999999999999999999999"},
        })
        assert big.status_code == 409 and "Too large" in big.text

        # Declared bounds are enforced on the write path.
        low = client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
            "values": {"line": "L4", "amount": "-5"},
        })
        assert low.status_code == 409 and "at least" in low.text

        # Integer semantics reject fractions.
        frac = client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
            "values": {"line": "L5", "qty": "2.5"},
        })
        assert frac.status_code == 409 and "whole number" in frac.text

        # The typed cell holds the exact decimal; false is not 0 is not "".
        with SessionLocal() as db:
            amount_col = db.scalar(select(CustomDatasetColumn).where(
                CustomDatasetColumn.dataset_id == dataset_id,
                CustomDatasetColumn.key == "amount",
            ))
            cell = db.scalar(select(CustomDatasetCell).where(
                CustomDatasetCell.column_id == amount_col.id,
            ))
            assert cell.numeric_value is not None
            assert Decimal(str(cell.numeric_value)).quantize(Decimal("0.00000001")) == Decimal("123456789.12345678")

        # Stale grid edits are a 409, not a silent overwrite.
        row_id = body["id"]
        first = client.put(f"{BASE}/datasets/{dataset_id}/rows/{row_id}", headers=headers, json={
            "values": {"line": "L1", "amount": "10"}, "expected_revision": 1,
        })
        assert first.status_code == 200 and first.json()["revision"] == 2
        stale = client.put(f"{BASE}/datasets/{dataset_id}/rows/{row_id}", headers=headers, json={
            "values": {"line": "L1", "amount": "11"}, "expected_revision": 1,
        })
        assert stale.status_code == 409 and "revision" in stale.text


def test_composite_business_key_uniqueness():
    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="Completion Usage", columns=[
            {"key": "well_code", "label": "Well", "data_type": "text", "is_key": True},
            {"key": "svc_date", "label": "Service date", "data_type": "date", "is_key": True,
             "is_record_date": True},
            {"key": "line_id", "label": "Line ID", "data_type": "text", "is_key": True},
            {"key": "qty", "label": "Quantity", "data_type": "number"},
        ])
        dataset_id = dataset["id"]

        def add(line):
            return client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
                "values": {"well_code": "W1", "svc_date": "2016-03-14", "line_id": line, "qty": "2"},
            })

        first = add("L1")
        assert first.status_code == 201, first.text
        assert first.json()["record_date"] == "2016-03-14"
        assert add("L1").status_code == 409           # exact duplicate key
        assert add("L2").status_code == 201           # second line on the same date is valid

        # Text key parts are case-folded: "w1" is the same business key.
        variant = client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
            "values": {"well_code": "w1", "svc_date": "2016-03-14", "line_id": "L1", "qty": "9"},
        })
        assert variant.status_code == 409

        # An update that collides with another row's key is refused.
        rows = client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=headers, json={}).json()["items"]
        second = next(row for row in rows if row["values"]["line_id"] == "L2")
        clash = client.put(f"{BASE}/datasets/{dataset_id}/rows/{second['id']}", headers=headers, json={
            "expected_revision": second["revision"],
            "values": {"well_code": "W1", "svc_date": "2016-03-14", "line_id": "L1", "qty": "2"},
        })
        assert clash.status_code == 409

        # Deleting frees the key (the DB index is partial over active rows).
        assert client.delete(
            f"{BASE}/datasets/{dataset_id}/rows/{first.json()['id']}?expected_revision=1", headers=headers,
        ).status_code == 204
        assert add("L1").status_code == 201


def test_restricted_dataset_grants_gate_every_surface():
    with TestClient(app) as client:
        owner = login(client)
        loader = login(client, email="loader@example.com")
        org_id, loader_id = _org_and_user("loader@example.com")

        # Default: a new dataset is restricted to its creator + administrators.
        created = client.post(f"{BASE}/datasets", headers=owner, json={
            "name": "Shared Carefully", "columns": COLUMNS,
        })
        assert created.status_code == 201, created.text
        dataset = created.json()
        assert dataset["access_mode"] == "restricted"
        dataset_id = dataset["id"]
        upload(client, owner, dataset_id, csv_bytes(
            ["Well", "Spud Date", "Planned Days"], [["W1", "14/03/2016", "45"]],
        ))

        # No grant: invisible everywhere, including the report catalogue.
        assert client.get(f"{BASE}/datasets/{dataset_id}", headers=loader).status_code == 404
        listed = client.get(f"{BASE}/datasets", headers=loader).json()
        assert all(item["id"] != dataset_id for item in listed)
        assert client.post(
            f"{BASE}/datasets/{dataset_id}/rows/query", headers=loader, json={},
        ).status_code == 404
        assert client.get(
            f"{BASE}/datasets/{dataset_id}/export/csv", headers=loader, params={"q": "{}"},
        ).status_code == 404
        source = f"cd:{dataset['slug']}"
        before = build_catalog(
            engine, capabilities={"custom-data:read"},
            user_id=loader_id, organization_id=org_id,
        )
        assert source not in before

        # A read grant opens reads but not writes.
        share = client.put(f"{BASE}/datasets/{dataset_id}/grants", headers=owner, json={
            "grants": [{"user_id": loader_id, "level": "read"}],
        })
        assert share.status_code == 200, share.text
        assert client.post(
            f"{BASE}/datasets/{dataset_id}/rows/query", headers=loader, json={},
        ).status_code == 200
        # The loader role holds no create permission at all (RBAC fires first);
        # its write attempts are refused either way.
        assert client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=loader, json={
            "values": {"well_name": "Nope"},
        }).status_code == 403
        # And a read grant alone does not open import commits (write level).
        denied_commit = upload(
            client, loader, dataset_id,
            csv_bytes(["Well"], [["W2"]]), mode="append",
        )
        assert denied_commit.status_code == 404
        after = build_catalog(
            engine, capabilities={"custom-data:read"},
            user_id=loader_id, organization_id=org_id,
        )
        assert source in after

        # The loader holds no schema right: replacing grants is refused.
        denied = client.put(f"{BASE}/datasets/{dataset_id}/grants", headers=loader, json={
            "grants": [{"user_id": loader_id, "level": "write"}],
        })
        assert denied.status_code == 403

        # A write grant opens row creation; imports follow the same rule.
        upgrade = client.put(f"{BASE}/datasets/{dataset_id}/grants", headers=owner, json={
            "grants": [{"user_id": loader_id, "level": "write"}],
        })
        assert upgrade.status_code == 200, upgrade.text
        committed = upload(
            client, loader, dataset_id,
            csv_bytes(["Well", "Spud Date", "Planned Days"], [["W9", "01/01/2018", "30"]]),
            mode="append",
        )
        assert committed.status_code == 200, committed.text
        assert committed.json()["imported_rows"] == 1

        # Explicit workspace datasets keep the pre-grant behaviour.
        open_dataset = client.post(f"{BASE}/datasets", headers=owner, json={
            "name": "Open Shelf", "columns": COLUMNS, "access_mode": "workspace",
        }).json()
        assert open_dataset["access_mode"] == "workspace"
        assert client.get(
            f"{BASE}/datasets/{open_dataset['id']}", headers=loader,
        ).status_code == 200


def test_backfill_converts_flags_and_verifies_parity():
    from decimal import Decimal

    from app.custom_data_backfill import _backfill_dataset, _verify_dataset
    from app.models import CustomDataset, CustomDatasetCell, CustomDatasetRow
    from app.services import custom_data as svc

    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="Legacy Rows", columns=COLUMNS)
        dataset_id = dataset["id"]
        org_id, _ = _org_and_user()
        # A pre-typed-store row: legacy JSON only, cells_migrated False, with
        # one float whose stored form cannot be exact at 8 places.
        with SessionLocal() as db:
            db.add(CustomDatasetRow(
                organization_id=org_id, dataset_id=dataset_id, row_no=77,
                data={
                    "well_name": "Legacy", "spud_date": "2016-03-14",
                    "planned_days": 0.30000000000000004, "remarks": "old workbook",
                },
                created_by="import", updated_by="import",
            ))
            db.commit()
            stored = db.get(CustomDataset, dataset_id)

        flags: list[str] = []
        with SessionLocal() as db:
            dataset_row = db.get(CustomDataset, dataset_id)
            columns = svc._columns_of(db, dataset_row)
            assert _backfill_dataset(db, dataset_row, columns, 1, flags) == 0
            row = db.scalar(select(CustomDatasetRow).where(CustomDatasetRow.dataset_id == dataset_id))
            assert not row.cells_migrated and row.data["planned_days"] == 0.30000000000000004
            row.data = {**row.data, "planned_days": 0.3}
            db.commit()
            assert _backfill_dataset(db, dataset_row, columns, 500, flags) == 1
            # Resumable: a second run converts nothing.
            assert _backfill_dataset(db, dataset_row, columns, 500, flags) == 0
            assert _verify_dataset(db, dataset_row, columns) == []
            cell = db.scalar(select(CustomDatasetCell).where(
                CustomDatasetCell.dataset_id == dataset_id,
            ))
            assert cell is not None
        assert any("planned_days" in flag for flag in flags)

        # The grid reads the migrated value; parity catches later corruption.
        queried = client.post(f"{BASE}/datasets/{dataset_id}/rows/query", headers=headers, json={}).json()
        legacy_row = next(item for item in queried["items"] if item["row_no"] == 77)
        assert legacy_row["values"]["planned_days"] == 0.3
        with SessionLocal() as db:
            dataset_row = db.get(CustomDataset, dataset_id)
            columns = svc._columns_of(db, dataset_row)
            assert _verify_dataset(db, dataset_row, columns) == []
            suspect = db.scalar(select(CustomDatasetCell).where(
                CustomDatasetCell.dataset_id == dataset_id,
                CustomDatasetCell.column_key == "planned_days",
            ))
            assert Decimal(str(suspect.numeric_value)) == Decimal("0.30000000")
            suspect.numeric_value = Decimal("9")
            db.commit()
            problems = _verify_dataset(db, dataset_row, columns)
        assert problems and "planned_days" in problems[0]

        if engine.dialect.name == "postgresql":
            # The DB driver decodes this JSON number to a rounded float. The
            # verifier must compare the original digits, even on migrated rows.
            from sqlalchemy import text

            with SessionLocal() as db:
                dataset_row = db.get(CustomDataset, dataset_id)
                columns = svc._columns_of(db, dataset_row)
                db.execute(text("""
                    UPDATE custom_dataset_rows
                    SET data = jsonb_set(data, '{planned_days}', '123456789012345.12345678'::jsonb),
                        cells_migrated = false
                    WHERE dataset_id = :dataset
                """), {"dataset": dataset_id})
                db.commit()
                assert _backfill_dataset(db, dataset_row, columns, 1, []) == 1
                assert db.scalar(select(CustomDatasetCell.numeric_value).where(
                    CustomDatasetCell.dataset_id == dataset_id, CustomDatasetCell.column_key == "planned_days"
                )) == Decimal("123456789012345.12345678")
                assert not _verify_dataset(db, dataset_row, columns)


def test_import_writes_typed_cells_counts_and_record_dates():
    from datetime import date
    from decimal import Decimal

    from app.models import CustomDatasetCell, CustomDatasetImport, CustomDatasetRow

    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="Usage Import", columns=[
            {"key": "line_id", "label": "Line", "data_type": "text", "is_key": True},
            {"key": "svc_date", "label": "Service date", "data_type": "date", "is_record_date": True},
            {"key": "qty", "label": "Quantity", "data_type": "number"},
        ])
        dataset_id = dataset["id"]
        content = csv_bytes(
            ["Line", "Service date", "Quantity"],
            [["L1", "14/03/2016", "10.5"], ["L2", "15/03/2016", "0.123456789"]],
        )
        # The second row's quantity exceeds NUMERIC(28, 8) scale: skipped visibly.
        committed = upload(client, headers, dataset_id, content)
        assert committed.status_code == 200, committed.text
        body = committed.json()
        assert body["imported_rows"] == 1 and body["skipped_rows"] == 1

        with SessionLocal() as db:
            batch = db.scalar(select(CustomDatasetImport).where(
                CustomDatasetImport.dataset_id == dataset_id,
            ).order_by(CustomDatasetImport.created_at.desc()))
            assert batch.inserted_rows == 1 and batch.updated_rows == 0
            assert batch.conflict_rows == 0
            row = db.scalar(select(CustomDatasetRow).where(
                CustomDatasetRow.dataset_id == dataset_id,
            ))
            assert row.cells_migrated is True
            assert row.record_date == date(2016, 3, 14)
            assert row.source_file_row == 1
            assert row.business_key is not None
            qty_cell = db.scalar(select(CustomDatasetCell).where(
                CustomDatasetCell.row_id == row.id,
                CustomDatasetCell.column_key == "qty",
            ))
            assert Decimal(str(qty_cell.numeric_value)) == Decimal("10.5")

        # Upsert updates the same business key in place.
        again = upload(
            client, headers, dataset_id,
            csv_bytes(["Line", "Service date", "Quantity"], [["L1", "14/03/2016", "12.25"]]),
            mode="upsert",
        )
        assert again.status_code == 200, again.text
        with SessionLocal() as db:
            batch = db.scalar(select(CustomDatasetImport).where(
                CustomDatasetImport.dataset_id == dataset_id,
            ).order_by(CustomDatasetImport.created_at.desc()))
            assert batch.updated_rows == 1 and batch.inserted_rows == 0
            qty_cell = db.scalar(select(CustomDatasetCell).where(
                CustomDatasetCell.dataset_id == dataset_id,
                CustomDatasetCell.column_key == "qty",
            ))
            assert Decimal(str(qty_cell.numeric_value)) == Decimal("12.25")

        # Replace records how many live rows it deleted.
        replaced = upload(
            client, headers, dataset_id,
            csv_bytes(["Line", "Service date", "Quantity"], [["L9", "01/01/2017", "1"]]),
            mode="replace", confirm_replace=True, expected_deletions=1,
        )
        assert replaced.status_code == 200, replaced.text
        with SessionLocal() as db:
            batch = db.scalar(select(CustomDatasetImport).where(
                CustomDatasetImport.dataset_id == dataset_id,
            ).order_by(CustomDatasetImport.created_at.desc()))
            assert batch.deleted_rows == 1 and batch.inserted_rows == 1


def test_report_sum_reads_typed_cells():
    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="Typed Totals", columns=[
            {"key": "well_name", "label": "Well", "data_type": "text", "is_key": True},
            {"key": "amount", "label": "Amount", "data_type": "number"},
        ])
        dataset_id = dataset["id"]
        for line, amount in (("W1", "45.5"), ("W2", "4.5")):
            created = client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
                "values": {"well_name": line, "amount": amount},
            })
            assert created.status_code == 201, created.text
        source = f"cd:{dataset['slug']}"
        design = _report_design(
            source_table=source, date_basis="NONE", date_column="",
            columns=[
                _column("well", "well_name", label="Well"),
                _column("amt", "amount", label="Amount", data_type="number",
                        aggregate="SUM", show_total=True),
            ],
        )
        definition = client.post("/api/v1/report-builder/definitions", headers=headers, json=design)
        assert definition.status_code == 201, definition.text
        run = client.post(
            f"/api/v1/report-builder/definitions/{definition.json()['id']}/run",
            headers=headers, json={"page_size": 50},
        )
        assert run.status_code == 200, run.text
        body = run.json()
        assert body["total_rows"] == 2
        amounts = sorted(float(row["amt"]) for row in body["rows"])
        assert amounts == [4.5, 45.5]


# ---------------------------------------------------------------------------#
# Package E — import guards, reporting contract, history, isolation
# ---------------------------------------------------------------------------#
def test_import_idempotency_replay_and_stale_preview_rejection():
    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="Guarded Import", columns=COLUMNS)
        dataset_id = dataset["id"]
        content = csv_bytes(
            ["Well", "Spud Date", "Planned Days"],
            [["W1", "14/03/2016", "45"], ["W2", "01/07/2015", "120"]],
        )

        first = upload(client, headers, dataset_id, content, idempotency_key="tok-1")
        assert first.status_code == 200, first.text
        assert first.json()["replayed"] is False
        assert first.json()["imported_rows"] == 2

        # Same token + same payload: original result, no second write.
        replay = upload(client, headers, dataset_id, content, idempotency_key="tok-1")
        assert replay.status_code == 200, replay.text
        assert replay.json()["replayed"] is True
        assert replay.json()["import_id"] == first.json()["import_id"]
        assert replay.json()["imported_rows"] == 2
        assert client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["row_count"] == 2

        # Same token, different payload: refused visibly.
        other = csv_bytes(["Well"], [["W9"]])
        clash = upload(client, headers, dataset_id, other, idempotency_key="tok-1")
        assert clash.status_code == 409 and "token" in clash.text

        # A schema change since preview makes the commit stale.
        preview = upload(client, headers, dataset_id, content, commit=False).json()
        assert preview["schema_version"] >= 1
        schema = client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()
        columns = [
            {key: column[key] for key in (
                "key", "label", "data_type", "required", "is_key", "options",
                "decimals", "is_record_date", "link_target", "semantic",
            ) if key in column}
            for column in schema["columns"]
        ]
        columns.append({"key": "extra", "label": "Extra", "data_type": "text"})
        saved = client.put(f"{BASE}/datasets/{dataset_id}/schema", headers=headers, json={
            "expected_schema_version": client.get(f"{BASE}/datasets/{dataset_id}", headers=headers).json()["schema_version"],
            "columns": columns,
        })
        assert saved.status_code == 200, saved.text
        stale = upload(
            client, headers, dataset_id, csv_bytes(["Well"], [["W3"]]),
            expected_schema_version=preview["schema_version"],
        )
        assert stale.status_code == 409 and "schema changed" in stale.text


def test_replace_requires_the_replace_permission_and_a_valid_file():
    with TestClient(app) as client:
        owner = login(client)
        loader = login(client, email="loader@example.com")
        dataset = make_dataset(client, owner, name="Replace-Guarded", columns=COLUMNS)
        dataset_id = dataset["id"]
        upload(client, owner, dataset_id, csv_bytes(
            ["Well", "Spud Date", "Planned Days"], [["W1", "14/03/2016", "45"]],
        ))
        _, loader_id = _org_and_user("loader@example.com")
        share = client.put(f"{BASE}/datasets/{dataset_id}/grants", headers=owner, json={
            "grants": [{"user_id": loader_id, "level": "write"}],
        })
        assert share.status_code == 200, share.text

        content = csv_bytes(["Well"], [["W2"]])
        denied = upload(
            client, loader, dataset_id, content, mode="replace",
            confirm_replace=True, expected_deletions=1,
        )
        assert denied.status_code == 403 and "custom-data:replace" in denied.text

        # An all-invalid replacement file deletes nothing.
        invalid = csv_bytes(
            ["Well", "Spud Date"], [["Ghost", "not a date"]],
        )
        refused = upload(
            client, owner, dataset_id, invalid, mode="replace",
            confirm_replace=True, expected_deletions=1,
        )
        assert refused.status_code == 409 and "no valid rows" in refused.text
        assert client.get(f"{BASE}/datasets/{dataset_id}", headers=owner).json()["row_count"] == 1


def test_upsert_counts_unchanged_and_retains_mapping():
    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="Counting Import", columns=COLUMNS)
        dataset_id = dataset["id"]
        content = csv_bytes(
            ["Well", "Spud Date", "Planned Days"],
            [["W1", "14/03/2016", "45"], ["W2", "01/07/2015", "120"]],
        )
        assert upload(client, headers, dataset_id, content).status_code == 200

        same = upload(client, headers, dataset_id, content, mode="upsert")
        assert same.status_code == 200, same.text
        body = same.json()
        assert body["unchanged_rows"] == 2
        assert body["updated_rows"] == 0 and body["inserted_rows"] == 0

        history = client.get(f"{BASE}/datasets/{dataset_id}/imports", headers=headers).json()
        latest = history["items"][0]
        assert latest["unchanged_rows"] == 2
        assert latest["mapping"]["Well"] == "well_name"
        assert latest["mapping"]["Planned Days"] == "planned_days"
        assert latest["schema_version"] >= 1


def test_reporting_dictionary_extract_and_tombstones():
    with TestClient(app) as client:
        owner = login(client)
        loader = login(client, email="loader@example.com")
        dataset = make_dataset(client, owner, name="BI Ready", columns=[
            {"key": "well_name", "label": "Well", "data_type": "text", "is_key": True,
             "link_target": "wells"},
            {"key": "spud_date", "label": "Spud Date", "data_type": "date", "is_record_date": True},
            {"key": "planned_days", "label": "Planned Days", "data_type": "number",
             "semantic": "quantity", "unit": "days"},
        ])
        dataset_id = dataset["id"]
        upload(client, owner, dataset_id, csv_bytes(
            ["Well", "Spud Date", "Planned Days"],
            [["W1", "14/03/2016", "45"], ["W2", "01/07/2015", "120"], ["W3", "20/11/2017", "60"]],
        ))

        dictionary = client.get(
            f"{BASE}/datasets/{dataset_id}/reporting/dictionary", headers=owner,
        )
        assert dictionary.status_code == 200, dictionary.text
        body = dictionary.json()
        fields = {field["key"]: field for field in body["fields"]}
        assert fields["spud_date"]["is_record_date"] is True
        assert fields["planned_days"]["unit"] == "days"
        assert fields["planned_days"]["semantic"] == "quantity"
        assert "row_id" in body["system_fields"]

        assert client.get(f"{BASE}/datasets/{dataset_id}/reporting/extract", headers=owner).status_code == 409
        publication = client.put(f"{BASE}/datasets/{dataset_id}/reporting/publication", headers=owner,
                                 json={"publish": True, "expected_schema_version": body["schema_version"]})
        assert publication.status_code == 200, publication.text
        # Bounded paging with the (since, cursor) high-water mark.
        seen: list[dict] = []
        since, cursor, through = "", "", ""
        for _ in range(5):
            page = client.get(
                f"{BASE}/datasets/{dataset_id}/reporting/extract", headers=owner,
                params={"since": since, "cursor": cursor, "through": through, "limit": 2},
            )
            assert page.status_code == 200, page.text
            payload = page.json()
            assert not through or payload["through"] == through
            through = payload["through"]
            seen.extend(payload["rows"])
            since, cursor = payload["next_since"] or "", payload["next_cursor"]
            if not payload["has_more"]:
                break
        assert len(seen) == 3
        w1 = next(row for row in seen if row["well_name"] == "W1")
        assert w1["well_id"] and w1["record_date"] == "2016-03-14"
        assert w1["planned_days"] == 45 and w1["is_deleted"] is False
        assert w1["dataset_slug"] == dataset["slug"]

        # Grants gate the extract too; a delete leaves a tombstone behind.
        assert client.get(
            f"{BASE}/datasets/{dataset_id}/reporting/extract", headers=loader,
        ).status_code == 404
        row_id = w1["row_id"]
        assert client.delete(
            f"{BASE}/datasets/{dataset_id}/rows/{row_id}?expected_revision={w1['revision']}", headers=owner,
        ).status_code == 204
        live = client.get(
            f"{BASE}/datasets/{dataset_id}/reporting/extract", headers=owner,
        ).json()
        assert live["returned"] == 2
        tomb = client.get(
            f"{BASE}/datasets/{dataset_id}/reporting/extract", headers=owner,
            params={"include_deleted": "true"},
        ).json()
        dead = [row for row in tomb["rows"] if row["is_deleted"]]
        assert len(dead) == 1 and dead[0]["row_id"] == row_id
        path = f"{BASE}/datasets/{dataset_id}"
        assert client.put(path, headers=owner, json={"status": "archived"}).is_success
        assert client.get(f"{path}/reporting/extract", headers=owner).status_code == 409
        assert client.put(path, headers=owner, json={"status": "active"}).is_success
        assert client.get(f"{path}/reporting/extract", headers=owner).status_code == 409


def test_row_history_reports_provenance_and_changes():
    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="History Check", columns=[
            {"key": "well_name", "label": "Well", "data_type": "text", "is_key": True},
            {"key": "spud_date", "label": "Spud Date", "data_type": "date", "is_record_date": True},
        ])
        dataset_id = dataset["id"]
        created = client.post(f"{BASE}/datasets/{dataset_id}/rows", headers=headers, json={
            "values": {"well_name": "W1", "spud_date": "2016-03-14"},
        })
        assert created.status_code == 201, created.text
        row_id = created.json()["id"]
        updated = client.put(f"{BASE}/datasets/{dataset_id}/rows/{row_id}", headers=headers, json={
            "expected_revision": created.json()["revision"],
            "values": {"well_name": "W1", "spud_date": "2016-03-15"},
        })
        assert updated.status_code == 200, updated.text

        history = client.get(f"{BASE}/datasets/{dataset_id}/rows/{row_id}/history", headers=headers)
        assert history.status_code == 200, history.text
        body = history.json()
        assert body["revision"] == 2
        assert body["record_date"] == "2016-03-15"
        actions = {entry["action"] for entry in body["entries"]}
        assert {"create", "update"} <= actions

        south = login(client, email="south@example.com", organization="south")
        assert client.get(
            f"{BASE}/datasets/{dataset_id}/rows/{row_id}/history", headers=south,
        ).status_code == 404


def test_historical_rows_never_write_master_data():
    from sqlalchemy import func

    from app.models import Block, Rig, Well

    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, name="Isolation Check", columns=[
            {"key": "well_name", "label": "Well", "data_type": "text", "is_key": True,
             "link_target": "wells"},
            {"key": "rig_name", "label": "Rig", "data_type": "text", "link_target": "rigs"},
            {"key": "planned_days", "label": "Planned Days", "data_type": "number"},
        ])
        dataset_id = dataset["id"]

        def counts():
            with SessionLocal() as db:
                org = db.scalar(select(Organization).where(Organization.slug == "north"))
                return (
                    db.scalar(select(func.count()).select_from(Well).where(Well.organization_id == org.id)),
                    db.scalar(select(func.count()).select_from(Rig).where(Rig.organization_id == org.id)),
                    db.scalar(select(func.count()).select_from(Block).where(Block.organization_id == org.id)),
                )

        before = counts()
        upload(client, headers, dataset_id, csv_bytes(
            ["Well", "Rig", "Planned Days"],
            [["Brand New Well", "Brand New Rig", "30"], ["W1", "NR1", "45"]],
        ))
        matched = client.post(
            f"{BASE}/datasets/{dataset_id}/match", headers=headers, json={"column": "well_name"},
        )
        assert matched.status_code == 200, matched.text
        assert counts() == before
        with SessionLocal() as db:
            ghost = db.scalar(select(Well).where(Well.well_name == "Brand New Well"))
            assert ghost is None
            ghost_rig = db.scalar(select(Rig).where(Rig.rig_name == "Brand New Rig"))
            assert ghost_rig is None


def test_replacement_is_atomic_stale_safe_and_recoverable(monkeypatch):
    from app.services import custom_data_import as imports
    from app.models import CustomDatasetRow

    with TestClient(app) as client:
        headers = login(client)
        dataset_id = make_dataset(client, headers, columns=COLUMNS)["id"]
        path = f"{BASE}/datasets/{dataset_id}"
        def grid():
            return client.post(f"{path}/rows/query", headers=headers, json={}).json()["items"]
        def file(*rows):
            return csv_bytes(["Well", "Planned Days"], rows)
        def preview(content):
            return upload(client, headers, dataset_id, content, commit=False).json()
        def replace(content, review):
            return upload(client, headers, dataset_id, content, mode="replace", confirm_replace=True,
                          expected_deletions=review["live_rows"], expected_schema_version=review["schema_version"],
                          idempotency_key=review["replacement_token"])

        upload(client, headers, dataset_id, file(["A", "1"], ["B", "2"]))
        old, deleted = grid()
        assert client.delete(f"{path}/rows/{deleted['id']}?expected_revision={deleted['revision']}", headers=headers).is_success
        bad = file(["C", "3"], ["D", "bad"])
        assert replace(bad, preview(bad)).status_code == 409
        assert grid()[0]["id"] == old["id"]
        content = file(["C", "4"])
        review = preview(content)
        assert replace(file(["C", "5"]), review).status_code == 409
        with monkeypatch.context() as patch:
            patch.setattr(imports, "PREVIEW_SECONDS", -1)
            assert replace(content, review).status_code == 409
        assert client.put(f"{path}/rows/{old['id']}", headers=headers,
                            json={"expected_revision": old["revision"], "values": {"remarks": "edited"}}).is_success
        assert replace(content, review).status_code == 409
        review = preview(content)
        success = replace(content, review)
        assert success.status_code == 200, success.text
        assert replace(content, review).json()["replayed"]
        assert grid()[0]["values"]["well_name"] == "C"
        restore = f"{path}/imports/{success.json()['import_id']}/restore"
        assert client.get(f"{path}/imports", headers=headers).json()["items"][0]["recoverable"]
        result = client.post(restore, headers=headers)
        assert result.status_code == 200, result.text
        assert client.post(restore, headers=headers).status_code == 409
        assert replace(content, review).status_code == 409
        assert len(grid()) == 1 and grid()[0]["id"] == old["id"]
        assert grid()[0]["values"]["remarks"] == "edited"
        with SessionLocal() as db:
            assert db.get(CustomDatasetRow, deleted["id"]).is_deleted
        again = replace(content, preview(content)).json()
        assert client.put(f"{path}/rows/{grid()[0]['id']}", headers=headers,
                            json={"expected_revision": grid()[0]["revision"], "values": {"remarks": "later"}}).is_success
        assert not any(item["recoverable"] for item in client.get(f"{path}/imports", headers=headers).json()["items"])
        assert client.post(f"{path}/imports/{again['import_id']}/restore", headers=headers).status_code == 409
        assert grid()[0]["values"]["remarks"] == "later"


def test_paste_lifecycle_and_revision_guards():
    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, columns=[{**COLUMNS[0], "link_target": "wells"}, *COLUMNS[1:]])
        path = f"{BASE}/datasets/{dataset['id']}"
        payload = {"expected_schema_version": dataset["schema_version"], "token": "clipboard-123456",
                   "rows": [{"well_name": "A", "planned_days": "1.12345678"},
                            {"well_name": "B", "planned_days": "bad"}]}

        def paste():
            return client.post(f"{path}/rows/paste", headers=headers, json=payload)

        assert paste().status_code == 409
        assert client.get(path, headers=headers).json()["row_count"] == 0
        payload["rows"][1]["planned_days"] = "0"
        result = paste()
        assert result.status_code == 200, result.text
        assert paste().json()["replayed"]
        assert client.get(path, headers=headers).json()["row_count"] == 2
        import io
        from openpyxl import load_workbook

        query = {"search": "A", "page_size": 1}
        printed = client.post(f"{path}/export/print", headers=headers, json=query)
        assert printed.status_code == 200 and len(printed.json()) == 1
        assert printed.json()[0]["values"]["planned_days"] == 1.12345678
        csv = client.get(f"{path}/export/csv", headers=headers, params={"q": json.dumps(query)})
        assert "1.12345678" in csv.text and len(csv.text.splitlines()) == 2
        excel = client.get(f"{path}/export/xlsx", headers=headers, params={"q": json.dumps(query)})
        assert load_workbook(io.BytesIO(excel.content)).active["C2"].value == 1.12345678
        row = client.post(f"{path}/rows/query", headers=headers, json={}).json()["items"][0]
        url = f"{path}/rows/{row['id']}"
        assert client.put(url, headers=headers, json={"values": {"remarks": "missing revision"}}).status_code == 409
        assert client.delete(url, headers=headers, params={"expected_revision": 9}).status_code == 409
        assert client.delete(url, headers=headers, params={"expected_revision": row["revision"]}).status_code == 204
        deleted = client.post(f"{path}/rows/query", headers=headers, json={"deleted_only": True}).json()
        assert deleted["total"] == 1 and deleted["items"][0]["id"] == row["id"]
        assert client.post(f"{url}/restore?expected_revision=1", headers=headers).status_code == 409
        assert client.put(path, headers=headers, json={"status": "archived"}).is_success
        assert paste().status_code == 409
        assert client.post(f"{path}/match", headers=headers, json={"column": "well_name"}).status_code == 409
        assert client.put(path, headers=headers, json={"name": "changed", "status": "active"}).status_code == 409
        assert client.put(path, headers=headers, json={"status": "active"}).is_success
        assert client.put(path, headers=headers, json={"status": "draft"}).status_code == 409


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="Requires row-level locking")
def test_parallel_grid_updates_commit_exactly_one_revision():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from fastapi import HTTPException

    from app.models import CustomDatasetRow
    from app.schemas.custom_data import RowIn
    from app.services.custom_data import update_row

    with TestClient(app) as client:
        headers = login(client)
        dataset = make_dataset(client, headers, columns=COLUMNS)
        created = client.post(f"{BASE}/datasets/{dataset['id']}/rows", headers=headers, json={
            "values": {"well_name": "Concurrent"},
        })
        assert created.status_code == 201
        row = created.json()
        _, actor_id = _org_and_user()
        gate = Barrier(2)

        def save(note):
            with SessionLocal() as db:
                user = db.get(User, actor_id)
                edit = RowIn(expected_revision=row["revision"], values={"remarks": note})
                gate.wait(timeout=15)
                try:
                    return update_row(db, user, dataset["id"], row["id"], edit)["revision"]
                except HTTPException as error:
                    assert error.status_code == 409 and "revision" in error.detail
                    return 409

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(save, ["first", "second"])) == [row["revision"] + 1, 409]
        with SessionLocal() as db:
            saved = db.get(CustomDatasetRow, row["id"])
            assert saved.revision == row["revision"] + 1
            assert saved.data["remarks"] in {"first", "second"}
