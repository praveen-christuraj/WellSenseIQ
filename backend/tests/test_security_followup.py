"""Regression checks for the documented remediation follow-up."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException


def test_limits_on_sparse_objects_and_wide_data():
    from app.core.pdf_safety import check_objects, render_size
    from app.core.file_safety import checked_rows
    with pytest.raises(ValueError):
        check_objects(SimpleNamespace(xref={}, xref_objStm={}, trailer={"/Size": 10**8}))
    with pytest.raises(ValueError):
        render_size(10**6, 10**6)
    assert render_size(612, 792) > 0
    assert list(checked_rows([["ok"]], 1, 1)) == [["ok"]]
    for rows in ([["a", "b"]], [["a"], ["b"]], [["a" * 32768]]):
        with pytest.raises(HTTPException):
            list(checked_rows(rows, 1, 1))


def test_self_issue_refused_before_code_or_task_changes():
    from app.api.security import issue_code
    account = SimpleNamespace(id="one", organization_id="org", roles=[], is_active=True, admin_locked_at=None, locked_until=None)
    db = SimpleNamespace(scalar=lambda _: account)
    with pytest.raises(HTTPException) as refusal:
        issue_code(db, SimpleNamespace(user_id="one"), account, "")
    assert refusal.value.status_code == 403


def test_archive_reader_rejects_non_regular_entries(tmp_path, monkeypatch):
    from app.services import backup
    monkeypatch.setattr(backup, "_configured_root", lambda: tmp_path)
    regular = tmp_path / "record"
    regular.write_bytes(b"fixture")
    with backup.open_archive_read(regular) as archive:
        assert archive.read() == b"fixture"
    link = tmp_path / "link"
    link.symlink_to(regular)
    for invalid in (tmp_path, link):
        with pytest.raises(backup.BackupError):
            backup.open_archive_read(invalid)


def test_no_macro_workbooks_in_operations_or_shared_uploads():
    from io import BytesIO
    from zipfile import ZipFile
    from app.core.file_safety import detected_mime
    from app.services.operations.workbooks import workbook
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for member in ("[Content_Types].xml", "xl/workbook.xml", "xl/vbaProject.bin"):
            archive.writestr(member, b"")
    with pytest.raises(HTTPException):
        detected_mime("fixture.xlsx", stream.getvalue())
    with pytest.raises(ValueError, match="Macro"):
        with workbook(stream.getvalue()):
            pytest.fail("Reader unexpectedly accepted macro workbook")
