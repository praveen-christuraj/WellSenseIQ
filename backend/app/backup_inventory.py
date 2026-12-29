"""Run python -m app.backup_inventory from the backend with a read-only DB role.

One JSON line per registered job. Compare path fingerprints across jobs without
printing filenames, archive contents or workspace names. A verified identity
does not constitute a successful restore test. Review all duplicates manually.
"""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import BackupJob
from app.services import backup


def _resolved(file_path: str):
    if not file_path:
        return None
    try:
        return Path(file_path).resolve()
    except (RuntimeError, OSError, ValueError):
        return None


def inventory(db):
    count = backup.organization_count(db)
    jobs = db.execute(select(
        BackupJob.id, BackupJob.organization_id, BackupJob.status, BackupJob.scope,
        BackupJob.file_path, BackupJob.checksum_sha256,
    ).order_by(BackupJob.id)).all()
    paths = [_resolved(job.file_path) for job in jobs]
    uses = Counter(path for path in paths if path is not None)
    for job, path in zip(jobs, paths):
        row = {
            "job_id": job.id, "organization_id": job.organization_id,
            "scope": job.scope, "status": job.status,
            "path_fingerprint": hashlib.sha256(os.fsencode(path)).hexdigest() if path else None,
            "duplicate": uses[path] > 1, "layout": "unknown",
        }
        try:
            if not job.file_path:
                result = "unregistered_path"
            elif path is None:
                result = "invalid_path"
            elif not backup._configured_root().is_dir():
                result = "missing_root"
            else:
                safe = backup.ensure_within_root(Path(job.file_path))
                row["layout"] = backup.archive_layout(safe, job.organization_id)
                with backup.open_archive_read(safe) as handle:
                    result = backup.archive_identity_check(handle, job, count)
        except FileNotFoundError:
            result = "missing"
        except (backup.BackupError, OSError, RuntimeError, ValueError):
            result = "invalid_or_unreadable"
        row["identity"] = result
        row["review_required"] = (
            result != "verified" or row["duplicate"] or row["layout"] == "foreign" or job.status != "completed"
        )
        yield row


if __name__ == "__main__":
    with SessionLocal() as session:
        for record in inventory(session):
            print(json.dumps(record, sort_keys=True))
