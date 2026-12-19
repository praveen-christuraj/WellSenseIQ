#!/usr/bin/env python3
"""Populate the Revision 3.1 evidence register from the untouched template.

The template (``VERIFICATION.csv`` next to the remediation documents) is the
checklist and is never edited. This script copies it to ``results.csv`` in this
folder and fills the evidence columns from the status table below, so the ID
set, the order and the wording of every requirement stay exactly as reviewed.

Usage:
    python docs/reviews/drilling-paths/remediation/evidence/build_register.py
"""

from __future__ import annotations

import csv
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
REMEDIATION = HERE.parent
TEMPLATE = REMEDIATION / "VERIFICATION.csv"
RESULTS = HERE / "results.csv"

TESTED_SHA = subprocess.run(
    ["git", "rev-parse", "HEAD"], cwd=HERE, capture_output=True, text=True, check=True
).stdout.strip()

COMMANDS = "COMMANDS.md"
MANIFEST = "subtest-manifest.csv"

# ID: (status, owner, affected files, tests/variants, actual result, evidence link, blocker)
STATUS: dict[str, tuple[str, str, str, str, str, str, str]] = {
    "F01": (
        "Blocked", "WellSenseIQ remediation agent",
        "backend/alembic/versions/d1e2f3a4b5c6_*.py, backend/alembic/versions/b41f7c9d2e63_*.py, backend/app/models/drilling_path.py",
        "tests/test_schema_migration_r311.py::test_f01_upgrade_reaches_one_head_and_is_idempotent, ::test_f01_mapping_is_recorded_and_creates_one_default_path, ::test_f01_boolean_predicates_are_used_by_the_backfill",
        "SQLite: populated pre-drilling database upgrades to a single head, the second upgrade is a no-op, the forward repair batch records 1 well examined / 0 duplicates, and the Boolean predicates replace the failing `= 0` comparison. PostgreSQL 18.6 leg not executed (binaries unobtainable in this sandbox).",
        f"{COMMANDS}#f01-f02-f27-schema-and-migration",
        "PostgreSQL 18.6 fixture unavailable: GitHub release assets (objects.githubusercontent.com) are blocked by sandbox network policy and no Docker/apt is present. Run evidence/PG18.6-HARNESS.md on the VM to close.",
    ),
    "F02": (
        "Blocked", "WellSenseIQ remediation agent",
        "backend/alembic/versions/d7e3a91c4f60_*.py, backend/alembic/versions/b41f7c9d2e63_*.py, backend/app/models/sow_adjustment.py",
        "tests/test_schema_migration_r311.py::test_f02_sow_scope_tables_match_the_model_and_round_trip",
        "SQLite: both scope tables now carry the inherited plan_side/pair_key columns, compare_metadata reports zero differences for all affected tables, and an ORM insert/reload of both child collections round-trips side, pair, unit rate (1,250) and quantity (8 days). PostgreSQL leg blocked.",
        f"{COMMANDS}#f01-f02-f27-schema-and-migration",
        "PostgreSQL 18.6 leg blocked (see F01).",
    ),
    "F03": (
        "Pass", "WellSenseIQ remediation agent",
        "backend/app/services/drilling_paths.py, backend/app/api/rig_well.py",
        "tests/test_remediation_r311.py::test_f03_identity_is_never_duplicated_borrowed_or_moved",
        "A duplicated supplied occurrence (two ranges, one identity) fails 422 'more than one row'; an unknown identity fails 422 'unknown section identity'; moving an occurrence to another path fails 422 'cannot change path'. The prior tree, WB codes and paths are unchanged after every failed save; reordering two legal occurrences keeps both identities.",
        f"{COMMANDS}#f03-f06-f07-f08-f09-f13-f14",
        "Cross-session race of the same create is covered only in SQLite (F29 PostgreSQL trace blocked).",
    ),
    "F04": (
        "Open", "unassigned",
        "backend/services/daily_cost.py (section_snapshots), backend/app/models/daily_cost.py",
        "-",
        "Not implemented in this wave: the frozen baseline is still keyed by hole_section_id, so two occurrences of one master size can collapse into one frozen row.",
        "",
        "Requires the daily-cost baseline key change plus its regression (FIX-PLAN §3 F04).",
    ),
    "F05": (
        "Open", "unassigned",
        "backend/app/services/daily_cost.py (resolve_catalogue_rate, line update)",
        "-",
        "Not implemented: an edited line can still keep the previous item's price when the item is substituted.",
        "",
        "Requires the dated item-resolution rework and the 8 × $12.50 → 8 × $30 regression.",
    ),
    "F06": (
        "Pass", "WellSenseIQ remediation agent",
        "backend/app/services/drilling_meterage.py, backend/app/models/drilling_path.py, backend/alembic/versions/b41f7c9d2e63_*.py",
        "tests/test_remediation_r311.py::test_f06_partial_correction_converts_once_and_keeps_raw_input",
        "100–1,000 ft verifies to 274.320 m; raw 100/1000 with unit ft is stored unconverted; correcting only the end to 1,100 ft yields 30.480–335.280 m (304.800 m), not the 325.989696 m double conversion; mixed 1,000 ft → 500 m gives 195.200 m.",
        f"{COMMANDS}#f03-f06-f07-f08-f09-f13-f14",
        "",
    ),
    "F07": (
        "Pass", "WellSenseIQ remediation agent",
        "backend/app/services/drilling_meterage.py, backend/app/api/drilling_paths.py, backend/app/schemas/drilling_paths.py",
        "tests/test_remediation_r311.py::test_f07_pending_rejected_and_withdrawn_proposals_preserve_approved_metres, tests/test_drilling_paths.py::test_a31_corrections_supersede_and_pending_evidence_is_excluded",
        "Approved 274.320 m survives pending, rejected and withdrawn proposals; an approved replacement switches exactly once to 304.800 m; a replay of the decision returns 409; a correction of a superseded version returns 409; an as-of read reproduces the earlier certified 150 m / 274.320 m figures.",
        f"{COMMANDS}#f03-f06-f07-f08-f09-f13-f14",
        "Two competing approvals on separate PostgreSQL sessions: blocked (F29).",
    ),
    "F08": (
        "Pass", "WellSenseIQ remediation agent",
        "backend/app/services/drilling_meterage.py (union_length, subtract_ranges, outside_ranges)",
        "tests/test_remediation_r311.py::test_f08_range_maths_survives_empty_trips_and_nesting, ::test_f08_zero_length_trip_does_not_crash_the_rollup, tests/test_drilling_paths.py::test_a27_a28_exact_conversion_and_union_arithmetic",
        "Empty, all-degenerate (120–120 trip), duplicate 90–150, adjoining and nested ranges all resolve without exception: 0–100 ∪ 90–150 ∪ 90–150 = 150 m; 50 randomized union invariants hold; a zero-length trip no longer raises.",
        f"{COMMANDS}#f03-f06-f07-f08-f09-f13-f14",
        "",
    ),
    "F09": (
        "Pass", "WellSenseIQ remediation agent",
        "backend/app/services/drilling_paths.py (_resolve_mh_authority), backend/app/services/sow_adjustment.py, backend/app/models/sow_adjustment.py",
        "tests/test_remediation_r311.py::test_f09_late_mh_requires_a_real_approved_revision, tests/test_drilling_paths.py::test_a24_late_mh_is_added_once_and_never_extends_the_original_plan",
        "Missing/blank/unknown/pending/void/unrelated references all refuse MH activation with a precise reason; a matching approved revision activates MH-01 exactly once; a repeat returns 409; no AFE is created by the engineering approval. PH scope and metreage are untouched by the refusals.",
        f"{COMMANDS}#f03-f06-f07-f08-f09-f13-f14",
        "",
    ),
    "F10": (
        "In progress", "WellSenseIQ remediation agent",
        "backend/app/services/drilling_paths.py (mapping_preview, mapping_apply), backend/app/api/drilling_paths.py, backend/alembic/versions/b41f7c9d2e63_*.py",
        "tests/test_schema_migration_r311.py::test_f01_mapping_is_recorded_and_creates_one_default_path",
        "Per-workspace mapping preview and idempotent apply are implemented with an audited batch ledger; a repeat run creates nothing and the migration repair records its own batch. The four write/report flag combinations, the two-workspace run and the legacy-reader flattening check are not yet exercised.",
        f"{COMMANDS}#f01-f02-f27-schema-and-migration",
        "Rollout-flag matrix and legacy-client save protection still need their scenario tests (A21, A22).",
    ),
    "F11": (
        "Open", "unassigned",
        "frontend/src/components/WellConfigurationDialog.tsx, PlanAdjustmentDialog.tsx",
        "-",
        "Backend groundwork exists (revision authority, adds_path_type, no Draft rollback in the service) but the Add Main Hole journey has not been driven through the UI, and PH logging during an open proposal is unverified.",
        "",
        "Browser walkthrough pending; requires the frontend build and a UI test.",
    ),
    "F12": (
        "In progress", "WellSenseIQ remediation agent",
        "backend/app/services/drilling_paths.py (initiate_sidetrack)",
        "tests/test_drilling_paths.py::test_a25_sidetrack_gates_and_unplanned_origin_for_life, ::test_a05_nested_sidetrack_and_invalid_links_are_refused",
        "A kick-off must now be covered by verified new-hole evidence effective at the decision instant (gaps, undrilled intervals and later readings refused); nested ST-01/ST-02 and the unplanned origin are exercised.",
        f"{COMMANDS}#drilling-paths-suite",
        "Incident/tie-in separation and the ambiguous-boundary case are not yet covered (A04, A25).",
    ),
    "F13": (
        "In progress", "WellSenseIQ remediation agent",
        "backend/app/services/drilling_meterage.py (meterage_rollup, _pending_proposed_by_path)",
        "tests/test_remediation_r311.py::test_f13_pending_proposal_is_reported_as_a_separate_delta, tests/test_drilling_paths.py::test_a30_a32_planned_remaining_out_of_plan_enlargement_and_period_split",
        "The pending figure is now derived from real draft revisions (3,000 approved with a 1,000 proposal → pending 1,000 and delta −2,000) instead of the hardcoded \"0\"; the §8 metre fixtures (original 100, revised 200, actual 190, remaining 30, outside 20) reproduce; voiding a proposal clears the pending figure.",
        f"{COMMANDS}#f03-f06-f07-f08-f09-f13-f14",
        "First-authorized-target semantics for a revision that replaces a draft need a dedicated case.",
    ),
    "F14": (
        "In progress", "WellSenseIQ remediation agent",
        "backend/app/services/sow_adjustment.py (_validate_plan_grid), backend/app/models/sow_adjustment.py, backend/app/schemas/sow_adjustment.py",
        "tests/test_remediation_r311.py::test_f14_plan_revision_validates_each_path_independently",
        "Revision rows now carry path, occurrence and work kind; ordering is validated per path (PH 0–1,000 with MH 0–3,000 is accepted, a reversed pair on one path is refused with 'on this path'); duplicate occurrences are refused.",
        f"{COMMANDS}#f03-f06-f07-f08-f09-f13-f14",
        "Signed day/metre deltas, the financial-impact preview and the +7/+7-with-3-cancelled-days case are not yet implemented.",
    ),
    "F15": ("Open", "unassigned", "backend/app/services/afe.py", "-", "AFE coverage, estimate rebase and supplementary/replacement funding are unchanged in this wave.", "", "FIX-PLAN §4 F15."),
    "F16": ("Open", "unassigned", "backend/app/services/daily_cost.py, backend/app/api/daily_cost.py", "-", "Path worksheets on one daily header are unchanged in this wave.", "", "FIX-PLAN §4 F16."),
    "F17": ("Open", "unassigned", "backend/app/services/daily_cost.py, frontend/src/pages/DailyCostSheet.tsx", "-", "Late catalogue items in every entry method are unchanged in this wave.", "", "FIX-PLAN §4 F17."),
    "F18": ("Open", "unassigned", "backend/app/services/daily_cost.py", "-", "Planned-work service classification is unchanged in this wave.", "", "FIX-PLAN §4 F18."),
    "F19": ("Open", "unassigned", "backend/app/services/daily_cost.py, cost_intelligence.py", "-", "Common-cost allocation and consolidated expenditure are unchanged in this wave.", "", "FIX-PLAN §4 F19."),
    "F20": ("Open", "unassigned", "backend/app/services/operations/*.py", "-", "Operations chronology is unchanged in this wave.", "", "FIX-PLAN §5 F20."),
    "F21": ("Open", "unassigned", "backend/app/services/operations/*.py, domain/operations/accounting.py", "-", "Hours and day fractions across paths are unchanged in this wave.", "", "FIX-PLAN §5 F21."),
    "F22": ("Open", "unassigned", "backend/app/services/{mud_cost,lih_cost,fuel_cost,invoice_*,cost_reconciliation}.py", "-", "Mud/LIH/fuel/invoice reconciliation is unchanged in this wave.", "", "FIX-PLAN §5 F22."),
    "F23": ("Open", "unassigned", "backend/app/services/well_lifecycle.py, models/rig_well.py", "-", "Rig, block and policy history are unchanged in this wave.", "", "FIX-PLAN §5 F23."),
    "F24": ("Open", "unassigned", "backend/app/services/operations/{survey_import,well_path}.py", "-", "Survey import and branch diagrams are unchanged in this wave.", "", "FIX-PLAN §5 F24."),
    "F25": ("Open", "unassigned", "backend/app/services/{business_dashboard,casing_policy_report}.py", "-", "Annual and commercial reporting are unchanged in this wave.", "", "FIX-PLAN §5 F25."),
    "F26": (
        "In progress", "WellSenseIQ remediation agent",
        "backend/tests/test_remediation_r311.py, backend/tests/test_schema_migration_r311.py, backend/tests/test_drilling_paths.py, evidence/subtest-manifest.csv, evidence/validate_register.py",
        "evidence/validate_register.py, tests/test_drilling_paths.py::test_a31_corrections_supersede_and_pending_evidence_is_excluded (SQLite fixture lifecycle)",
        "Executable regressions were added for F03/F06/F07/F08/F09/F13/F14 and the schema chain; the SQLite teardown cycle is fixed; A05's duplicate-master fixture is repaired; A31 was rebased on the corrected correction contract; every placeholder `plan_adjustment_id` became a negative test beside a real approved revision. The full 46-scenario manifest is not yet complete (see the manifest's coverage column).",
        f"{COMMANDS}#register-validation",
        "12 of the 46 scenarios have executable coverage today; the rest remain Open.",
    ),
    "F27": (
        "Blocked", "WellSenseIQ remediation agent",
        "backend/tests/test_schema_migration_r311.py, evidence/PG18.6-HARNESS.md",
        "tests/test_schema_migration_r311.py (4 tests)",
        "Rehearsed on SQLite: fresh chain, populated pre-change database, upgrade twice, single head, forward-repair batch, interrupted-retry safety (the repair is inspection-guarded) and affected-table metadata parity. PostgreSQL 18.6 execution blocked.",
        f"{COMMANDS}#f01-f02-f27-schema-and-migration",
        "PostgreSQL 18.6 fixture unavailable in this sandbox; run evidence/PG18.6-HARNESS.md.",
    ),
    "F28": (
        "Blocked", "unassigned",
        "backend/app/services/backup.py",
        "-",
        "Archive generations and their restores reference the new tables (wellbore_mapping_batches, evidence provenance) but no restore has been rehearsed against PostgreSQL 18.6.",
        "",
        "Blocked on the PostgreSQL 18.6 fixture; the legacy/enhanced archive inventory is unchanged code and needs its own rehearsal.",
    ),
    "F29": (
        "Blocked", "unassigned",
        "backend/tests/ (concurrency), evidence/PG18.6-HARNESS.md",
        "-",
        "Row locks, expected-revision checks and single-decision guards are implemented (F07/F03/F09), but overlapping PostgreSQL 18.6 transaction traces cannot be produced here.",
        "",
        "Blocked on PostgreSQL 18.6.",
    ),
    "F30": (
        "In progress", "WellSenseIQ remediation agent",
        "evidence/validate_register.py, evidence/results.csv",
        "evidence/validate_register.py",
        "A machine check enforces the 84-row ID set, unique IDs, the five allowed statuses, required proof fields for every Pass row and the existence of every evidence link. The source-level before/after reconciliation of historical financial and operational totals is not yet produced.",
        f"{COMMANDS}#register-validation",
        "Historical reconciliation across wells/AFEs (owed for A10, A18, A45) is outstanding.",
    ),
}

