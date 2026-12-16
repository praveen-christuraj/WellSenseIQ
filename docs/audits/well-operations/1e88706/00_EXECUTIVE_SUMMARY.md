# Executive Summary

**Review the time definitions before approving changes to issued reports.** A one-hour Planned activity allocated NPT falls into different buckets across helpers. A separate test expects 54 days where the API returns 1.0. The current milestone rule, older guide and regression expectations disagree. Neither observation establishes a production misstatement. The first decision is what each KPI must mean.

Branch work at 1e8870661919eb248e3265dd314789e1d030eff0 (origin/main). Investigation only. No application edits, fixes, commits or deployment. Across 19 guarded routes, 112 API declarations and 20 Operations tables the review traced well selection, planning, sources, review, daily close, amendments, sequence outcomes, reporting, charts and retention. 15 browser routes including the draft editor. See [scope and exclusions](17_AUDIT_COVERAGE_AND_LIMITATIONS.md).

## Verification
* Graphify 0.9.130 local AST installed and verified. Two builds agreed on 14,249 nodes and 50,082 edges. Existing import graph preserved. Keploy 3.8.4+oss installed and partially verified. One public health fixture replayed successfully three times after header correction. No native recordings.
* Frontend build, export/import checks, well visuals and five additional isolated probes passed. Two Operations frontend checks and design lint failed. SQLite baseline 470 passed, 107 failed. Operations rerun 63 passed, 12 failed. [Scenario matrix](12_TEST_COVERAGE_AND_REGRESSION_REPORT.md) has 43 passes, 15 partial and two failures across 60 scenarios.
* Ten consolidated findings. P0 0, P1 0, P2 5, P3 4, P4 1. These reflect evidence in this scope, not an assurance that other defects are absent. Four open [decisions](15_PRODUCT_OWNER_DECISIONS.md) cover time buckets, day origin, variance recognition and scale targets.

## Ten recommended improvements in review order
| Order | Finding | Recommendation | Benefit or risk addressed | Verification |
| --- | --- | --- | --- | --- |
| 1 | WO-CALC-01 | Unify dual-axis time accounting (Activity type vs Allocation) from exact integer minutes, label-only SP, and block contradictory pairs. | Different grains can look like conflicting downtime. Persistence through submission of this exact combination was unverified at baseline. | Run `tools/check_math.py` and `operations_accounting_unittest.py` with mixed classification and allocation. |
| 2 | WO-CALC-02 | Adopt milestone-first schedule origin (`actual days from milestone` → `programme start` → `first submitted period` → unknown); show printed DFS as cross-check only. | Choice changes apparent schedule position and may mislead reconciliation. No proof that printed 54 is authoritative. | Run `test_operations_workflow.py:77` and `test_operations_schedule.py:59`. Compare 1 day after milestone vs printed 54. |
| 3 | WO-WF-01 | Keep variance strictly at closed-code level (`timeline_variance_hours` / `variance_hours` are `None` on lines and open codes) and return `total_variance_hours` over distinct closed codes. | Consumers cannot safely sum repeated per-line figures. Failing contracts reduce confidence in corrections. | Run `test_operations_timeline_hours.py` on isolated SQLite and compare item vs row vs review payload. |
| 4 | WO-TEST-01 | Seed and select a real Planned row (non-empty `block_ids`) in both bulk-assign tests. | Two tests gave no evidence that the planned cause rule still works for a real selected row. | Run `test_operations_codes.py:169` and `:290` with their updated fixtures. |
| 5 | WO-TEST-02 | Update stale provenance key set (`coded_npt`, `coded_upa`), export note wording (`planned minus confirmed hours`), and guide topic set (`well-path`). | Brittle set and phrase checks prevented deeper arithmetic and study assertions from executing. | Run the three named failing cases in `results.csv`. |
| 6 | WO-TEST-03 | Rewrite `.agent/tools/operations-overview-check.jsx` against the live Command Centre / KPI components (removing the deleted `Overview` import). | No current frontend assertion from this runner for missing or legacy block arrays. | Bundle and run `operations-overview-check.jsx` (per Makefile recipe). |
| 7 | WO-UX-01 | Distinguish zero workspace/accessible records, an empty rig, and an active search filter in `ScopeDirectory.tsx`. | An empty workspace looks like an active filter. Users have no matching filter to clear. | Open Daily reports as the first owner before creating rigs. |
| 8 | WO-TEST-04 | Align `.agent/tools/operations-codes-check.jsx` assertions with `CorrelationsPanel.tsx` and `Analytics.tsx` `figureKey="time-allocation"`. | Stale guidance/wording assertions stopped the runner before later interaction checks. | Run `operations-codes-check.jsx` on the supplied synthetic library. |
| 9 | WO-DOC-01 | Differentiate invariant field matrix (`describe_missing`) from configurable submission gates (`OpsSettings`) in `requirements.py` and `daily-workflow.md`. | Unqualified guidance can cause avoidable refusal during daily close. | Compare NPT and UPA with causes but no operation under both switch values. |
| 10 | WO-PERF-01 | Profile realistic PostgreSQL history first; keep bounded detail / SQL aggregates deferred pending D4 workload targets. | Larger ranges may lengthen waits and increase memory. No breached response target was established. | Run `tools/scale.py` and compare `evidence/scale.txt`. |

