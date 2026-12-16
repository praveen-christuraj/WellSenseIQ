# WellSenseIQ Well Operations remediation — progress and validation report

**Review branch:** `arena/8a06147c-wellsenseiq`
**Base:** `c67199d0cfb7dc9ad3e3103eeef3bc6b95ab30b6`
**Final code revision:** same base (working-tree changes only; no commit)
**Report date:** 2026-12-16
**Recommendation:** **Do not release this as a completed remediation.** Six specified pytest cases are now repaired and passing, A1 has a first implementation, A2 has a targeted timestamp/concurrency improvement, and local frontend/standalone checks pass. But B1/B2, most mandatory matrix cases, PostgreSQL 18.6, complete spill reconciliation and browser/export verification are unfinished. The full backend suite has 95 failures; no baseline full-suite run exists to classify them as pre-existing.

## 1. Executive progress

The user authorized running pytest after the previous turn, but explicitly did not authorize GitHub checks (`gh`); no `gh` command or hosted CI run was performed. No commit, push, PR, deployment, production migration, or production data access occurred.

The starting working tree was clean on the active branch. `git fetch origin main` succeeded, and fetched main was the same commit as the branch base. The implementation now contains changes in the Operations report service, named regression tests, a standalone regression test, the security CI workflow, the advisory panel font token, and this report/checklist.

### Work completed

- **A1 operating-date enforcement (partial implementation):** report creation and save now require a positive period inside the workspace-configured operating-day window, and save/submit readiness checks same-well, same-scope current active intervals using actual half-open UTC instants. The March 3/copy-of-March-2 header regression and a valid 12-hour partial day are tested. However restore and every alternate write path are not fully audited/tested, DST/non-24-hour windows are untested, and database-level cross-process race serialization is not proven.
- **A2 spill/concurrency (partial implementation):** every successful spill save advances the destination report's `updated_at` strictly beyond its prior value and records the actor; the destination row is selected `FOR UPDATE`. An existing standalone regression now opens a pre-existing destination, verifies its update stamp advances after transfer, and verifies its stale save gets 409. Existing split/quarantine/idempotence checks also pass. This does **not** establish consistent lock ordering for opposite simultaneous transfers, PostgreSQL behavior, source-edit reconciliation across all lineage cases, or concurrent submit/transfer safety.
- **C1–C6:** all six named tests were individually re-run and pass, and the full Operations pytest family passes. Repairs preserve the intended contracts: confirmed-only summaries exclude drafts; explicit draft preview is labeled; completion ROP is N/A; UPA fixture supplies a real workspace Operations code; closed-code outcome is reflected without duplicating line variance; correction preserves review data and code links through a resuggest; the workflow fixture has a valid planned-start anchor for authoritative checkpoint position.
- **D1:** the standalone unittest discovery command is now added to the backend CI job, alongside pytest, with both steps configured to run even if the other test family fails, provided dependency installation succeeded. The one authorized design-lint correction changes `fontSize: 11.8` to the existing `11.5` token scale.

### Not completed

- **B1/B2:** no unique elapsed well-time/overlap interval-union KPI was added, no conflict-aware combined categorical breakdown, no page-wide reporting parity work, no actual PDF/CSV/XLSX value audit, and no browser review.
- Spill-path completeness, database concurrency and PostgreSQL-specific tests remain incomplete.
- The broad T01–T20 acceptance matrix was not fully exercised.
- No Keploy replay/recording and no 1,000-report/4,000-block performance benchmark were possible.

## 2. Baseline, environment and exact test results

### Repository/runtime

- Starting tree: clean. Branch `arena/8a06147c-wellsenseiq`, HEAD `c67199d0cfb7dc9ad3e3103eeef3bc6b95ab30b6`.
- Fetched `origin/main` tip and branch HEAD were identical; no intervening main commits.
- `.python-version` pins Python 3.12.16, but only Python 3.11.2 is installed. An attempted isolated runtime download failed during TLS handshake to the approved Python standalone distribution host. I used a disposable `.venv` with the repository's hash-locked `requirements-dev.txt` to execute tests on Python 3.11.2; therefore this is **not** an exact pinned-Python run.
- `.node-version` pins Node 22.23.4. I used the exact Node 22.23.4 npm-distributed runtime for frontend commands. `frontend/npm ci` installed 216 packages and reported one moderate vulnerability; no dependency or lockfile updates were made.
- Tests use the repository fixtures' temporary SQLite databases. Standalone checks exercised disposable SQLite; no business/development database was targeted.

### Before/after

