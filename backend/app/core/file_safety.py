"""Upload content signature checks shared by file-ingest endpoints."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi import HTTPException

OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
MIME_BY_EXT = {
    ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".gif": "image/gif", ".xls": "application/vnd.ms-excel", ".doc": "application/msword",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".csv": "text/csv", ".txt": "text/plain",
}


def detected_mime(filename: str, content: bytes) -> str:
    """Validate extension against magic bytes and return a canonical MIME type."""
    extension = Path(filename).suffix.lower()
    if extension == ".xlsm":
        raise HTTPException(415, "Macro-enabled Office files are not accepted.")
    expected = MIME_BY_EXT.get(extension)
    if not expected or not content:
        raise HTTPException(415, "Unsupported or empty file type.")
    if extension == ".pdf":
        valid = content.startswith(b"%PDF-")
    elif extension == ".png":
        valid = content.startswith(b"\x89PNG\r\n\x1a\n")
    elif extension in {".jpg", ".jpeg"}:
        valid = content.startswith(b"\xff\xd8\xff")
    elif extension == ".gif":
        valid = content.startswith((b"GIF87a", b"GIF89a"))
    elif extension in {".xls", ".doc"}:
        valid = content.startswith(OLE_SIGNATURE)
    elif extension in {".xlsx", ".docx"}:
        valid = _valid_ooxml(content, extension)
    else:
        valid = _valid_text(content)
    if not valid:
        raise HTTPException(415, "File content does not match its filename extension.")
    return expected


def _valid_ooxml(content: bytes, extension: str) -> bool:
    if not content.startswith(b"PK\x03\x04"):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            infos = archive.infolist()
            if len(infos) > 10_000 or sum(item.file_size for item in infos) > 100 * 1024 * 1024:
                return False
            names = set(archive.namelist())
            lowered = {name.casefold() for name in names}
            if "[content_types].xml" not in lowered or any("vbaproject.bin" in name for name in lowered):
                return False
            return "xl/workbook.xml" in names if extension == ".xlsx" else "word/document.xml" in names
    except (OSError, zipfile.BadZipFile, RuntimeError):
        return False


def _valid_text(content: bytes) -> bool:
    if b"\x00" in content or content.lstrip().lower().startswith((b"<html", b"<!doctype html", b"<script")):
        return False
    try:
        content.decode("utf-8-sig")
        return True
    except UnicodeDecodeError:
        return False


def checked_rows(rows, max_rows: int, max_columns: int):
    """Bound physical input, including blank rows and fields beyond the header."""
    for index, row in enumerate(rows):
        if index >= max_rows or len(row) > max_columns:
            raise HTTPException(422, f"Table exceeds {max_rows:,} rows or {max_columns} columns.")
        if any(isinstance(value, str) and len(value) > 32767 for value in row):
            raise HTTPException(422, "A spreadsheet cell exceeds the 32,767 character limit.")
        yield row
