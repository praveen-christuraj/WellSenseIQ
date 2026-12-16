# Test Coverage And Regression Report

## Results
Before tool integration the onboarding run started backend pytest -q on SQLite and continued during isolated installation. It ended at 470 passed, 107 failed, 913 warnings in 2,131.19 s. [107 identifiers](evidence/baseline-failures.csv). Many failures report a missing drilling casing policy, including two independently rerun AFE tests. This is not a sequential clean-room comparison.

After installation, backend ../.venv/bin/python -m pytest -q tests/test_operations*.py --tb=short --junitxml=/tmp/wsops.xml gave 63 passed, 12 failed, 64 warnings in 243.64 s. Same 12 Operations failures as full run. [75 case records](evidence/results.csv). No skipped cases in either run. Five independent probes passed in 22.14 s. See tools/probe.py header for invocation in a clean test process. These are separate checks, not extra passes in the suite.

Frontend npm run build and npm run test:security passed. make design-lint failed once at AdvisoryPanel.tsx:137. Bundled and ran the Makefile checks with existing npm ci dependencies. operations-codes-check stopped at line 213, operations-overview-check failed to resolve Overview, well-visuals-check passed with jsdom canvas warnings. No pixel correctness inferred. Keploy results in 03.

## Failure triage
| File | Test | Failure line | Observed |
| --- | --- | --- | --- |
| test_operations_codes | test_bulk_assign_respects_the_activity_type_matrix | tests/test_operations_codes.py:178; tests/test_operations_codes.py:38 | AssertionError: {"detail":[{"type":"too_short","loc":["body","block_ids"],"msg":"List should have at least 1 item after validation, not 0","ctx":{"field_type":"List","min_length":1,"actual_length":0}}]} assert False +  where False = <Response [422 Unprocessable Entity]>.is_success |
| test_operations_codes | test_bulk_assign_refuses_a_cause_on_planned_work | tests/test_operations_codes.py:296; tests/test_operations_codes.py:38 | AssertionError: {"detail":"Select one or more activity blocks before bulk assignment."} assert False +  where False = <Response [422 Unprocessable Entity]>.is_success |
| test_operations_schedule | test_elapsed_basis_ladder_names_each_source | tests/test_operations_schedule.py:62 | TypeError: elapsed_from() got an unexpected keyword argument 'dfs_days' |
| test_operations_sequence_codes | test_a_skipped_activity_releases_its_hours_and_shifts_the_curve | tests/test_operations_sequence_codes.py:166 | AssertionError: assert {'coded_npt',...n', 'sp', ...} == {'npt', 'othe..., 'sp', 'upa'}  Extra items in the left set: 'coded_upa' 'coded_npt' Use -v to get more diff |
| test_operations_sequence_codes | test_the_export_carries_the_buckets_and_the_arithmetic_note | tests/test_operations_sequence_codes.py:660 | assert False +  where False = any(<generator object test_the_export_carries_the_buckets_and_the_arithmetic_note.<locals>.<genexpr> at 0x7ff5084a8ad0>) |
| test_operations_studies | test_review_studies_and_guide_permissions | tests/test_operations_studies.py:89 | AssertionError: assert {'calculation...', 'workflow'} == {'calculations', 'workflow'}  Extra items in the left set: 'well-path' Use -v to get more diff |
| test_operations_timeline_hours | test_an_open_activity_reports_progress_not_a_lead | tests/test_operations_timeline_hours.py:174 | AssertionError: assert None == '0.000' |
| test_operations_timeline_hours | test_the_system_compares_the_matched_activity_in_hours_not_calendar_days | tests/test_operations_timeline_hours.py:207 | AssertionError: assert None == '-3.000' |
| test_operations_timeline_hours | test_an_engineer_correction_recomputes_the_variance_and_survives_a_resuggest | tests/test_operations_timeline_hours.py:237 | AssertionError: assert '15.000' is None |
| test_operations_timeline_hours | test_accepting_and_clearing_a_correction_restores_the_logged_duration | tests/test_operations_timeline_hours.py:297 | AssertionError: assert None == '1.000' |
| test_operations_timeline_hours | test_an_engineer_can_state_the_comparison_when_the_hours_say_otherwise | tests/test_operations_timeline_hours.py:555 | AssertionError: assert None == '2.000' |
| test_operations_workflow | test_real_programme_to_reviewed_daily_kpis | tests/test_operations_workflow.py:242 | assert (1.0 == 54) |