ACCEPTANCE = {
    "A01": ("Blocked", "tests/test_schema_migration_r311.py::test_f01_mapping_is_recorded_and_creates_one_default_path covers the four-section legacy well and a repeated migration; PostgreSQL 18.6 and the full four-section fixture are blocked.", "F01"),
    "A02": ("Open", "Completion-only and re-added scope behaviour is unchanged in this wave.", ""),
    "A03": ("In progress", "PH/MH/ST creation and event-based WB identity exist; the five-MH WELL-101 execution case is not run end to end.", ""),
    "A04": ("In progress", "Cross-path overlap and the branch origin are implemented; the 12¼″/8½″ incident-versus-kick-off example is not executed.", ""),
    "A05": ("Pass", "tests/test_drilling_paths.py::test_a05_nested_sidetrack_and_invalid_links_are_refused — nested ST-01/ST-02, foreign parent refused, unique codes, no self-parenting.", ""),
    "A06": ("In progress", "Distinct occurrence identities are enforced (F03); the two-same-size-sections-in-one-path rate and mud cases are not executed.", ""),
    "A07": ("Open", "Plan-adjustment day arithmetic (+7 / +7 with 3 cancelled) is unchanged in this wave.", ""),
    "A08": ("Open", "Emergency report during a pending financial approval is unchanged in this wave.", ""),
    "A09": ("Open", "One-header path worksheets are unchanged in this wave.", ""),
    "A10": ("Open", "The $8.05m drilling / $9.25m lifecycle reconciliation is outstanding.", ""),
    "A11": ("Open", "Common-cost 20/60/20 allocation is unchanged in this wave.", ""),
    "A12": ("Open", "Supplementary versus replacement funding is unchanged in this wave.", ""),
    "A13": ("Open", "Operations day arithmetic across paths is unchanged in this wave.", ""),
    "A14": ("Open", "The 25-hour rejection case is unchanged in this wave.", ""),
    "A15": ("Open", "Rig handover with Mud history is unchanged in this wave.", ""),
    "A16": ("Open", "Mud/LIH/fuel/invoice balance cases are unchanged in this wave.", ""),
    "A17": ("Open", "Survey and branch-diagram cases are unchanged in this wave.", ""),
    "A18": ("Open", "Historical grouping and certified totals are unchanged in this wave.", ""),
    "A19": ("Open", "Annual cohort counts are unchanged in this wave.", ""),
    "A20": ("Open", "Role-restricted and restored-backup reads are unchanged in this wave.", ""),
    "A21": ("In progress", "Unambiguous legacy saves are refused rather than flattened (F03), and the migration repair is idempotent; the stale-revision, interrupted-migration and both-archive restore cases are blocked on PostgreSQL 18.6.", "F27"),
    "A22": ("Open", "Browser, import preview, keyboard and export walkthroughs are unchanged in this wave.", ""),
    "A23": ("Pass", "tests/test_drilling_paths.py::test_a23_ph_only_configuration_has_no_mh_placeholder_and_defaults_unchanged — PH-only with no MH placeholder or instances; the conventional MH-01 default is unchanged.", ""),
    "A24": ("In progress", "tests/test_drilling_paths.py::test_a24_late_mh_is_added_once_and_never_extends_the_original_plan — a real approved revision activates MH once and the original 3,000 m freeze is untouched; the UI rejection/withdrawal/retry journey is outstanding.", ""),
    "A25": ("In progress", "tests/test_drilling_paths.py::test_a25_sidetrack_gates_and_unplanned_origin_for_life — advance initiation is refused everywhere and the origin stays unplanned; the incident-only and nested-approval variants are outstanding.", ""),
    "A26": ("Open", "Urgent ST before commercial approval is unchanged in this wave.", ""),
    "A27": ("In progress", "Exact 0.3048 conversions and the legacy 3.281 reproduction are asserted (tests/test_drilling_paths.py::test_a27_a28...); the 3,281 ft as-issued/restored-archive comparison is blocked on F28.", ""),
    "A28": ("In progress", "Ten 1-ft adjoining increments total 3.048 m and a mixed 1,000 ft → 500 m interval is 195.200 m (F06/F08 tests); the survey-header variant is outstanding.", ""),
    "A29": ("Open", "The end-to-end 1,000 ft carry through every commercial module is outstanding.", ""),
    "A30": ("In progress", "tests/test_drilling_paths.py::test_a30_a32... reproduces 200 planned / 190 actual / −10 variance / 30 remaining / 20 outside; the §8 PH-enlargement-to-3,150 m journey is outstanding.", ""),
    "A31": ("Pass", "tests/test_drilling_paths.py::test_a31_corrections_supersede_and_pending_evidence_is_excluded and tests/test_remediation_r311.py::test_f07... — 150 m before, 145 m after approval, as-issued 150 m still readable, trip does not erase length, repeated evidence adds no metres.", ""),
    "A32": ("In progress", "Remaining/outside per path and the missing-boundary flag are asserted; the year-end measured-split variant is outstanding (blocked on Operations reporting).", ""),
    "A33": ("Open", "Scope-diff against draft estimates and submitted AFEs is unchanged in this wave.", ""),
    "A34": ("Open", "Later ST funding against existing coverage is unchanged in this wave.", ""),
    "A35": ("Open", "The $100/day → $120/day SOW service case is unchanged in this wave.", ""),
    "A36": ("Open", "The 8 × $12.50 = $100 late-chemical case is unchanged in this wave (F05/F17 open).", ""),
    "A37": ("Open", "New-item flows after each AFE state are unchanged in this wave.", ""),
    "A38": ("Open", "New additive/fuel/bit/tangible pricing is unchanged in this wave.", ""),
    "A39": ("Open", "Unestimated services across Planned/UPA/NPT are unchanged in this wave.", ""),
    "A40": ("Open", "Every late-item entry method is unchanged in this wave.", ""),
    "A41": ("Open", "Dated price and revision cases are unchanged in this wave.", ""),
    "A42": ("Open", "Missing UOM/FX and exception cases are unchanged in this wave.", ""),
    "A43": ("Blocked", "Concurrent first use of a supplemental price needs distinct PostgreSQL 18.6 sessions.", "F29"),
    "A44": ("Open", "Later SOW coverage of an incurred cost is unchanged in this wave.", ""),
    "A45": ("Blocked", "Legacy archive restore and the 1,000.000 m versus 1,000.049 m comparison need the PostgreSQL 18.6 fixture and the restore rehearsal.", "F28"),
    "A46": ("Open", "The end-to-end journey needs the commercial workflows (F05/F15–F19) that remain Open.", ""),
}

