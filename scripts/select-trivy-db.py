"""Fetch the official DB into isolated caches and select one snapshot for all scans."""
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SOURCES = ("ghcr.io/aquasecurity/trivy-db:2", "registry-1.docker.io/aquasec/trivy-db:2")


def select(root):
    candidates = []
    for index, source in enumerate(SOURCES):
        cache = root / str(index)
        try:
            subprocess.run(["trivy", "image", "--cache-dir", str(cache), "--download-db-only",
                            "--db-repository", source, "--no-progress"], check=True, timeout=240)
            metadata = (cache / "db/metadata.json").read_bytes()
            data = json.loads(metadata)
            updated = datetime.fromisoformat(data["UpdatedAt"])
            expires = datetime.fromisoformat(data["NextUpdate"])
            now = datetime.now(timezone.utc)
            if data["Version"] != 2 or not updated <= now or expires <= updated:
                raise ValueError("Invalid database version or timestamps")
            current = now < expires
            print(f"::notice title=Trivy source::{source} updated={updated} current={current}")
            candidates.append((current, updated, cache, metadata))
            if current:
                break
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            print(f"::warning::Could not load {source} ({type(error).__name__})")
    if not candidates:
        raise SystemExit("No usable Trivy database downloaded")
    current, _, cache, metadata = max(candidates)
    if not current:
        print("::warning::All official databases expired. Diagnostic scans only. Release blocked.")
    return cache, metadata


if __name__ == "__main__":
    selected, snapshot = select(Path(sys.argv[1]))
    Path("trivy-database.json").write_bytes(snapshot)
    with open(sys.argv[2], "a", encoding="utf-8") as env:
        print(f"TRIVY_CACHE_DIR={selected}", file=env)
        print("TRIVY_SKIP_DB_UPDATE=true", file=env)