## Scenario matrix
workflow, studies, codes, enhancements, sequence_codes, timeline_hours and well_path refer to backend/tests/test_operations_NAME.py. Numbers are lines. Pass means the specified bounded assertion ran, including earlier assertions inside a later failing test. Partial does not credit unexecuted follow-up steps. Targets for unexecuted cases describe proposed checks only.

| ID | Scenario | Result | Evidence or proposed target | Check or next assertion |
| --- | --- | --- | --- | --- |
| 01 | Select a rig and open an associated well. | Partial | studies folder_counts | Open rig A and ensure well B from rig C is absent |
| 02 | Switch between drilling and completion scope. | Pass | probe.py first test | Same well and day, two distinct scope IDs |
| 03 | Create a draft programme. | Pass | workflow 109 | Draft persists |
| 04 | Import a programme from Excel. | Pass | workflow 111–122 | 118 items, 104 days before edits |
| 05 | Preview a programme without saving. | Pass | workflow 115 | No saved rows before PUT |
| 06 | Study a timeline without changing the source. | Pass | probe.py second test | Study 3 rows, all 200 stored rows unchanged |
| 07 | Activate a programme version. | Pass | workflow 122–124 | 105 days after 24 h adjustment, active edit refused |
| 08 | Supersede an active programme. | Pass | enhancements 46 | Activate second version and inspect prior status |
| 09 | Create a daily report manually. | Pass | probe.py first test | Manual DDR, distinct DCR |
| 10 | File an original document without creating a report. | Pass | workflow 128–131 | Original exists with no report |
| 11 | Extract a daily report from PDF. | Pass | workflow 141–148,368 | Draft needs review, retain source boxes |
| 12 | Extract a daily report from Excel. | Pass | workflow 446,501 | DMR survey and tabular day |
| 13 | Select a date from a multi-day workbook. | Pass | probe.py multiday | Two dated rows, choose second, only second depth appears |
| 14 | Open an existing draft. | Pass | probe.py | GET persisted draft and stamp |
| 15 | Add a supplemental source. | Pass | workflow 561–575 | Supplemental mud sheet preserves DDR identity and blocks |
| 16 | Review duplicate report handling. | Pass | probe.py | Duplicate same scope/day gives 409 |
| 17 | Edit daily report intervals. | Partial | workflow 222–234 | Change boundary in adjacent blocks, maintain total |
| 18 | Review overlapping intervals. | Pass | math and workflow 234 | Overlapping entries rejected 409 |
| 19 | Review missing time intervals. | Partial | math and workflow 580 | Remove 60 min and compare missing minutes and submission tolerance |
| 20 | Review the 23:59 full-day convention. | Pass | workflow 145–153 | 1440 without new row |
| 21 | Review a cross-midnight interval. | Pass | math | 120 minutes across midnight |
| 22 | Review a non-midnight operating-day boundary. | Pass | math | 06 Lagos is 05 UTC |
| 23 | Review missing target depths. | Pass | workflow 580 | Dated checkpoint without depth |
| 24 | Review zero rotating hours. | Pass | math | No rate for 0 rotating hours |
| 25 | Review ROP calculation. | Pass | math and workflow 240 | Matched pair rate and aggregate |
| 26 | Review planned activity classification. | Pass | codes matrix and math | Planned base fields, no cause |
| 27 | Review NPT classification and Cause Code. | Pass | workflow 216–221 | Remove NPT cause and expect refusal |
| 28 | Review UPA classification and Cause Code. | Pass | codes UPA and math | UPA cause required, check policy separately |
| 29 | Apply a Code Library correlation. | Pass | codes correlation_controls | Only mapped criteria preselected |
| 30 | Override an automatic suggestion. | Partial | workflow 198–230 | Override proposed type, save and verify reload |
| 31 | Save a draft without confirming review. | Pass | workflow 472 | Correction alone still blocks submission |
| 32 | Confirm source review. | Pass | workflow 222–231 | Reviewed state retains source identity |
| 33 | Submit a reviewed daily report. | Pass | workflow 235 | Submitted and included in KPIs |
| 34 | Review incomplete report submission behaviour. | Partial | workflow 155 and 221 | Also submit reviewed day outside tolerance |
| 35 | Review sequence budget calculations. | Partial | sequence_codes and timeline_hours | Compare remaining vs realized outcome |
| 36 | Review skipped activity handling. | Partial | sequence_codes 144–166 | Confirm released hours and inspect extra provenance keys |
| 37 | Review activity overrun handling. | Pass | probe.py overrun | 14 h against 12 h, system-overrun source only when enabled |
| 38 | Review submitted report amendment behaviour. | Pass | enhancements 199 | Reopen, 30-day rule, approval and reason |
| 39 | Review dashboard refresh after submission. | Partial | workflow 237 | Fresh GET verified, check open tab invalidation |
| 40 | Reconcile dashboard KPIs to report data. | Pass | workflow 237–240 | 24 hours, NPT and ROP match |
| 41 | Review drilling time-versus-depth charts. | Fail | workflow 242 | Time-depth returns 1.0 vs expected 54, chart pixels not tested |
| 42 | Review completion sequence charts. | Pass | completion.png | Two activity plan shows ordinal completion chart and ROP N/A |
| 43 | Review survey and well path calculations. | Pass | well_path minimum_curvature | Compare integrated station and last surveyed depth |
| 44 | Review dogleg calculations. | Pass | math and workflow 230 | Wrap azimuth, convert 1.60 to 1.575 |
| 45 | Review deleted-entry restoration. | Pass | workflow 288–300,489–491 | Restore deleted drafts |
| 46 | Review referenced document retention. | Pass | workflow 492–499 | Referenced permanent deletion refused and bytes restored |
| 47 | Review programme deletion restrictions. | Pass | codes plan_permanent_delete | Only eligible discarded drafts |
| 48 | Review simultaneous ordinary draft edits. | Partial | probe.py first test | Stale second writer 409, parallel PostgreSQL commits not executed |
| 49 | Review unsaved-change warnings. | Pass | dirty.png | Change Starting MD, navigate to Analytics, continue retains value, discard and reload removes edit |
| 50 | Review large programme and report datasets. | Partial | scale.py and probe.py | 1000 headers, 4000 blocks and separate 200-row plan. Repeat on populated grids |
| 51 | Review empty workspace behaviour. | Pass | browser.csv | Empty directories, inspect filter message |
| 52 | Review retired Master Data values. | Partial | probe.py overrun | Retired Activity preserves submitted classification, new selection not tested |
| 53 | Review export consistency. | Fail | sequence_codes 660 | 6 h row passes but arithmetic note mismatch |
| 54 | Review dark and light theme behaviour. | Pass | browser.csv | Compare data-theme light and dark, visual contrasts not certified |
| 55 | Review UI behaviour at smaller screen sizes. | Pass | browser.csv | Check document width at 390 and 768 |
| 56 | Review historical programme and report consistency. | Partial | enhancements 46,199 | Compare issued PDF after reopening linked timeline |
| 57 | Verify Operations and Costing remain appropriately separate. | Pass | workflow 334 | Foreign-key separation check, not full integration isolation |
| 58 | Review API response consistency. | Partial | dashboard and workflow | Compare block lists, versioned paths and status envelopes |
| 59 | Repeat representative Keploy recordings and replays. | Partial | health.yaml | Replay repeated, recording not executed. Repeat approved synthetic business capture |
| 60 | Compare application behaviour before and after tool installation. | Partial | baseline vs results | Same 12 Operations failures. Full behavioral equivalence not established |