| Check | Starting evidence | Final evidence |
|---|---|---|
| Operations pytest family | Fresh baseline: **69 passed, 6 failed, 75 total** | `cd backend && ../.venv/bin/python -m pytest -q tests/test_operations*.py --tb=short`: **76 passed**, 65 warnings, 182.23 s. Includes one new A1 test. |
| Named C1–C6 | Same six baseline failures | Each named case run alone: **1 passed each**; full Operations family also passes. |
| Standalone checks | First attempt before dependencies: 4 passed; import error (`fastapi` missing) | `PYTHONPATH=backend .venv/bin/python -m unittest discover -s backend/checks -p '*unittest.py' -v`: **20 passed**, 47.799 s. |
| Cross-boundary standalone case | Initially exposed missing destination stamp advancement through the check | Dedicated `ApiWorkflowTests.test_cross_boundary_split_and_quarantine`: **1 passed**, including stale destination 409 and updated stamp assertion. |
| Full backend pytest | Not run at baseline | `cd backend && ../.venv/bin/python -m pytest -q`: **483 passed, 95 failed**, 428 warnings, 1,778.78 s. Failures span AFE, dashboards, costing, invoices, master data, well lifecycle/progress and other non-Operations modules. No full-suite baseline exists, so none are labelled definitively pre-existing. The Operations-family suite itself is green. |
| Frontend build | Not run | `npm exec --yes --package=node@22.23.4 -- npm run build`: passed TypeScript + Vite build. Existing warnings: `node:fs/promises` browser externalization and large chunks >500 kB. |
| Frontend security | Not run | `npm exec --yes --package=node@22.23.4 -- npm run test:security`: passed (CSV/XLSX formula, quoting, limits, text-roundtrip checks). |
| Operations checks | Not run | `make operations-codes-check`, `make operations-overview-check`, `make well-visuals-check`: all passed with pinned Node provided on PATH. |
| Design lint | Initially one AdvisoryPanel 11.8 violation | `make design-lint`: passed, 332 files, 0 violations. |
| Shared UI rendered check | Not run | `make ui-check`: **failed 1 of 117 checks**. Check expects 35 non-Operations interactive chart usages; observed 38 non-Operations + 3 Operations, and no direct ECharts renderers. No chart files were changed in this work; issue left untouched as outside current changed paths pending baseline comparison. |
| Migration graph | Not run | `cd backend && ../.venv/bin/alembic heads`: one head, `f3a9c1e24b78`. No migration added or needed for changes made. Standalone disposable Alembic round-trip passes. |
| Git diff | Not run | `git diff --check`: passed. |
| PostgreSQL / browser / performance / Keploy / hosted CI | Not run | No PostgreSQL 18.6, browser automation evidence, benchmark runner or Keploy binary available; hosted checks intentionally not run. |

The full backend run was executed with the non-pinned Python 3.11.2 environment described above. It failed in 95 tests, including these families (full exact node identifiers were emitted by pytest): `test_afe.py`, `test_business_dashboard.py`, `test_cost_intelligence.py`, `test_daily_cost.py`, `test_depth_and_usd_standardization.py`, `test_entry_checks.py`, `test_invoice_processing.py`, `test_lih_cost.py`, `test_master_data.py`, `test_ollama_ai.py`, `test_rig_well.py`, `test_scoped_sub_activities_and_well_deletion.py`, `test_service_master.py`, `test_sow_adjustment.py`, `test_usage_reports.py`, `test_well_lifecycle.py`, and `test_well_progress.py`. These areas were not changed, but without a full-suite baseline I cannot assert the failures are unrelated regressions.

## 3. C1–C6 root cause and repair evidence

| Case | Baseline root cause | Change / verified result |
|---|---|---|
| C1 completion summary/ROP | Test created draft and immediately asserted confirmed-only default summary should contain completion; default correctly excludes drafts. | Test now proves default has 0 official reports, explicit `include_drafts=true` identifies completion-only preview, then valid 12-hour submitted completion report appears in default summary. C1 passes alone. AI grounding continues to assert `AvgROP=N/A`. |
| C2 unplanned hours / lead | Submission prerequisite rejected uncoded UPA because the fixture omitted required Operations code. | Shared sequence test helper now creates a valid workspace Operations reference for UPA and sends its `operation_id`; sequence programme remains uncoded. C2 passes alone and retains 20h UPA / -20h effect / +4h closed-code lead / -16h net assertions. |
| C3 export arithmetic | Same UPA submission prerequisite as C2 prevented reaching export. | Shared fixture fix above; bucket/export/arithmetic assertion remains. C3 passes alone. |
| C4 closed-code outcome | Coded line variance was intentionally null but its comparison stayed neutral `on`, falsely implying closed code was on schedule. | `_recompute_baseline` now uses the owning completed code's ahead/behind comparison without writing line variance. C4 passes alone. |
| C5 correction / resuggest | A sparse editor payload omitted a timeline item link; save interpreted it as uncoded and recalculated a line variance, losing the code outcome. | `save_report` retains a previous linked item/code for an identified existing row when the client omits both. Completed-code comparison stays distinct from per-line variance; explicit human directional comparison with rationale is preserved. C5 passes alone, including clear/reopen/reject coverage in neighbouring tests. |
| C6 schedule position | Test's first report had no valid planned start, so no authoritative schedule anchor existed and `lag_series[0]` was correctly absent. | Test fixture now supplies `planned_start_at=2026-11-15T23:00:00Z`, yielding an anchored 1-day point and signed checkpoint position. C6 passes alone. Relative-only/no-anchor behavior remains intentionally unknown in schedule logic. |

