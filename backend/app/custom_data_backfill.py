"""Resumable typed-cell backfill for Backdated Records (Package D §5.2).

Run from the backend directory::

    python -m app.custom_data_backfill                 # backfill + verify
    python -m app.custom_data_backfill --verify-only   # parity check only
    python -m app.custom_data_backfill --dataset <id>  # one dataset
    python -m app.custom_data_backfill --batch-size 200

Rows the migration could not convert (and any written by paths that predate
the typed store) carry ``cells_migrated = False``. This command converts
them in committed batches — the commit *is* the checkpoint, so re-running
resumes where an interrupted run stopped. Legacy JSON is never rewritten:
it stays as the lossless fallback until a separate approved cleanup.

Values whose stored float cannot be represented exactly at NUMERIC(28, 8)
scale are converted by quantization (mirroring the migration) but always
*flagged* in the summary — precision already lost by the legacy float store
is reported, never hidden. Exit code is non-zero when parity verification
finds a mismatch.
"""
from __future__ import annotations

import argparse
import sys
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.custom_data import (
    CustomDataset,
    CustomDatasetCell,
    CustomDatasetColumn,
    CustomDatasetRow,
)
from app.services import custom_data as svc

SCALE8 = Decimal("0.00000001")


def _precision_suspect(value) -> bool:
    """True when a stored JSON number is not exact at 8 decimal places."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    dec = Decimal(str(value))
    try:
        return dec != dec.quantize(SCALE8)
    except InvalidOperation:
        return True


def _legacy_clean(row: CustomDatasetRow, columns: list[CustomDatasetColumn]) -> dict:
    """Validated-style values from a row's legacy JSON, losslessly parsed.

    Numbers keep their exact decimal form (quantized to the store scale,
    flagged by the caller when that changes the value); dates/datetimes stay
    in canonical strings; booleans stay booleans.
    """
    data = row.data or {}
    clean: dict = {}
    for column in columns:
        value = data.get(column.key)
        if value is None or value == "":
            continue
        if column.data_type == "number":
            try:
                dec = value if isinstance(value, Decimal) else Decimal(str(value).strip().replace(",", ""))
            except (InvalidOperation, ValueError):
                continue
            try:
                clean[column.key] = dec.quantize(SCALE8)
            except InvalidOperation:
                clean[column.key] = dec
        elif column.data_type == "boolean":
            clean[column.key] = bool(value)
        elif column.data_type == "date":
            clean[column.key] = str(value)[:10]
        elif column.data_type == "datetime":
            clean[column.key] = str(value).replace("T", " ")
        else:
            clean[column.key] = value if isinstance(value, str) else str(value)
    return clean


def _backfill_dataset(db, dataset: CustomDataset, columns, batch_size: int, flags: list[str]) -> int:
    """Convert one dataset's unmigrated rows; returns rows converted this run."""
    converted = 0
    while True:
        rows = list(db.scalars(
            select(CustomDatasetRow)
            .where(
                CustomDatasetRow.dataset_id == dataset.id,
                CustomDatasetRow.cells_migrated.is_(False),
            )
            .order_by(CustomDatasetRow.id)
            .limit(batch_size)
        ))
        if not rows:
            break
        for row in rows:
            data = row.data or {}
            for column in columns:
                if column.data_type == "number" and _precision_suspect(data.get(column.key)):
                    flags.append(
                        f"dataset={dataset.slug} row={row.id} column={column.key} "
                        f"stored={data.get(column.key)!r}"
                    )
            clean = _legacy_clean(row, columns)
            svc._write_cells(db, dataset, row, clean, columns, flush=False)
        db.commit()  # checkpoint: a crash here resumes at the next batch
        converted += len(rows)
        print(f"  {dataset.slug}: converted {converted} row(s) so far")
    return converted


def _verify_dataset(db, dataset: CustomDataset, columns) -> list[str]:
    """Parity: every migrated row's cells must match its legacy JSON values."""
    problems: list[str] = []
    rows = list(db.scalars(
        select(CustomDatasetRow).where(CustomDatasetRow.dataset_id == dataset.id)
    ))
    raw = svc._typed_row_values(db, rows, columns)
    for row in rows:
        if not row.cells_migrated:
            problems.append(f"dataset={dataset.slug} row={row.id}: not migrated")
            continue
        legacy = row.data or {}
        typed = raw.get(row.id, {})
        for column in columns:
            old = legacy.get(column.key)
            new = typed.get(column.key)
            if column.data_type == "number":
                if old in (None, "") and new is None:
                    continue
                try:
                    expected = Decimal(str(old)).quantize(SCALE8)
                except (InvalidOperation, ValueError):
                    continue
                actual = new if isinstance(new, Decimal) else Decimal(str(new))
                if actual != expected:
                    problems.append(
                        f"dataset={dataset.slug} row={row.id} column={column.key}: "
                        f"cells={actual} json={old} (quantized {expected})"
                    )
            elif column.data_type == "date":
                if (old in (None, "") and new is None) or str(new)[:10] == str(old)[:10]:
                    continue
                problems.append(f"dataset={dataset.slug} row={row.id} column={column.key}: cells={new} json={old}")
            elif column.data_type == "datetime":
                if (old in (None, "") and new is None) or str(new).replace("T", " ")[:19] == str(old).replace("T", " ")[:19]:
                    continue
                problems.append(f"dataset={dataset.slug} row={row.id} column={column.key}: cells={new} json={old}")
            elif column.data_type == "boolean":
                if bool(old) == bool(new) or (old in (None, "") and new is None):
                    continue
                problems.append(f"dataset={dataset.slug} row={row.id} column={column.key}: cells={new} json={old}")
            else:
                if (old in (None, "") and new in (None, "")) or str(old) == str(new):
                    continue
                problems.append(f"dataset={dataset.slug} row={row.id} column={column.key}: cells={new!r} json={old!r}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="custom_data_backfill")
    parser.add_argument("--dataset", default="", help="limit to one dataset id")
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--verify-only", action="store_true", help="parity verification only")
    args = parser.parse_args(argv)
    batch_size = max(1, min(args.batch_size, 5000))

    flags: list[str] = []
    problems: list[str] = []
    converted_total = 0
    with SessionLocal() as db:
        stmt = select(CustomDataset).order_by(CustomDataset.name)
        if args.dataset:
            stmt = stmt.where(CustomDataset.id == args.dataset)
        datasets = list(db.scalars(stmt))
        for dataset in datasets:
            columns = svc._columns_of(db, dataset)
            if not args.verify_only:
                converted = _backfill_dataset(db, dataset, columns, batch_size, flags)
                converted_total += converted
                print(f"{dataset.slug}: converted {converted} row(s) this run")
            problems.extend(_verify_dataset(db, dataset, columns))

    print(f"backfill complete: {converted_total} row(s) converted, {len(flags)} precision flag(s)")
    for flag in flags[:50]:
        print(f"PRECISION FLAG {flag}")
    if len(flags) > 50:
        print(f"... and {len(flags) - 50} more precision flag(s)")
    print(f"parity verification: {'OK' if not problems else f'{len(problems)} mismatch(es)'}")
    for problem in problems[:50]:
        print(f"MISMATCH {problem}")
    if len(problems) > 50:
        print(f"... and {len(problems) - 50} more mismatch(es)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
