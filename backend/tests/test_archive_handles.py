"""Filesystem policy checks with local temporary files only."""
import hashlib
import os
import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import pytest



@pytest.mark.skipif(os.name != "posix", reason="POSIX archive storage")
def test_archive_creation_probe_and_private_staging():
    from app.services import backup

    with TemporaryDirectory() as root, patch.object(backup, "_configured_root", return_value=Path(root)):
        directory = backup.archive_directory(None, "Example", str(uuid4()))
        assert stat.S_IMODE(directory.stat().st_mode) == 0o700
        backup.probe_directory(directory)
        assert not list(directory.iterdir())
        final = directory / "sample.jsonl"
        with backup._publish_archive(final) as artifact:
            artifact.handle.write(b"sample")
            assert not final.exists()
        assert final.read_bytes() == b"sample"
        assert stat.S_IMODE(final.stat().st_mode) == 0o600
        digest = hashlib.sha256(b"sample").hexdigest()
        assert artifact.checksum == digest
        with backup.verified_archive_snapshot(final, (digest,)) as snapshot:
            assert snapshot.handle.fileno() >= 0
            assert not list((Path(root) / ".restore-staging").iterdir())
            for _ in range(2):
                with backup.open_archive_read(snapshot) as source:
                    assert source.read() == b"sample"
        assert snapshot.handle.closed
        with backup.private_temp_file(Path(root) / ".uploads") as upload:
            upload.write(b"sample")
            assert not list((Path(root) / ".uploads").iterdir())
        assert upload.closed
        with pytest.raises(backup.BackupError):
            with backup._publish_archive(final) as another:
                another.handle.write(b"second")
        assert final.read_bytes() == b"sample" and list(directory.iterdir()) == [final]


@pytest.mark.skipif(os.name != "posix", reason="POSIX archive storage")
def test_archive_failure_cleanup_and_untrusted_directories():
    from app.services import backup

    with TemporaryDirectory() as root, patch.object(backup, "_configured_root", return_value=Path(root)):
        final = Path(root) / "canceled.jsonl"
        with pytest.raises(RuntimeError):
            with backup._publish_archive(final) as artifact:
                artifact.handle.write(b"incomplete")
                raise RuntimeError("aborted")
        assert not list(Path(root).iterdir())
        partial = Path(root) / "canceled.jsonl.partial"
        partial.write_bytes(b"pre-existing")
        with pytest.raises(FileExistsError), backup._publish_archive(final):
            pytest.fail("must not overwrite an existing partial")
        assert partial.read_bytes() == b"pre-existing"
        private = Path(root) / "private"
        private.mkdir(mode=0o700)
        link = Path(root) / ".uploads"
        link.symlink_to(private, target_is_directory=True)
        with pytest.raises(OSError):
            backup.probe_directory(link)
        assert not list(private.iterdir())
        with pytest.raises(backup.BackupError):
            with backup.verified_archive_snapshot(partial, ("incorrect",)):
                pytest.fail("unverified file must not be released")
        assert not list((Path(root) / ".restore-staging").iterdir())