## 4. A1/A2 implementation detail and remaining risk

### A1

`reports.py` adds `_validate_operating_window`: it resolves the operating-day interval from current workspace settings and checks positive start/end and containment. It runs at report creation, every save (including header-only changes), readiness, and final submit. `_validate_cross_report_intervals` checks half-open UTC overlap against other same-organization/well/scope current, nondeleted draft/in-review/submitted/approved rows and reports the row, range, and exact minutes as 409. It excludes the current report and uses actual interval instants rather than report-date strings.

The new API test reproduces a March 3 header repeating March 2 00:00–March 3 00:00 WAT and expects 422, while a legitimate 12-hour March 3 period is accepted. The existing whole Operations family passes with this validation enabled.

**Not fully proven:** restore does not yet invoke the new checks; imports/extraction use normal save path but all supplemental/bulk/reopen routes were not exhaustively verified; no specific concurrent period-edit test or PostgreSQL lock/interleaving test was run. Current header restriction assumes configured local operating period resolution and has no non-24-hour/DST edge test. The 23:59 close regression in existing Operations tests continues to pass.

### A2

The existing spill-save path now `FOR UPDATE`s an existing destination report, recomputes target metrics/comparison, writes `updated_by`, and advances `updated_at` monotonically via `_advance_updated_at` (prior timestamp + at least one microsecond when clock time does not advance). A standalone regression starts with an empty destination report opened by another editor, performs the transfer, verifies target timestamp advances, and attempts a stale full replacement; the stale write receives 409. A later save into a submitted target continues to quarantine rather than mutate it.

**Not fully proven:** `FOR UPDATE` is not a consistent global lock order because source is already locked before discovering target; simultaneous opposing transfers can deadlock or race. No independent PostgreSQL sessions, simultaneous target creation, transfer-vs-submit, forced rollback, source-shortening/removal lineage cleanup, or all retry/supplemental paths were tested. Do not treat A2 as complete or claim acceptance for all T10/T11/T18.

## 5. B1/B2 and workflow parity

No B1/B2 product files were changed. Existing `elapsed.py` preserves effort totals and separate scope sections; that behavior is not a substitute for B1's required actual-interval union, unique well elapsed time, overlap duration, and unresolved overlap classification. No API fields, dashboard cards, summary output, labels, or exports were changed for unique time. No export contents were downloaded/parsed, and no full source-to-screen-to-PDF/CSV/XLSX numerical trace was produced. Completion ROP remained covered by C1's API/assistant assertions, not a full screen/export comparison. No desktop/mobile/two-theme keyboard or dirty-navigation browser pass was run.

## 6. T01–T20 acceptance matrix

Status means directly demonstrated in this run, not merely present in source.