## Post-remediation verification (`arena/999319d7-wellsenseiq`, 2026-12-16)
* **Standing constraint:** `pytest` and `gh` were **not** invoked during remediation per explicit user instruction. Backend runtime verification ran via stdlib `unittest` (`PYTHONPATH=backend .venv/bin/python -m unittest discover -s backend/checks -p "*unittest.py" -v`) against isolated temporary SQLite databases migrated through Alembic head `f3a9c1e24b78`.
* **Backend `unittest` suite (20/20 pass):**
  * `backend/checks/slow_progress_unittest.py`: **4/4 pass** (`test_drafts_only_count_in_inclusive_view`, `test_legacy_sp_is_not_double_counted`, `test_partial_slow_progress_is_included_not_added`, `test_reopen_overrides_auto_close`).
  * `backend/checks/operations_accounting_unittest.py`: **9/9** `DomainAccountingTests` pass (Alembic round-trip `upgrade head / downgrade -1 / upgrade head` & `max_daily_hours` clamp, `API_VERSION == REQUIRED_API_VERSION == "0.42.0"`, `docs/SECURITY_ROUTE_INVENTORY.json` `violations == []` with `GET /api/v1/operations/reports/{report_id}/revisions`, zero JSON columns on revision tables, dual-axis & legacy SP folding, Hamilton tie-break, OpenWells boundary clock, pairing rules, milestone-first schedule origin, SP label-only in sequence/milestone, cross-boundary interval split) and **7/7** `ApiWorkflowTests` pass (settings 24 h cap, pairing blocked on save + SP whole minutes & clear + 23:59 close, submit concurrency 409 + reopen immutable revisions + `closed_by_report_id` `system-overrun` reversal, cross-boundary split & quarantine onto submitted/deleted/overlapping targets, `include_drafts=false` default + rejected exclusion + `scope_sections`, bulk-assign full-report metric recompute + SP 422 + stale 409, and remaining acceptance cases + `reject_report` overrun reversal + DMR measurement-only + 1441-min cap + 1-min overlap 409 + bulk-assign cause-on-Planned skip + `/guide` + `/sequence-export` notes).
