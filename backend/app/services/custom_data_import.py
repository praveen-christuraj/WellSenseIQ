"""The upload pipeline: parse → map → validate → commit (§5.3).

The file is sent twice — once to **preview** (mapping suggestions, counts,
per-cell errors, a sample) and once to **commit** — so no temp file ever sits
on the server and the commit can re-validate against the final mapping. The
commit is one transaction: batch record, rows, link matching, row count; a
failure rolls back all of it and nothing is written twice.

Modes:

* **append** — add rows; a row whose key already exists is skipped and reported;
* **update** — only rows whose key matches an existing row are updated (the
  file's mapped columns overlay the stored values);
* **upsert** — update matches, append the rest;
* **replace** — clear the dataset, then load the file (two-step confirmed by
  the caller).
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import secrets
import time
import io
import json
import re
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.spreadsheets import safe_csv_cell
from app.models import CustomDataset, CustomDatasetImport, CustomDatasetRow
from app.models.custom_data import MAX_ERROR_SNAPSHOT, MAX_ROWS_PER_DATASET, MAX_ROWS_PER_IMPORT
from app.services import audit
from app.services.custom_data import (
    _business_key_for,
    _columns_of,
    _commit,
    _dataset_or_404,
    _json_values,
    _require_editable,
    _require_replace_right,
    _sync_row_links,
    _typed_row_values,
    _write_cells,
    actor_name,
    coerce_value,
    refresh_links_core,
    validate_values,
)

SAMPLE_ROWS = 10
HEADER_ALIASES = {
    # Common spellings in the legacy workbooks → dataset column keys.
    "well": "well_name", "wellname": "well_name", "well name": "well_name",
    "well_name": "well_name", "uwn": "well_name",
    "rig": "rig_name", "rigname": "rig_name", "rig name": "rig_name",
    "block": "block_name", "blockname": "block_name", "block name": "block_name",
    "oml": "block_name", "omon": "block_name",
    "spud": "spud_date", "spud date": "spud_date", "spud_date": "spud_date",
    "spudded": "spud_date",
    "planned days": "planned_days", "plan days": "planned_days", "pl. days": "planned_days",
    "actual days": "actual_days", "act. days": "actual_days",
    "npt days": "npt_days", "upa days": "upa_days",
    "npt cost": "npt_cost_usd", "npt cost ($)": "npt_cost_usd", "npt_cost": "npt_cost_usd",
    "upa cost": "upa_cost_usd", "upa cost ($)": "upa_cost_usd", "upa_cost": "upa_cost_usd",
    "remarks": "remarks", "comment": "remarks", "comments": "remarks",
    "month": "month", "period start": "period_start", "period end": "period_end",
}


def _normalise_header(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").strip().lower()).strip()


def _read_file(filename: str, content: bytes) -> tuple[list[str], list[dict]]:
    """(headers, rows) for an .xlsx or .csv upload; rows are header-keyed dicts."""
    from app.core.file_safety import checked_rows, detected_mime
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".csv")):
        detected_mime(filename, content)
    if name.endswith(".csv"):
        text = None
        for encoding in ("utf-8-sig", "utf-8", "latin-1"):
            try:
                text = content.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise HTTPException(status_code=409, detail="This CSV file's encoding could not be read.")
        reader = checked_rows(csv.reader(io.StringIO(text)), MAX_ROWS_PER_IMPORT + 1, 200)
        try:
            raw_headers = next(reader)
        except StopIteration:
            raise HTTPException(status_code=409, detail="The file contains no header row.") from None
        headers = _dedupe([str(header).strip() for header in raw_headers])
        rows = []
        for raw in reader:
            if any(cell.strip() for cell in raw[len(headers):]):
                raise HTTPException(422, "CSV row contains data beyond the header.")
            if not any(str(cell).strip() for cell in raw):
                continue
            rows.append({
                headers[index]: (raw[index] if index < len(raw) else "")
                for index in range(len(headers))
            })
            if len(rows) > MAX_ROWS_PER_IMPORT:
                break
    elif name.endswith(".xlsx"):
        from openpyxl import load_workbook

        try:
            workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False, keep_links=False)
        except Exception as error:  # noqa: BLE001 - openpyxl raises many shapes
            raise HTTPException(status_code=409, detail="This workbook could not be read. Use a plain .xlsx file.") from error
        try:
            sheet = workbook.worksheets[0]
            def values_only():
                for cells in sheet.iter_rows():
                    if any(cell.data_type in {"f", "e"} for cell in cells):
                        raise HTTPException(422, "Replace formulas and spreadsheet errors with reviewed values.")
                    yield tuple(cell.value for cell in cells)

            iterator = checked_rows(values_only(), MAX_ROWS_PER_IMPORT + 1, 200)
            try:
                raw_headers = next(iterator)
            except StopIteration:
                raise HTTPException(status_code=409, detail="The file contains no header row.") from None
            headers = _dedupe([str(header).strip() if header is not None else "" for header in raw_headers])
            rows = []
            for raw in iterator:
                if any(cell not in (None, "") for cell in raw[len(headers):]):
                    raise HTTPException(422, "Spreadsheet row contains data beyond the header.")
                values = list(raw) + [""] * (len(headers) - len(raw))
                if not any(cell not in (None, "") for cell in values[:len(headers)]):
                    continue
                rows.append({
                    headers[index]: _cell_text(values[index])
                    for index in range(len(headers))
                })
                if len(rows) > MAX_ROWS_PER_IMPORT:
                    break
        finally:
            workbook.close()
    else:
        raise HTTPException(status_code=409, detail="Use an .xlsx or .csv file. Legacy .xls workbooks are not accepted.")
    if len(rows) > MAX_ROWS_PER_IMPORT:
        raise HTTPException(
            status_code=409,
            detail=f"One import holds at most {MAX_ROWS_PER_IMPORT:,} rows. Split the file and import it in parts.",
        )
    if not rows:
        raise HTTPException(status_code=409, detail="The file contains no data rows.")
    return headers, rows


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return value.isoformat(sep=" ") if value.time() != datetime.min.time() else value.date().isoformat()
    return str(value)


def _dedupe(headers: list[str]) -> list[str]:
    result = [header or f"column_{index + 1}" for index, header in enumerate(headers)]
    if len(result) != len(set(result)):
        raise HTTPException(422, "Use unique spreadsheet headers before mapping columns.")
    return result


def auto_map(headers: list[str], columns: list) -> dict[str, str]:
    """header → column key. Every header appears; unmatched headers are ''."""
    by_key = {column.key.lower(): column.key for column in columns}
    by_label = {_normalise_header(column.label): column.key for column in columns}
    by_norm_key = {_normalise_header(column.key): column.key for column in columns}
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for header in headers:
        norm = _normalise_header(header)
        candidate = (
            by_label.get(norm)
            or by_norm_key.get(norm)
            or by_key.get(str(header).strip().lower())
            or HEADER_ALIASES.get(norm)
            or HEADER_ALIASES.get(str(header).strip().lower())
        )
        if candidate and candidate not in used:
            mapping[header] = candidate
            used.add(candidate)
        else:
            mapping[header] = ""
    return mapping


def _guess_date_order(rows: list[dict], headers: list[str]) -> str:
    dmy = mdy = iso = 0
    pattern = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})$")
    for row in rows[:200]:
        for header in headers:
            match = pattern.match(str(row.get(header, "")).strip())
            if not match:
                continue
            first, second = int(match.group(1)), int(match.group(2))
            if first > 12:
                dmy += 1
            elif second > 12:
                mdy += 1
            else:
                iso += 1
    if dmy >= mdy and dmy >= iso and dmy > 0:
        return "dmy"
    if mdy > dmy and mdy > iso:
        return "mdy"
    return "dmy"


def _mapped_values(row: dict, mapping: dict[str, str]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for header, key in mapping.items():
        if key:
            values[key] = row.get(header, "")
    return values


def _validate_file(
    columns: list,
    rows: list[dict],
    mapping: dict[str, str],
    *,
    date_order: str,
    key_strict: bool,
) -> tuple[list[dict], list[dict], int, dict]:
    """Validate every row. Returns (valid, errors, duplicate_count, key_index)."""
    by_key = {column.key: column for column in columns}
    unknown = [key for key in mapping.values() if key and key not in by_key]
    if unknown:
        raise HTTPException(status_code=409, detail=f"Mapping refers to unknown columns: {', '.join(sorted(set(unknown)))}.")
    key_columns = [column for column in columns if column.is_key]
    valid: list[dict] = []
    errors: list[dict] = []
    duplicates = 0
    seen_keys: dict[tuple, int] = {}
    for index, row in enumerate(rows, start=1):
        mapped = _mapped_values(row, mapping)
        clean, problems = validate_values(columns, mapped, partial=True, date_order=date_order)
        if problems:
            for key, problem in problems.items():
                errors.append({
                    "row": index,
                    "column": key,
                    "label": by_key[key].label if key in by_key else key,
                    "value": str(mapped.get(key, ""))[:80],
                    "problem": problem,
                })
            continue
        missing = [column.label for column in columns if column.required and clean.get(column.key) in (None, "")]
        if missing:
            errors.append({
                "row": index,
                "column": "",
                "label": ", ".join(missing),
                "value": "",
                "problem": "Required" if len(missing) == 1 else f"Required: {', '.join(missing)}",
            })
            continue
        if key_strict and key_columns:
            signature = _key_signature(key_columns, clean)
            if signature is not None:
                if signature in seen_keys:
                    duplicates += 1
                    errors.append({
                        "row": index,
                        "column": key_columns[0].key,
                        "label": " / ".join(column.label for column in key_columns),
                        "value": " / ".join(str(clean.get(column.key, "")) for column in key_columns)[:80],
                        "problem": f"Duplicate of row {seen_keys[signature]} in this file",
                    })
                    continue
                seen_keys[signature] = index
        valid.append({"row": index, "clean": clean})
    return valid, errors, duplicates, seen_keys


def _key_signature(key_columns: list, clean: dict) -> tuple | None:
    values = []
    for column in key_columns:
        value = clean.get(column.key)
        if value in (None, ""):
            return None
        values.append(str(value).lower() if column.data_type in {"text", "select"} else value)
    return tuple(values)


PREVIEW_SECONDS = 15 * 60


def _state(db, dataset):
    """Bind a review to the exact row versions, including deleted and linked records."""
    row = CustomDatasetRow
    digest = hashlib.sha256(f"{dataset.id}:{dataset.schema_version}".encode())
    count = 0
    query = select(row.id, row.revision, row.updated_at, row.is_deleted, row.retired_by_import,
                   row.import_batch_id, row.well_id, row.rig_id, row.block_id).where(
        row.organization_id == dataset.organization_id, row.dataset_id == dataset.id,
    ).order_by(row.id).execution_options(yield_per=500)
    for values in db.execute(query):
        count += int(not values.is_deleted)
        digest.update(json.dumps(list(values), default=str).encode())
    return digest.hexdigest(), count


def _replacement_token(user, dataset, digest, mapping, order, state, prefix=None):
    prefix = prefix or f"{int(time.time())}.{secrets.token_hex(12)}"
    message = json.dumps(["replace-v1", prefix, user.organization_id, user.id, dataset.id,
                          state, digest, mapping, order], sort_keys=True).encode()
    signature = hmac.new(get_settings().secret_key.encode(), message, hashlib.sha256).hexdigest()
    return f"{prefix}.{signature}"


def _check_review(db, user, dataset, payload, mapping, content, token):
    state, count = _state(db, dataset)
    if payload.expected_deletions != count:
        raise HTTPException(409, f"Preview again and confirm the current count of {count} live rows.")
    if not re.fullmatch(r"[0-9]{10}\.[a-f0-9]{24}\.[a-f0-9]{64}", token):
        raise HTTPException(409, "Preview this replacement before confirming it.")
    issued = int(token.split(".")[0])
    if not 0 <= time.time() - issued <= PREVIEW_SECONDS:
        raise HTTPException(409, "The replacement preview expired. Preview again.")
    expected = _replacement_token(user, dataset, hashlib.sha256(content).hexdigest(),
                                  mapping, payload.date_order, state, token.rsplit(".", 1)[0])
    if payload.expected_schema_version is None or not hmac.compare_digest(token, expected):
        raise HTTPException(409, "The dataset, file or mapping changed. Review a fresh preview.")
    return datetime.fromtimestamp(issued + PREVIEW_SECONDS, timezone.utc)


def _retire(db, dataset, user, batch_id):
    stamp = datetime.now(timezone.utc)
    row = CustomDatasetRow
    result = db.execute(update(row).where(
        row.organization_id == user.organization_id, row.dataset_id == dataset.id,
        row.is_deleted.is_(False),
    ).values(is_deleted=True, deleted_at=stamp, updated_at=stamp, updated_by=actor_name(user),
             revision=row.revision + 1, retired_by_import=batch_id))
    return result.rowcount


def restore_replacement(db, user, dataset_id, batch_id, request=None):
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    _require_editable(dataset)
    _require_replace_right(user)
    batch = db.scalar(select(CustomDatasetImport).where(
        CustomDatasetImport.organization_id == user.organization_id,
        CustomDatasetImport.dataset_id == dataset.id, CustomDatasetImport.id == batch_id,
    ).with_for_update())
    if batch is None:
        raise HTTPException(404, "Import not found.")
    if batch.mode != "replace" or batch.status != "committed" or not batch.recovery_state:
        raise HTTPException(409, "This batch has no available recovery point.")
    state, count = _state(db, dataset)
    if state != batch.recovery_state or count != batch.imported_rows:
        raise HTTPException(409, "Rows or schema changed after replacement. Restore would overwrite later work.")
    # Release live business keys before reviving the original stable row IDs.
    _retire(db, dataset, user, batch.id)
    row = CustomDatasetRow
    restored = db.execute(update(row).where(
        row.organization_id == user.organization_id, row.dataset_id == dataset.id,
        row.retired_by_import == batch.id, row.is_deleted.is_(True),
        row.import_batch_id.is_distinct_from(batch.id),
    ).values(is_deleted=False, deleted_at=None, retired_by_import=None, updated_by=actor_name(user),
             updated_at=datetime.now(timezone.utc), revision=row.revision + 1)).rowcount
    if restored != batch.deleted_rows:
        db.rollback()
        raise HTTPException(409, "Recovery row count changed. Nothing was restored.")
    dataset.row_count = restored
    dataset.updated_by = actor_name(user)
    batch.status = "rolled_back"
    audit.record(db, organization_id=user.organization_id, actor=user, action="restore",
                 entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
                 summary=f"Restored {restored} original rows from replacement {batch.id}. Retired {count} new rows.",
                 request=request)
    _commit(db)
    return {"restored_rows": restored, "retired_rows": count}


def preview(
    db: Session,
    user: Any,
    dataset_id: str,
    filename: str,
    content: bytes,
    date_order: str = "",
    mapping: dict[str, str] | None = None,
) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id)
    _require_editable(dataset)
    columns = _columns_of(db, dataset)
    headers, rows = _read_file(filename, content)
    # An explicit mapping means the caller has reviewed the header table; an
    # empty one (the default) auto-maps, which is what a first look should do.
    mapping = mapping or auto_map(headers, columns)
    mapping = {header: mapping.get(header, "") for header in headers}
    order = date_order or _guess_date_order(rows, headers)
    valid, errors, duplicates, _ = _validate_file(columns, rows, mapping, date_order=order, key_strict=True)
    last = db.scalar(
        select(CustomDatasetImport)
        .where(
            CustomDatasetImport.dataset_id == dataset.id,
            CustomDatasetImport.status == "committed",
        )
        .order_by(CustomDatasetImport.created_at.desc())
        .limit(1)
    )
    digest = hashlib.sha256(content).hexdigest()
    warning = ""
    if last is not None and last.file_sha256 and last.file_sha256 == digest:
        warning = (
            f"{filename} is identical to the file imported on {last.created_at:%d %b %Y}. "
            "Importing it again in Append mode will duplicate every row — use Update by key instead."
        )
    sample = [
        {"row": item["row"], "values": item["clean"]}
        for item in valid[:SAMPLE_ROWS]
    ]
    state, count = _state(db, dataset)
    token = _replacement_token(user, dataset, digest, mapping, order, state)
    return {
        "replacement_token": token,
        "file_name": filename,
        "file_size": len(content),
        "file_sha256": digest,
        "headers": headers,
        "mapping": mapping,
        "total_rows": len(rows),
        "valid_rows": len(valid),
        "error_rows": len({error["row"] for error in errors}),
        "duplicate_rows": duplicates,
        "errors": errors[:MAX_ERROR_SNAPSHOT],
        "sample": sample,
        "date_order": order,
        "same_file_warning": warning,
        "schema_version": dataset.schema_version,
        "live_rows": count,
    }


def _canonical(column, value):
    """Comparison form for unchanged-row detection across storage shapes."""
    if value is None or value == "":
        return None
    if column.data_type == "number":
        try:
            return Decimal(str(value)).normalize()
        except (InvalidOperation, ValueError):
            return str(value)
    if column.data_type == "boolean":
        return bool(value)
    if column.data_type == "date":
        return str(value)[:10]
    if column.data_type == "datetime":
        return str(value).replace("T", " ")[:19]
    return str(value)


def _payload_fingerprint(user: Any, dataset: CustomDataset, payload: Any, mapping: dict, content: bytes) -> str:
    """Binds the idempotency token to actor, tenant, dataset and payload."""
    material = "|".join([
        str(getattr(user, "id", "") or ""),
        str(user.organization_id),
        str(dataset.id),
        payload.mode,
        payload.date_order,
        hashlib.sha256(content).hexdigest(),
        json.dumps(mapping, sort_keys=True, default=str),
    ])
    if payload.mode == "replace":
        material += f"|{payload.expected_schema_version}|{payload.expected_deletions}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _replayed_result(batch: CustomDatasetImport) -> dict:
    snapshot = batch.error_snapshot if isinstance(batch.error_snapshot, dict) else {}
    errors = snapshot.get("errors", []) if snapshot else []
    return {
        "import_id": batch.id,
        "mode": batch.mode,
        "status": batch.status,
        "total_rows": batch.total_rows,
        "imported_rows": batch.imported_rows,
        "skipped_rows": batch.skipped_rows,
        "errors": errors,
        "duplicates": len({e["row"] for e in errors if "Duplicate" in e.get("problem", "")}),
        "links_matched": int(snapshot.get("links_matched", 0)) if snapshot else 0,
        "same_file_warning": "",
        "inserted_rows": batch.inserted_rows or 0,
        "updated_rows": batch.updated_rows or 0,
        "unchanged_rows": batch.unchanged_rows or 0,
        "conflict_rows": batch.conflict_rows or 0,
        "deleted_rows": batch.deleted_rows or 0,
        "replayed": True,
    }


def commit(db, user, dataset_id, filename, content, payload, request=None, *, clipboard=False):
    try:
        return _commit_import(db, user, dataset_id, filename, content, payload, request, clipboard=clipboard)
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "Conflicting keys or import token. No changes saved.") from error
    except Exception:
        db.rollback()
        raise


def _commit_import(
    db: Session,
    user: Any,
    dataset_id: str,
    filename: str,
    content: bytes,
    payload: Any,
    request: Any = None,
    *, clipboard: bool = False,
) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    _require_editable(dataset)
    if payload.mode not in {"append", "update", "upsert", "replace"}:
        raise HTTPException(status_code=409, detail=f"{payload.mode!r} is not an import mode.")
    if payload.mode == "replace":
        _require_replace_right(user)
        if not getattr(payload, "confirm_replace", False):
            raise HTTPException(
                status_code=409,
                detail="Confirm archival of all current rows before replacing them.",
            )
    columns = _columns_of(db, dataset)
    key_columns = [column for column in columns if column.is_key]
    if payload.mode in {"update", "upsert"} and not key_columns:
        raise HTTPException(
            status_code=409,
            detail="Update by key and Upsert need a key column. Mark one in the designer first (the key column(s) identify a row across imports).",
        )
    headers, rows = _read_file(filename, content)
    if payload.mapping:
        mapping = {header: key for header, key in payload.mapping.items() if header in set(headers)}
        for header in headers:
            mapping.setdefault(header, "")
    else:
        # No mapping sent → the same suggestions the preview showed.
        mapping = auto_map(headers, columns)

    # Idempotent replay: the same token + payload returns the original result
    # without touching a row twice; the same token on a different payload is
    # a client bug and is refused visibly.
    fingerprint = _payload_fingerprint(user, dataset, payload, mapping, content)
    idempotency_key = (getattr(payload, "idempotency_key", "") or "").strip()
    if idempotency_key:
        prior = db.scalar(select(CustomDatasetImport).where(
            CustomDatasetImport.organization_id == user.organization_id,
            CustomDatasetImport.dataset_id == dataset.id,
            CustomDatasetImport.idempotency_key == idempotency_key,
        ))
        if prior is not None:
            if prior.status == "rolled_back":
                raise HTTPException(409, "This replacement was undone. Start a fresh preview.")
            if prior.payload_fingerprint != fingerprint:
                raise HTTPException(
                    status_code=409,
                    detail="This import token was already used for a different file or mapping. Start a new import.",
                )
            return _replayed_result(prior)

    # Stale preview: the schema moved since the loader reviewed the file.
    expected_version = getattr(payload, "expected_schema_version", None)
    if expected_version is not None and int(expected_version) != int(dataset.schema_version):
        raise HTTPException(
            status_code=409,
            detail=(
                f"The dataset schema changed since this file was previewed "
                f"(version {expected_version} → {dataset.schema_version}). Preview the file again."
            ),
        )

    valid, errors, _, _ = _validate_file(
        columns, rows, mapping, date_order=payload.date_order, key_strict=True
    )
    expires = None
    if payload.mode == "replace":
        if not valid:
            raise HTTPException(409, "The replacement file has no valid rows. Nothing was changed.")
        targets = [v for v in mapping.values() if v]
        if not targets or len(set(targets)) != len(targets):
            raise HTTPException(409, "Map at least one field and use each destination only once.")
        if any(not any(v not in (None, "") for v in item["clean"].values()) or
               (key_columns and not _business_key_for(item["clean"], columns)) for item in valid):
            raise HTTPException(409, "Replacement contains an empty mapped record or incomplete business key.")
        expires = _check_review(db, user, dataset, payload, mapping, content, idempotency_key)
    atomic = payload.mode == "replace" or payload.error_policy == "block"
    if atomic and errors:
        raise HTTPException(
            status_code=409,
            detail={
                "message": f"{len({e['row'] for e in errors})} row(s) have problems and the import was blocked.",
                "errors": errors[:50],
            },
        )
    projected = dataset.row_count + (len(valid) if payload.mode in {"append", "upsert", "replace"} else 0)
    if payload.mode == "replace":
        projected = len(valid)
    if payload.mode == "update":
        projected = dataset.row_count
    if projected > MAX_ROWS_PER_DATASET:
        raise HTTPException(
            status_code=409,
            detail=f"{dataset.name} would pass its {MAX_ROWS_PER_DATASET:,}-row limit. Split the file.",
        )

    batch = CustomDatasetImport(
        organization_id=user.organization_id,
        dataset_id=dataset.id,
        mode=payload.mode,
        file_name=filename[:255],
        file_size=len(content),
        file_sha256=hashlib.sha256(content).hexdigest(),
        status="committed",
        schema_version=dataset.schema_version,
        mapping={**mapping, "__date_order__": payload.date_order},
        idempotency_key=idempotency_key or None,
        payload_fingerprint=fingerprint, preview_expires_at=expires,
        created_by=actor_name(user),
        committed_at=datetime.now(timezone.utc),
    )
    db.add(batch)
    db.flush()

    # Rows the validator rejected are skipped too — they never reach the loop.
    inserted = updated = unchanged = 0
    skipped = len(rows) - len(valid)
    insert_errors = list(errors)

    deleted_rows = 0
    if payload.mode == "replace":
        deleted_rows = _retire(db, dataset, user, batch.id)
        if deleted_rows != payload.expected_deletions:
            raise HTTPException(409, "The dataset changed during replacement. Preview again.")
        dataset.row_count = 0

    existing_index: dict[str, str] = {}
    if payload.mode in {"update", "upsert", "append"}:
        for row_id, business_key, legacy_data in db.execute(
            select(CustomDatasetRow.id, CustomDatasetRow.business_key, CustomDatasetRow.data)
            .where(
                CustomDatasetRow.dataset_id == dataset.id,
                CustomDatasetRow.is_deleted.is_(False),
            ).execution_options(yield_per=1000)
        ).all():
            signature = business_key or _business_key_for(dict(legacy_data or {}), columns)
            if signature is not None:
                existing_index.setdefault(signature, row_id)

    next_no = int(db.scalar(
        select(func.max(CustomDatasetRow.row_no)).where(CustomDatasetRow.dataset_id == dataset.id)
    ) or 0) + 1

    link_stats = {"matched": 0, "ambiguous": 0, "unmatched": 0}
    for item in valid:
        clean = item["clean"]
        signature = _business_key_for(clean, columns) if key_columns else None
        target_id = existing_index.get(signature) if signature is not None else None
        if target_id is not None and payload.mode in {"update", "upsert"}:
            row = db.get(CustomDatasetRow, target_id)
            if row is None:  # pragma: no cover - index built from live rows
                skipped += 1
                continue
            existing_values = dict(_typed_row_values(db, [row], columns).get(row.id, {}))
            merged = dict(existing_values)
            merged.update(clean)
            merged_clean, merge_errors = validate_values(columns, merged, partial=True, date_order=payload.date_order)
            if not merge_errors and all(
                _canonical(column, merged_clean.get(column.key)) == _canonical(column, existing_values.get(column.key))
                for column in columns
            ):
                unchanged += 1
                continue
            if merge_errors:
                skipped += 1
                insert_errors.append({
                    "row": item["row"], "column": next(iter(merge_errors)), "label": "",
                    "value": "", "problem": next(iter(merge_errors.values())),
                })
                continue
            row.data = _json_values(merged_clean)
            row.revision = int(row.revision or 1) + 1
            row.updated_by = actor_name(user)
            row.import_batch_id = batch.id
            db.flush()
            _write_cells(db, dataset, row, merged_clean, columns, flush=False)
            updated += 1
            continue
        if target_id is not None and payload.mode == "append":
            skipped += 1
            insert_errors.append({
                "row": item["row"],
                "column": key_columns[0].key if key_columns else "",
                "label": " / ".join(column.label for column in key_columns),
                "value": " / ".join(str(clean.get(column.key, "")) for column in key_columns)[:80],
                "problem": "A row with this key already exists — use Update by key",
            })
            continue
        if payload.mode == "update":
            skipped += 1
            insert_errors.append({
                "row": item["row"],
                "column": key_columns[0].key if key_columns else "",
                "label": " / ".join(column.label for column in key_columns),
                "value": " / ".join(str(clean.get(column.key, "")) for column in key_columns)[:80],
                "problem": "No existing row matches this key",
            })
            continue
        row = CustomDatasetRow(
            organization_id=user.organization_id,
            dataset_id=dataset.id,
            row_no=next_no,
            data=_json_values(clean),
            import_batch_id=batch.id,
            created_by=actor_name(user),
            updated_by=actor_name(user),
        )
        db.add(row)
        db.flush()
        row.source_file_row = item["row"]
        _write_cells(db, dataset, row, clean, columns, flush=False)
        if clipboard:
            # Create-only paste must never rematch existing records.
            for key, count in _sync_row_links(db, user, dataset, columns, row).items():
                link_stats[key] += count
        next_no += 1
        inserted += 1
    db.flush()

    if atomic and (skipped or insert_errors):
        raise HTTPException(409, "One or more rows conflicted or failed validation. No changes saved.")
    imported = inserted + updated
    batch.total_rows = len(rows)
    batch.imported_rows = imported
    batch.skipped_rows = skipped
    batch.inserted_rows = inserted
    batch.updated_rows = updated
    batch.unchanged_rows = unchanged
    batch.deleted_rows = deleted_rows
    batch.conflict_rows = len({
        e["row"] for e in insert_errors
        if "already exists" in e["problem"] or "No existing row" in e["problem"] or "Duplicate" in e["problem"]
    })
    batch.error_snapshot = {
        "errors": insert_errors[:MAX_ERROR_SNAPSHOT],
        "error_rows": len({e["row"] for e in insert_errors}),
        "date_order": payload.date_order,
        "links_matched": 0,  # filled in after the matching pass below
    }

    # Row count straight from the table — correct after replace/update/delete.
    dataset.row_count = int(db.scalar(
        select(func.count()).select_from(CustomDatasetRow).where(
            CustomDatasetRow.dataset_id == dataset.id,
            CustomDatasetRow.is_deleted.is_(False),
        )
    ) or 0)
    dataset.updated_by = actor_name(user)
    if dataset.status == "draft":
        dataset.status = "active"

    link_columns = [column for column in columns if column.link_target]
    if link_columns and not clipboard:
        link_stats = refresh_links_core(db, user, dataset, link_columns)
    if payload.mode == "replace":
        db.flush()
        batch.recovery_state, live = _state(db, dataset)
        if live != len(rows):
            raise HTTPException(409, "The replacement row count did not reconcile. No changes saved.")
    batch.unmatched_rows = int(link_stats.get("unmatched", 0))
    if isinstance(batch.error_snapshot, dict):
        batch.error_snapshot = {**batch.error_snapshot, "links_matched": int(link_stats["matched"])}

    audit.record(
        db, organization_id=user.organization_id, actor=user, action="import",
        entity_type="custom_dataset", entity_id=dataset.id, entity_label=dataset.name,
        summary=(
            f"Imported {imported} row(s) into {dataset.name} from {filename} "
            f"({payload.mode}; {skipped} skipped of {len(rows)})"
        ),
        request=request,
    )
    _commit(db)
    return {
        "import_id": batch.id,
        "mode": batch.mode,
        "status": batch.status,
        "total_rows": batch.total_rows,
        "imported_rows": imported,
        "skipped_rows": skipped,
        "errors": insert_errors[:MAX_ERROR_SNAPSHOT],
        "duplicates": len({e["row"] for e in insert_errors if "Duplicate" in e["problem"]}),
        "links_matched": link_stats["matched"],
        "same_file_warning": "",
        "inserted_rows": inserted,
        "updated_rows": updated,
        "unchanged_rows": unchanged,
        "conflict_rows": batch.conflict_rows,
        "deleted_rows": deleted_rows,
        "replayed": False,
    }


def export_errors_csv(db: Session, user: Any, dataset_id: str, batch_id: str):
    """The skipped/error rows of one batch as a CSV — the loader's fix list."""
    import io

    from fastapi.responses import Response

    dataset = _dataset_or_404(db, user, dataset_id, include_deleted=True)
    batch = db.get(CustomDatasetImport, batch_id)
    if batch is None or batch.dataset_id != dataset.id or batch.organization_id != user.organization_id:
        raise HTTPException(status_code=404, detail="That import batch was not found in this workspace.")
    snapshot = batch.error_snapshot or {}
    errors = snapshot.get("errors", []) if isinstance(snapshot, dict) else []
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(["file_row", "column", "label", "value", "problem"])
    for item in errors:
        writer.writerow([
            safe_csv_cell(item.get(field, ""))
            for field in ("row", "column", "label", "value", "problem")
        ])
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(batch.file_name or "import").stem)[:60] or "import"
    return Response(
        content=buffer.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}-skipped-rows.csv"'},
    )


