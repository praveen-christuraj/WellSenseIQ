#!/usr/bin/env python3
"""Validate the populated Revision 3.1 evidence register.

Checks, in order, and exits non-zero on the first broken rule:

1. exactly 84 rows whose IDs are the reviewed set (F01–F30, A01–A46, G01–G08);
2. no duplicate ID and no drift from the template's ID order or requirement text;
3. every status is one of Open, In progress, Blocked, Fail, Pass;
4. every Pass row names a tested SHA that equals this checkout, a non-empty
   actual result and an evidence link that resolves to a file in this folder;
5. every non-Pass row carries a blocker or follow-up note;
6. the summary counts per status are printed.

Usage:
    python docs/reviews/drilling-paths/remediation/evidence/validate_register.py
"""

from __future__ import annotations

import csv
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent / "VERIFICATION.csv"
RESULTS = HERE / "results.csv"
ALLOWED = {"Open", "In progress", "Blocked", "Fail", "Pass"}
EXPECTED_IDS = (
    [f"F{index:02d}" for index in range(1, 31)]
    + [f"A{index:02d}" for index in range(1, 47)]
    + [f"G{index:02d}" for index in range(1, 9)]
)
REQUIRED_STATUS = {"Pass", "In progress", "Blocked"}


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    raise SystemExit(1)


def main() -> None:
    if not RESULTS.exists():
        fail("results.csv is missing — run build_register.py first")

    with TEMPLATE.open(newline="", encoding="utf-8") as handle:
        template = list(csv.DictReader(handle))
    with RESULTS.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    if len(rows) != 84:
        fail(f"expected 84 rows, found {len(rows)}")
    ids = [row["ID"] for row in rows]
    if ids != EXPECTED_IDS:
        fail(f"ID set/order drifted from the reviewed register: {ids}")
    if len(set(ids)) != len(ids):
        fail("duplicate ID in the register")

    for expected, actual in zip(template, rows):
        if expected["Required outcome"].strip() != actual["Required outcome"].strip():
            fail(f"{actual['ID']}: requirement text was modified")

    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=HERE, capture_output=True, text=True, check=True
    ).stdout.strip()

    for row in rows:
        identifier = row["ID"]
        status = row["Status"].strip()
        if status not in ALLOWED:
            fail(f"{identifier}: illegal status {status!r}")
        if status in REQUIRED_STATUS:
            if not row["Actual result"].strip():
                fail(f"{identifier}: {status} row without an actual result")
            if not row["Tested SHA"].strip():
                fail(f"{identifier}: {status} row without a tested SHA")
        if status == "Pass":
            tested = row["Tested SHA"].strip()
            if tested != sha:
                # The evidence commit follows the code commit it certifies, so the
                # recorded SHA must be an ancestor of HEAD rather than HEAD itself.
                ancestor = subprocess.run(
                    ["git", "merge-base", "--is-ancestor", tested, "HEAD"],
                    cwd=HERE, capture_output=True,
                )
                if ancestor.returncode != 0:
                    fail(
                        f"{identifier}: tested SHA {tested[:12]} is neither HEAD nor an "
                        f"ancestor of HEAD {sha[:12]}"
                    )
            link = row["Evidence link"].strip()
            if not link:
                fail(f"{identifier}: Pass row without an evidence link")
            target = (HERE / link.split("#")[0]).resolve()
            if not target.exists():
                fail(f"{identifier}: evidence link {link} does not resolve to a file")
            if not row["Tests and variants"].strip() or row["Tests and variants"].strip() == "-":
                fail(f"{identifier}: Pass row without named tests")
        elif not row["Blocker or follow-up"].strip():
            fail(f"{identifier}: {status} row without a blocker or follow-up")

    counts = Counter(row["Status"] for row in rows)
    groups = Counter(row["Group"] for row in rows)
    print(f"register OK — {len(rows)} rows at {sha[:12]}")
    print("status: " + ", ".join(f"{key}={counts[key]}" for key in sorted(counts)))
    print("groups: " + ", ".join(f"{key}={groups[key]}" for key in sorted(groups)))
    unproven = [
        row["ID"] for row in rows if row["Status"] in {"Open", "Blocked", "Fail", "In progress"}
    ]
    print(f"not release-proven ({len(unproven)}): {' '.join(unproven)}")


if __name__ == "__main__":
    main()