> *Column-alignment fix (2026-12-16):* The original `1e88706` table omitted the `Recommendation` column so `Benefit or risk addressed` and `Verification` were shifted left; restored cleanly above.

## Remediation status (`arena/999319d7-wellsenseiq`, 2026-12-16)
* **Shipped & verified (`API 0.42.0` · Alembic `f3a9c1e24b78`, down `c9e4b2a17f83`):** All 6 approved implementation recommendations (dual-axis integer-minute accounting with Hamilton largest-remainder reconciliation, label-only whole-minute SP & legacy `SP → PT` folding, hard 24 h ceiling & cross-boundary split/quarantine with lineage, milestone-first schedule origin, immutable reopen revision snapshots & `closed_by_report_id` `system-overrun` reversal on reopen/reject, combined-scope `scope_sections`, `include_drafts=false` default & `rejected` exclusion, optimistic concurrency `expected_updated_at`, plus `bulk_assign` full-report metric recompute) plus `WO-TEST-01..04`, `WO-UX-01`, `WO-DOC-01`, and audit-doc fixes (`daily-workflow.md`, `plan.md`, `allocation.html`, `Daily-allocation.xlsx`). Zero JSON columns added; `docs/SECURITY_ROUTE_INVENTORY.json` regenerated with `violations: []`.
* **Deferred / pending:** `WO-PERF-01` (D4) awaits PostgreSQL workload sizing and p95 targets. `backend/tests/test_operations_*.py` were updated and syntax-checked (`py_compile`), but `pytest` and `gh` were intentionally not run per user instruction; see [12_TEST_COVERAGE_AND_REGRESSION_REPORT.md](12_TEST_COVERAGE_AND_REGRESSION_REPORT.md) for the **20/20** stdlib `unittest` + `TestClient` suite results.

## Review path
Start with [workbook](review.xlsx), [findings](13_MASTER_FINDINGS_REGISTER.md) and [14 diagrams](DIAGRAMS.md). Use the following report index to examine source and reproduce individual checks.

- [01 REPOSITORY ARCHITECTURE](01_REPOSITORY_ARCHITECTURE.md)
- [02 GRAPHIFY INTEGRATION](02_GRAPHIFY_INTEGRATION.md)
- [03 KEPLOY INTEGRATION](03_KEPLOY_INTEGRATION.md)
- [04 WELL OPERATIONS PAGE INVENTORY](04_WELL_OPERATIONS_PAGE_INVENTORY.md)
- [05 WORKFLOW AND CODE FLOW ANALYSIS](05_WORKFLOW_AND_CODE_FLOW_ANALYSIS.md)
- [06 FUNCTIONAL AND BUSINESS RULE AUDIT](06_FUNCTIONAL_AND_BUSINESS_RULE_AUDIT.md)
- [07 OPERATIONAL CALCULATION AUDIT](07_OPERATIONAL_CALCULATION_AUDIT.md)
- [08 UI UX AUDIT](08_UI_UX_AUDIT.md)
- [09 BACKEND DATABASE ARCHITECTURE AUDIT](09_BACKEND_DATABASE_ARCHITECTURE_AUDIT.md)
- [10 PERFORMANCE AUDIT](10_PERFORMANCE_AUDIT.md)
- [11 CONTROL AND GOVERNANCE REVIEW](11_CONTROL_AND_GOVERNANCE_REVIEW.md)
- [12 TEST COVERAGE AND REGRESSION REPORT](12_TEST_COVERAGE_AND_REGRESSION_REPORT.md)
- [13 MASTER FINDINGS REGISTER](13_MASTER_FINDINGS_REGISTER.md)
- [14 RECOMMENDED DEVELOPMENT ROADMAP](14_RECOMMENDED_DEVELOPMENT_ROADMAP.md)
- [15 PRODUCT OWNER DECISIONS](15_PRODUCT_OWNER_DECISIONS.md)
- [16 TOOL CHANGE MANIFEST](16_TOOL_CHANGE_MANIFEST.md)
- [17 AUDIT COVERAGE AND LIMITATIONS](17_AUDIT_COVERAGE_AND_LIMITATIONS.md)