def list_imports(db: Session, user: Any, dataset_id: str, limit: int = 50) -> dict:
    dataset = _dataset_or_404(db, user, dataset_id, include_deleted=True)
    total = int(db.scalar(
        select(func.count()).select_from(CustomDatasetImport).where(
            CustomDatasetImport.dataset_id == dataset.id
        )
    ) or 0)
    items = db.scalars(
        select(CustomDatasetImport)
        .where(CustomDatasetImport.dataset_id == dataset.id)
        .order_by(CustomDatasetImport.created_at.desc())
        .limit(min(limit, 200))
    ).all()
    current = None
    if not dataset.is_deleted and dataset.status != "archived" and any(
        item.recovery_state and item.status == "committed" for item in items
    ):
        current = _state(db, dataset)
    return {
        "items": [
            {
                "id": item.id,
                "recoverable": item.status == "committed" and current == (item.recovery_state, item.imported_rows),
                "mode": item.mode,
                "file_name": item.file_name,
                "status": item.status,
                "total_rows": item.total_rows,
                "imported_rows": item.imported_rows,
                "skipped_rows": item.skipped_rows,
                "created_by": item.created_by,
                "created_at": item.created_at,
                "schema_version": item.schema_version or 1,
                "inserted_rows": item.inserted_rows or 0,
                "updated_rows": item.updated_rows or 0,
                "unchanged_rows": item.unchanged_rows or 0,
                "conflict_rows": item.conflict_rows or 0,
                "deleted_rows": item.deleted_rows or 0,
                "unmatched_rows": item.unmatched_rows or 0,
                "mapping": (
                    {k: v for k, v in item.mapping.items() if not k.startswith("__")}
                    if isinstance(item.mapping, dict) else None
                ),
            }
            for item in items
        ],
        "total": total,
    }


