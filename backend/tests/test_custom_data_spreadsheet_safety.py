"""Exercise the actual custom data writers without loading a database."""

import asyncio
import csv
from datetime import date
from io import BytesIO, StringIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

from openpyxl import load_workbook

from app.services import custom_data, custom_data_import


def csv_rows(body):
    return list(csv.reader(StringIO(body.decode("utf-8-sig"))))


async def read_stream(response):
    try:
        return b"".join([chunk async for chunk in response.body_iterator])
    finally:
        await response.background()


def test_custom_data_exports_protect_headers_and_values():
    dataset = SimpleNamespace(id="dataset", name="History")
    user = SimpleNamespace(organization_id="org")
    columns = [
        SimpleNamespace(key="text", label="=header", data_type="text"),
        SimpleNamespace(key="number", label="Amount", data_type="number", decimals=2),
        SimpleNamespace(key="date", label="Date", data_type="date"),
    ]
    values = {"text": '  +Δ,"line"\nnext', "number": -3.25, "date": date(2026, 12, 28)}
    db = Mock()
    db.scalars.return_value.partitions.return_value = [[SimpleNamespace(id="row")]]
    with (
        patch.object(custom_data, "_export_dataset", return_value=dataset),
        patch.object(custom_data, "_columns_of", return_value=columns),
        patch.object(custom_data, "_rows_statement"),
        patch.object(custom_data, "_values_for_rows", return_value={"row": values}),
        patch.object(custom_data, "_audit_export") as audit_export,
    ):
        csv_file = asyncio.run(read_stream(custom_data.export_rows(db, user, dataset.id, None, "csv")))
        xlsx_file = asyncio.run(read_stream(custom_data.export_rows(db, user, dataset.id, None, "xlsx")))
        assert [call.args[3:5] for call in audit_export.call_args_list] == [(1, "csv"), (1, "xlsx")]

    assert csv_rows(csv_file) == [
        ["'=header", "Amount", "Date"],
        ["'" + values["text"], "-3.25", "2026-12-28"],
    ]
    sheet = load_workbook(BytesIO(xlsx_file)).active
    assert sheet["A1"].value == "'=header"
    assert sheet["A2"].value == "'" + values["text"]
    assert sheet["A1"].data_type == sheet["A2"].data_type == "s"
    assert sheet["B2"].value == -3.25
    assert sheet["C2"].is_date


def test_import_error_csv_protects_diagnostics_and_keeps_row_number():
    dataset = SimpleNamespace(id="dataset")
    user = SimpleNamespace(organization_id="org")
    db = Mock()
    db.get.return_value = SimpleNamespace(
        dataset_id=dataset.id, organization_id=user.organization_id, file_name="history.csv",
        error_snapshot={"errors": [{
            "row": 7, "column": "-column", "label": "@label", "value": "=value", "problem": "\t+problem",
        }]},
    )
    with patch.object(custom_data_import, "_dataset_or_404", return_value=dataset):
        response = custom_data_import.export_errors_csv(db, user, dataset.id, "batch")
    assert csv_rows(response.body)[1] == ["7", "'-column", "'@label", "'=value", "'\t+problem"]