* **Legacy `pytest` suite files updated (not executed via `pytest`):** All 6 files from the baseline 12 failures were aligned to the approved contracts and verified with `python -m py_compile` (plus `schedule.elapsed_from` verified directly): `test_operations_codes.py` (`WO-TEST-01`), `test_operations_schedule.py` (`WO-CALC-02`), `test_operations_sequence_codes.py` (`WO-TEST-02`), `test_operations_studies.py` (`WO-TEST-02`), `test_operations_timeline_hours.py` (`WO-WF-01`), and `test_operations_workflow.py` (`WO-CALC-02`). Running `pytest` on `tests/test_operations*.py` (and disposable PostgreSQL concurrency/benchmarking and live-browser dual-theme checks) remains pending outside the sandbox constraint.
* **Frontend & UI checks (all pass, Node `v22.22.3` with `npm_config_engine_strict=false`):** `tsc -b --noEmit`, `vite build` (34.78 s; pre-existing `node:fs/promises` warning in `matrixWorkbook.ts`), `npm run test:security`, `.agent/tools/operations-codes-check.jsx`, and `.agent/tools/operations-overview-check.jsx`. `node .agent/tools/design-lint.mjs` reported 0 new violations (only the pre-existing `frontend/src/components/advisory/AdvisoryPanel.tsx:137`).