def paste_rows(db, user, dataset_id, data, request):
    """Create-only clipboard batch. Reuse atomic append, keys, audit and replay checks."""
    from app.schemas.custom_data import CommitIn

    dataset = _dataset_or_404(db, user, dataset_id, level="write")
    _require_editable(dataset)
    keys = sorted(data.rows[0])
    columns = _columns_of(db, dataset)
    if not keys or set(keys) - {col.key for col in columns}:
        raise HTTPException(409, "Paste must match the dataset columns.")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(keys)
    for index, row in enumerate(data.rows, 2):
        if sorted(row) != keys or not any(v.strip() for v in row.values()):
            raise HTTPException(409, f"Row {index} is empty or has different columns.")
        if any(col.is_key and not row.get(col.key, "").strip() for col in columns):
            raise HTTPException(409, f"Row {index} needs a complete business key.")
        clean, errors = validate_values(columns, row)
        if errors:
            details = ", ".join(f"{key}: {message}" for key, message in errors.items())
            raise HTTPException(409, f"Row {index}: {details}")
        if any(col.is_key for col in columns) and not _business_key_for(clean, columns):
            raise HTTPException(409, f"Row {index} has an incomplete or oversized business key.")
        writer.writerow([row[key] for key in keys])
    options = CommitIn(mapping={k: k for k in keys}, expected_schema_version=data.expected_schema_version,
                       idempotency_key=f"paste-{data.token}")
    return commit(db, user, dataset_id, "clipboard.csv", buf.getvalue().encode(), options, request, clipboard=True)