| ID | Status | Evidence / gap |
|---|---|---|
| T01 | Partial | Existing accounting Hamilton/duration tests pass; exact three-category 600/600/240 display/pct sample not separately asserted here. |
| T02 | Partial | Existing cap and pairing checks pass; exact 25h category example not separately run. |
| T03 | Partial | Cross-boundary split/lineage standalone regression passes; exact reviewed 24h + 1h two-date example not asserted. |
| T04 | Partial | Existing duration/period checks pass; exact 25h / +1 minute cases not freshly enumerated. |
| T05 | Not run | No explicit 12-hour closure sample apart from C1 12-hour completion report. |
| T06 | Partial | Hamilton reconciliation test passes; exact one/eight-hour sample not specifically asserted. |
| T07 | Partial | Slow-progress subset and boundary standalone checks pass; no fresh 10h + 2h/excess test. |
| T08 | Partial | Boundary splitting, 23:59, and overlap regressions exist and suites pass; exact complete midnight/06:00/gap matrix not rerun individually. |
| T09 | Passed | New March 3 repeated March 2 header test rejects 422; valid part-day accepted. Save and submit invoke same rule. Restore/legacy-mismatch cases remain. |
| T10 | Partial | Empty target stamp advances; stale destination replacement receives 409 in standalone check. Full March 9/10 6h conservation + reloaded deliberate merge not reproduced. |
| T11 | Partial | Existing retry/split quarantine regression passes; shorter source reconciliation and supplemental-document idempotence not verified. |
| T12 | Not run | No union/overlap metrics added or tested. |
| T13 | Partial | Existing report lifecycle/revision tests in Operations and standalone suites pass; no full population audit across every status/export. |
| T14 | Partial | Existing sequence, supersession, skip/overrun and reversal regressions pass; no complete requested combined sequence matrix. |
| T15 | Partial | Existing ROP and completion assertions pass in C1/workflow; no full missing/zero denominator + downloadable export matrix. |
| T16 | Not run | No actual downloadable PDF/CSV/XLSX content reconciliation. |
| T17 | Partial | Existing measurement-only, role/tenant checks pass in suite; retired-reference full acceptance not audited. |
| T18 | Blocked | No PostgreSQL 18.6 service or independent sessions. SQLite does not establish concurrency safety. |
| T19 | Not run | No browser session, viewport/theme/keyboard/unsaved-navigation review. `make ui-check` has one unrelated chart-count failure. |
| T20 | Blocked | No 1,000-report/4,000-block benchmark or Keploy runtime/replay. |

## 7. D1–D3, delivery and changed-file manifest

| File | Requirement | Summary |
|---|---|---|
| `backend/app/services/operations/reports.py` | A1, A2, C4, C5 | Operating-window and cross-report overlap checks; monotonic destination stamp/actor update with target row lock; code outcome comparison behavior; preserve linked sequence on sparse update and manual comparison. |
| `backend/tests/test_operations_workflow.py` | A1, C6 | March 3 copied header/partial window test; valid planned-start anchor in real workflow fixture. |
| `backend/tests/test_operations_codes.py` | C1 | Default-vs-draft summary, explicit include-drafts preview, valid completion submission/default summary assertions. |
| `backend/tests/test_operations_sequence_codes.py` | C2, C3 | Adds valid workspace Operations-code setup to unplanned-line fixture. |
| `backend/checks/operations_accounting_unittest.py` | A2 | Pre-existing destination stamp advances and stale destination save gets 409. |
| `.github/workflows/security.yml` | D1 | Adds standalone unittest job step; both test families execute independently after successful dependency installation. Existing job permissions preserved; hosted CI not run. |
| `frontend/src/components/advisory/AdvisoryPanel.tsx` | D1 | Single 11.8 → 11.5 design scale correction. |
| `docs/audits/well-operations/revision-c67199d/task-checklist.md` | Section 1 | Pre-edit checklist/baseline record. |
| `docs/audits/well-operations/revision-c67199d/implementation-report.md` | Section 9 | This progress report and evidence. |

D2: one Alembic head confirmed (`f3a9c1e24b78`); standalone disposable SQLite migration round-trip passes. No migration was added because changes are code-only. PostgreSQL 18.6, performance, query plans, memory, high-volume fixture and discrepancy report are blocked/not run. D3: Keploy unavailable, no replay or native recording; no authenticated or live traffic captured. The UI rendered check fails one chart-use count assertion: expected 35 non-Operations chart usages but the repository contains 38; assertion message reports 3 Operations charts and no direct renderers. No charts were changed; the issue was not “fixed” by changing its expectation.

## 8. Remaining release blockers, rollback and next steps

**Release blockers:** incomplete A1 restore/edge/concurrency coverage; incomplete A2 atomic lock ordering and PostgreSQL interleavings; B1 unique elapsed/overlap reporting; B2 UI/export parity; 95 failures in the full backend run without a comparable baseline; unverified T01–T20 items; browser, PostgreSQL, performance and Keploy evidence absent. The Python runtime used for testing was not the repository pin. No claim of production readiness is made.

**Minimum next work:** complete A1 restore and legacy repair-prevention tests; design a consistent, ordered multi-report lock strategy for spills and add independent PostgreSQL interleaving/rollback tests; implement shared unique-interval metrics and classifications across APIs and UI/export surfaces; inspect/repair the full-suite failures only after comparing against a clean baseline on Python 3.12.16; run B2 actual file assertions and browser sizes/themes; finish T01–T20; run PostgreSQL/performance and Keploy where approved. Hosted GitHub checks remain intentionally unrun.

**Rollback:** no database migration or stored business data was changed. Revert the Operations code and related tests/workflow if needed. The font correction can be independently restored to 11.8. The generated Python/Node environments and build products are ignored local artifacts; temporary `.tooling-venv` was removed. No historical audit files/workbooks were edited. `git diff --check` is clean.