GATES = {
    "G01": ("In progress", "Base and candidate references, the measured baseline, fixture definitions and a named owner/test plan per ID are recorded in evidence/results.csv and evidence/COMMANDS.md; the key/unit/price inventories are partial.", ""),
    "G02": ("Blocked", "SQLite shows fresh and prior-schema paths, repeat mappings, ORM parity and no infrastructure diff; isolated PostgreSQL 18.6 version evidence is missing.", "F27"),
    "G03": ("In progress", "MH-only, PH-only, PH+MH, late MH, nested ST, invalid lineage and duplicate identities are exercised through the API; the effective-approval UI walkthrough and PostgreSQL concurrency traces are outstanding.", ""),
    "G04": ("In progress", "Every metre fixture in §8, the legacy comparison helper, the zero-length trip, correction rejection/approval and first-advance attribution are exercised; the WAT boundary case remains with the period reporting work.", "WAT boundary and period attribution across a month end are not yet exercised; the commercial carry through §8 fixtures needs F15/F16."),
    "G05": ("Open", "Reconciled finance requires F04/F05/F15–F19/F22, which are Open or partially delivered.", ""),
    "G06": ("Open", "Operations and management acceptance requires F20–F25.", ""),
    "G07": ("Blocked", "CI-equivalent focused and full suites are recorded for SQLite; browser/role checks, PostgreSQL 18.6 races and both archive restores are missing.", ""),
    "G08": ("Blocked", "Release decision: HOLD. 84-row completeness passes mechanically, but Blocked and Open rows above are unproven, so no readiness can be declared.", ""),
}


