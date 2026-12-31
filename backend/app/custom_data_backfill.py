"""Read-only by default. Convert one reviewed dataset with --apply --dataset ID."""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import Text, cast, select

from app.core.database import SessionLocal
from app.models.custom_data import CustomDataset, CustomDatasetRow
from app.services import custom_data as svc


def _pages(db, dataset, size):
    last = None
    while True:
        # Read the database representation independently. A driver-decoded
        # JSON float may already have lost digits before validation begins.
        stmt = select(CustomDatasetRow, cast(CustomDatasetRow.data, Text).label("source_json")).where(
            CustomDatasetRow.dataset_id == dataset.id
        )
        if last is not None:
            stmt = stmt.where(CustomDatasetRow.id > last)
        rows = [(row, json.loads(raw, parse_float=Decimal))
                for row, raw in db.execute(stmt.order_by(CustomDatasetRow.id).limit(size))]
        if not rows:
            return
        last = rows[-1][0].id
        yield rows


def _legacy_clean(data, columns):
    """Refuse ambiguous or lossy conversions. Never include raw values in diagnostics."""
    if not isinstance(data, dict) or data.keys() - {col.key for col in columns}:
        raise ValueError("invalid JSON object or unknown column")
    clean = {}
    for col in columns:
        raw = data.get(col.key)
        value, error = svc.coerce_value(col, raw, date_order="iso")
        if raw is not None:
            if value is None or isinstance(raw, (dict, list)):
                error = "unrepresentable"
            elif col.data_type in {"text", "select", "date"} and raw != value:
                error = "would change value"
            elif col.data_type == "number" and "," in str(raw):
                error = "ambiguous separator"
        if error:
            raise ValueError(f"column={col.key}: unsafe conversion")
        clean[col.key] = value
    return clean


def _canonical(value):
    if isinstance(value, datetime):
        if value.tzinfo:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return value


def _verify_dataset(db, dataset, columns, batch_size=500, *, preflight=False):
    problems = []
    seen = set()
    keyed = any(col.is_key for col in columns)
    for rows in _pages(db, dataset, batch_size):
        typed = svc._typed_row_values(db, [r for r, _ in rows if r.cells_migrated], columns)
        for row, data in rows:
            prefix = f"dataset={dataset.slug} row={row.id}"
            if row.organization_id != dataset.organization_id:
                problems.append(f"{prefix}: organization mismatch")
                continue
            try:
                clean = _legacy_clean(data, columns)
            except ValueError as error:
                problems.append(f"{prefix}: {error}")
                continue
            key = svc._business_key_for(clean, columns)
            if keyed and not row.is_deleted:
                if not key or key in seen:
                    problems.append(f"{prefix}: incomplete, oversized or duplicate key")
                seen.add(key)
            if not row.cells_migrated:
                if not preflight:
                    problems.append(f"{prefix}: not migrated")
                continue
            if row.business_key != key or row.record_date != svc._record_date_for(clean, columns):
                problems.append(f"{prefix}: key or record date mismatch")
            for name, expected in clean.items():
                actual = _canonical(typed[row.id].get(name))
                if actual != expected or type(actual) is not type(expected):
                    problems.append(f"{prefix} column={name}: typed value mismatch")
    return problems


def _backfill_dataset(db, dataset, columns, batch_size, flags):
    """Lock one dataset and commit only after complete parity, including deleted rows."""
    dataset = db.scalars(select(CustomDataset).where(
        CustomDataset.id == dataset.id, CustomDataset.organization_id == dataset.organization_id,
    ).with_for_update(of=CustomDataset).execution_options(populate_existing=True)).unique().one()
    columns = svc._columns_of(db, dataset)
    problems = _verify_dataset(db, dataset, columns, batch_size, preflight=True)
    if problems:
        flags.extend(problems)
        db.rollback()
        return 0
    converted = 0
    for rows in _pages(db, dataset, batch_size):
        for row, data in rows:
            if not row.cells_migrated:
                svc._write_cells(db, dataset, row, _legacy_clean(data, columns), columns, flush=False)
                converted += 1
        db.flush()
    problems = _verify_dataset(db, dataset, columns, batch_size)
    if problems:
        flags.extend(problems)
        db.rollback()
        return 0
    db.commit()
    return converted


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset")
    parser.add_argument("--batch-size", type=int, default=500)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify-only", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if args.apply and not args.dataset:
        parser.error("--apply requires --dataset ID")
    if not 1 <= args.batch_size <= 5000:
        parser.error("--batch-size must be between 1 and 5000")
    problems = []
    with SessionLocal() as db:
        stmt = select(CustomDataset).order_by(CustomDataset.name)
        if args.dataset:
            stmt = stmt.where(CustomDataset.id == args.dataset)
        datasets = db.scalars(stmt).unique().all()
        if args.dataset and not datasets:
            parser.error("dataset not found")
        for dataset in datasets:
            columns = svc._columns_of(db, dataset)
            if args.apply:
                count = _backfill_dataset(db, dataset, columns, args.batch_size, problems)
                print(f"Committed {count} row(s)")
            else:
                problems.extend(_verify_dataset(db, dataset, columns, args.batch_size))
    for problem in problems[:50]:
        print(problem)
    print(f"Verification found {len(problems)} issue(s)")
    return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(main())
