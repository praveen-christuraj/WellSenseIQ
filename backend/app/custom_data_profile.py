"""Read-only profile of Backdated Records datasets before typed-cell conversion.

Run from the backend directory: ``python -m app.custom_data_profile``.

Prints one JSON object per line (dataset inventory) plus a final summary line.
It never writes, coerces or rounds a value: malformed cells, duplicate business
keys and values that merely *look* numeric after float storage are reported as
flags for operator review. Precision already lost by the legacy float store
cannot be recovered or proven exact from the stored JSON, so a value whose
stored float is not the shortest repr of a <=8-decimal number is flagged
``float_precision_suspect`` instead of being silently accepted.
"""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.custom_data import (
    CustomDataset,
    CustomDatasetColumn,
    CustomDatasetImport,
    CustomDatasetRow,
)
from app.services.custom_data import coerce_value


def _precision_suspect(value) -> bool:
    """True when a stored JSON number cannot be a short decimal exactly."""
    if not isinstance(value, float):
        return False
    dec = Decimal(str(value))
    try:
        return dec != dec.quantize(Decimal("0.00000001"))
    except InvalidOperation:
        return True


def profile_dataset(db, dataset: CustomDataset) -> dict:
    columns = list(db.scalars(
        select(CustomDatasetColumn).where(CustomDatasetColumn.dataset_id == dataset.id)
        .order_by(CustomDatasetColumn.position)
    ))
    rows = list(db.scalars(
        select(CustomDatasetRow).where(CustomDatasetRow.dataset_id == dataset.id)
        .order_by(CustomDatasetRow.row_no)
    ))
    key_columns = [column for column in columns if column.is_key]
    malformed = 0
    suspects = 0
    nulls = 0
    seen_keys: dict[tuple, int] = {}
    duplicate_keys = 0
    link_targets = {}
    for row in rows:
        data = row.data or {}
        for column in columns:
            value = data.get(column.key)
            if value is None:
                nulls += 1
                continue
            _clean, problem = coerce_value(column, value)
            if problem:
                malformed += 1
            if _precision_suspect(value):
                suspects += 1
        if key_columns:
            signature = tuple(
                str(data.get(column.key)).strip().lower()
                if column.data_type in ("text", "select") else data.get(column.key)
                for column in key_columns
            )
            if all(part not in (None, "") for part in signature):
                if signature in seen_keys:
                    duplicate_keys += 1
                seen_keys[signature] = seen_keys.get(signature, 0) + 1
        for target in ("well_id", "rig_id", "block_id"):
            if getattr(row, target):
                link_targets[target] = link_targets.get(target, 0) + 1
    from sqlalchemy import func

    imports = int(db.scalar(
        select(func.count(CustomDatasetImport.id)).where(CustomDatasetImport.dataset_id == dataset.id)
    ) or 0)
    return {
        "dataset_id": dataset.id,
        "organization_id": dataset.organization_id,
        "slug": dataset.slug,
        "status": dataset.status,
        "schema_version": dataset.schema_version,
        "rows": len(rows),
        "live_rows": sum(1 for row in rows if not row.is_deleted),
        "deleted_rows": sum(1 for row in rows if row.is_deleted),
        "columns": len(columns),
        "types": sorted({column.data_type for column in columns}),
        "malformed_cells": malformed,
        "null_cells": nulls,
        "float_precision_suspect_cells": suspects,
        "duplicate_business_keys": duplicate_keys,
        "linked_rows": link_targets,
        "imports_present": bool(imports),
        "typed_cells_migrated": all(
            bool(getattr(row, "cells_migrated", False)) for row in rows
        ) if rows else True,
    }


def main() -> None:
    with SessionLocal() as db:
        datasets = list(db.scalars(select(CustomDataset).order_by(CustomDataset.id)))
        totals = {"datasets": 0, "rows": 0, "malformed_cells": 0,
                  "float_precision_suspect_cells": 0, "duplicate_business_keys": 0}
        for dataset in datasets:
            report = profile_dataset(db, dataset)
            print(json.dumps(report, default=str))
            totals["datasets"] += 1
            totals["rows"] += report["rows"]
            totals["malformed_cells"] += report["malformed_cells"]
            totals["float_precision_suspect_cells"] += report["float_precision_suspect_cells"]
            totals["duplicate_business_keys"] += report["duplicate_business_keys"]
        print(json.dumps({"summary": totals}))


if __name__ == "__main__":
    main()