def main() -> None:
    with TEMPLATE.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
        fieldnames = list(rows[0].keys())

    out = []
    for row in rows:
        identifier = row["ID"]
        if identifier in STATUS:
            status, owner, files, tests, actual, link, blocker = STATUS[identifier]
        elif identifier in ACCEPTANCE:
            status, actual, blocker = ACCEPTANCE[identifier]
            owner = "WellSenseIQ remediation agent"
            files = "see the linked fix row"
            tests = acc_tests(identifier)
            link = f"{COMMANDS}#acceptance-scenarios" if status == "Pass" else ""
        elif identifier in GATES:
            status, actual, blocker = GATES[identifier]
            owner = "WellSenseIQ remediation agent"
            files = "evidence/results.csv"
            tests = "evidence/validate_register.py"
            link = f"{COMMANDS}#register-validation"
        else:  # pragma: no cover - the ID set is fixed
            raise SystemExit(f"Unhandled verification id {identifier}")

        if row["ID"][0] in {"A", "G"} and not blocker:
            first = actual.split(". ")[0].rstrip(".")
            blocker = f"Outstanding evidence: {first[0].lower() + first[1:]}."

        row.update({
            "Owner": owner,
            "Affected files": files,
            "Tests and variants": tests,
            "Actual result": actual,
            "Evidence link": link,
            "Tested SHA": TESTED_SHA,
            "Status": status,
            "Blocker or follow-up": blocker,
        })
        out.append(row)

    with RESULTS.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(out)
    print(f"wrote {RESULTS.relative_to(HERE.parent.parent.parent.parent)} with {len(out)} rows")


def acc_tests(identifier: str) -> str:
    mapping = {
        "A05": "tests/test_drilling_paths.py::test_a05_nested_sidetrack_and_invalid_links_are_refused",
        "A23": "tests/test_drilling_paths.py::test_a23_ph_only_configuration_has_no_mh_placeholder_and_defaults_unchanged",
        "A24": "tests/test_drilling_paths.py::test_a24_late_mh_is_added_once_and_never_extends_the_original_plan",
        "A25": "tests/test_drilling_paths.py::test_a25_sidetrack_gates_and_unplanned_origin_for_life",
        "A27": "tests/test_drilling_paths.py::test_a27_a28_exact_conversion_and_union_arithmetic",
        "A30": "tests/test_drilling_paths.py::test_a30_a32_planned_remaining_out_of_plan_enlargement_and_period_split",
        "A31": "tests/test_drilling_paths.py::test_a31_corrections_supersede_and_pending_evidence_is_excluded",
        "A01": "tests/test_schema_migration_r311.py::test_f01_mapping_is_recorded_and_creates_one_default_path",
    }
    return mapping.get(identifier, "-")


if __name__ == "__main__":
    main()
