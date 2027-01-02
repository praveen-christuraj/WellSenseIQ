"""Validate the inventories retained by the security workflow. Run in the artifact directory."""
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path


def read(name):
    return json.loads(Path(name).read_text(encoding="utf-8"))


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Expected a timestamp with time zone")
    return parsed


def main():
    database = read("trivy-database.json")
    updated = timestamp(database["UpdatedAt"])
    expires = timestamp(database["NextUpdate"])
    print(f"::notice title=Trivy database::Updated {updated.isoformat()} next update {expires.isoformat()}")
    stale = []
    for image in ("api", "web", "postgres"):
        expected = Path(f"{image}-image-identifier.txt").read_text().split()[0]
        report = read(f"{image}-vulnerabilities.json")
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", expected) or report["Metadata"]["ImageID"] != expected:
            raise SystemExit(f"Mismatched {image} inventory")
        if not any(result.get("Class") == "os-pkgs" for result in report["Results"]):
            raise SystemExit(f"Missing {image} OS inventory")
        scanned = timestamp(report["CreatedAt"])
        if not updated <= scanned < expires:
            stale.append(image)
        findings = [v for r in report["Results"] for v in r.get("Vulnerabilities", [])
                    if v["Severity"] in ("HIGH", "CRITICAL")]
        counts = Counter(v["Severity"] for v in findings)
        fixes = sum(bool(v.get("FixedVersion")) for v in findings)
        critical = sorted({v["VulnerabilityID"] for v in findings if v["Severity"] == "CRITICAL"
                           and re.fullmatch(r"CVE-[0-9]+-[0-9]+", v["VulnerabilityID"])})
        print(f"::notice title={image} inventory::{expected} at {scanned.isoformat()} "
              f"high={counts['HIGH']} critical={counts['CRITICAL']} with_fix={fixes} "
              f"critical_CVEs={','.join(critical)}")
    if stale:
        raise SystemExit(f"Refresh Trivy DB and rescan. Outside database validity window: {stale}")


if __name__ == "__main__":
    main()
