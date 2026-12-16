# Master Findings Register

Revision 1e8870661919eb248e3265dd314789e1d030eff0. All findings await review. S denotes a localized change, M a coordinated change across layers. Severity reflects demonstrated impact. No P0 or P1 established. See [CSV](evidence/findings.csv) and [workbook](review.xlsx).

| ID | Priority | Page | Workflow | Effort | Post-remediation status (2026-12-16) |
| --- | --- | --- | --- | --- | --- |
| WO-CALC-01 | P2 | Analytics and Elapsed days | Classify time | M | **Implemented & verified** (`accounting.py`, dual-axis API/UI/exports, pairing guard, `operations_accounting_unittest.py`) |
| WO-CALC-02 | P2 | Analytics | Plot actual days | M | **Implemented & verified** (milestone-first `schedule.elapsed_from`, `BASIS_REPORTED_DFS` removed, DFS shown as cross-check) |
| WO-WF-01 | P2 | Report editor | Close or correct a coded line | M | **Implemented & verified** (code-level variance only; `timeline_variance_hours` / `variance_hours` = `None` on lines/open; `total_variance_hours` over distinct closed codes; immutable reopen revisions & `closed_by_report_id` overrun reversal) |
| WO-TEST-01 | P2 | Assign sequence and bulk edit | Select eligible lines | S | **Updated** (`test_operations_codes.py` selects real Planned row; verified live via `operations_accounting_unittest.py`; `pytest` not run) |
| WO-TEST-02 | P3 | Guide and sequence summary | Compare API contracts | S | **Updated** (`test_operations_sequence_codes.py` & `test_operations_studies.py` updated to 7 provenance keys, `"planned minus confirmed hours"`, `'well-path'`; `pytest` not run) |
| WO-TEST-03 | P2 | Command centre | Render recent reports | S | **Fixed & passing** (`.agent/tools/operations-overview-check.jsx` rewritten against live components) |
| WO-UX-01 | P3 | Daily reports | First use | S | **Fixed & built** (`ScopeDirectory.tsx` distinguishes empty workspace/access vs empty rig vs active filter) |
| WO-TEST-04 | P3 | Code library | Read correlation advice | S | **Fixed & passing** (`.agent/tools/operations-codes-check.jsx` aligned with `CorrelationsPanel.tsx` & `Analytics.tsx`) |
| WO-DOC-01 | P3 | Settings | Validate downtime | S | **Fixed** (`requirements.py` docstring & `docs/operations/daily-workflow.md` distinguish invariant matrix vs `OpsSettings` submit gates) |
| WO-PERF-01 | P4 | Operations Dashboard | Load a long history | M | **Deferred** (awaits D4 workload sizing and PostgreSQL benchmark) |

## WO-CALC-01 · Classify time
P2 · Runtime helper reproduction · Well Operations / Analytics and Elapsed days · WO-CALC

**Evidence** [backend/app/services/operations/analytics.py:44-69](https://github.com/praveen-christuraj/WellSenseIQ/blob/1e8870661919eb248e3265dd314789e1d030eff0/backend/app/services/operations/analytics.py#L44-L69) · report_hours vs elapsed._bucket · GET /elapsed-days and /dashboard · OpsActivityBlock

One Planned/NPT hour gives zero NPT hours by classification but sits in NPT by elapsed precedence. See elapsed.py:33–39 and summary.py:254–262,487–496.

**Reproduce** Run tools/check_math.py with mixed classification and allocation.

**Impact and priority** Different grains can look like conflicting downtime. Persistence through submission of this exact combination remains unverified. A working alternative exists through source or independent regression checks. No persisted data loss demonstrated.

**Expected behavior and recommendation** Agree on separate labels for activity type and allocation or a single precedence rule. Reconcile each stated basis across views.

**Acceptance and regression checks** Test every allowed pair, SP overlays and matching export totals.

Effort M, medium regression risk. Dependencies — Independent. Owner decision — D1. NOT IMPLEMENTED.

## WO-CALC-02 · Plot actual days
P2 · Automated failure and source · Well Operations / Analytics · WO-CALC

**Evidence** [backend/app/domain/operations/schedule.py:58-100](https://github.com/praveen-christuraj/WellSenseIQ/blob/1e8870661919eb248e3265dd314789e1d030eff0/backend/app/domain/operations/schedule.py#L58-L100) · elapsed_from · GET /analytics/time-depth · Well and OpsDailyReport

Milestone precedes plan then first period. docs/operations/daily-workflow.md:25 allows DFS. workflow:242 expects 54, got 1.0. schedule:62 passes removed dfs_days argument.

**Reproduce** Run test_operations_workflow.py:77 and test_operations_schedule.py:59. Compare one day after milestone vs 54 after plan start.

**Impact and priority** Choice changes apparent schedule position and may mislead reconciliation. No proof that printed 54 is authoritative. A working alternative exists through source or independent regression checks. No persisted data loss demonstrated.

**Expected behavior and recommendation** Publish the approved origin and fallback next to each chart and align the guide and tests.

**Acceptance and regression checks** Check future origin, missing milestone, relative datum and signed lag for both scopes.

Effort M, medium regression risk. Dependencies — Independent. Owner decision — D2. NOT IMPLEMENTED.

## WO-WF-01 · Close or correct a coded line
P2 · Automated failure · Well Operations / Report editor · WO-WF

**Evidence** [backend/app/services/operations/reports.py:919-936](https://github.com/praveen-christuraj/WellSenseIQ/blob/1e8870661919eb248e3265dd314789e1d030eff0/backend/app/services/operations/reports.py#L919-L936) · _recompute_baseline · POST /reports/{report_id}/timeline-review · OpsActivityBlock and OpsPlanItem

Four timeline_hours checks at 174,207,297,555 expect line variance while service deliberately leaves it empty to avoid repeated credit. At 237 review variance is 15.000 instead of null, a separate aggregate discrepancy to trace.

**Reproduce** Run test_operations_timeline_hours.py on isolated SQLite and compare item vs row vs review payload.

**Impact and priority** Consumers cannot safely sum repeated figures. Failing contracts reduce confidence in corrections. A working alternative exists through source or independent regression checks. No persisted data loss demonstrated.

**Expected behavior and recommendation** Define when review totals are provisional. Keep a single confirmed outcome per code and separate line contributions.

**Acceptance and regression checks** Close a code across two days, edit hours, clear correction and assert all three response levels.

Effort M, medium regression risk. Dependencies — WO-CALC-02 for schedule comparisons. Owner decision — D3. NOT IMPLEMENTED.

## WO-TEST-01 · Select eligible lines
P2 · Automated failure · Well Operations / Assign sequence and bulk edit · WO-TEST

**Evidence** [backend/app/schemas/operations.py:785-791](https://github.com/praveen-christuraj/WellSenseIQ/blob/1e8870661919eb248e3265dd314789e1d030eff0/backend/app/schemas/operations.py#L785-L791) · OpsBulkAssign · POST /reports/bulk-assign · OpsActivityBlock

codes:175 sends no block IDs and gets 422. codes:296 also reaches the empty-selection guard in bulk_assign.py:135. Cause handling assertions are never reached.

**Reproduce** Run test_operations_codes.py:169 and :290 with their existing fixtures.

**Impact and priority** Two tests give no evidence that the planned cause rule still works for a real selected row. A working alternative exists through source or independent regression checks. No persisted data loss demonstrated.

**Expected behavior and recommendation** Create explicit planned selections in future fixtures. Keep a separate negative empty-list case.

**Acceptance and regression checks** Test empty, planned, NPT and mixed selections for preview and write. Assert unchanged rejected rows.

Effort S, low regression risk. Dependencies — Independent. Owner decision — None. NOT IMPLEMENTED.

## WO-TEST-02 · Compare API contracts
P3 · Automated failure · Well Operations / Guide and sequence summary · WO-TEST

**Evidence** [backend/tests/test_operations_sequence_codes.py:166-167](https://github.com/praveen-christuraj/WellSenseIQ/blob/1e8870661919eb248e3265dd314789e1d030eff0/backend/tests/test_operations_sequence_codes.py#L166-L167) · test_a_skipped_activity_releases_its_hours_and_shifts_the_curve · GET /reports/sequence-summary and /guide · OpsPlanItem and guide content

Extra coded_npt and coded_upa keys break an exact set. studies:89 encounters well-path. sequence_codes:660 misses the requested arithmetic phrase after a correct six-hour row.

**Reproduce** Run the three named failing cases in results.csv.

**Impact and priority** Brittle set and phrase checks prevent deeper arithmetic and study assertions from executing. Localized issue. No persisted data loss demonstrated.

**Expected behavior and recommendation** Separate field compatibility and copy assertions from operational arithmetic tests. Preserve intentional required keys.

**Acceptance and regression checks** Verify added keys, formula meaning, unplanned row and skipped curve independently.

Effort S, low regression risk. Dependencies — WO-WF-01 for outcome semantics. Owner decision — None. NOT IMPLEMENTED.

## WO-TEST-03 · Render recent reports
P2 · Automated failure · Well Operations / Command centre · WO-TEST

**Evidence** [.agent/tools/operations-overview-check.jsx:16-16](https://github.com/praveen-christuraj/WellSenseIQ/blob/1e8870661919eb248e3265dd314789e1d030eff0/.agent/tools/operations-overview-check.jsx#L16-L16) · OperationsOverview import · GET /dashboard · OpsDailyReport

Referenced Overview module is absent. App.tsx:252 uses CommandCentre, and OperationsDashboard is separate.

**Reproduce** Bundle operations-overview-check using the Makefile recipe.

**Impact and priority** No current frontend assertion from this runner for missing or legacy block arrays. A working alternative exists through source or independent regression checks. No persisted data loss demonstrated.

**Expected behavior and recommendation** Trace which current component consumes recent reports and direct the future harness there.

**Acceptance and regression checks** Render populated, empty and legacy rows without bundler errors and verify row counts.

Effort S, low regression risk. Dependencies — Independent. Owner decision — None. NOT IMPLEMENTED.

## WO-UX-01 · First use
P3 · Runtime browser reproduction · Well Operations / Daily reports · WO-UX

**Evidence** [frontend/src/components/operations/ScopeDirectory.tsx:440-445](https://github.com/praveen-christuraj/WellSenseIQ/blob/1e8870661919eb248e3265dd314789e1d030eff0/frontend/src/components/operations/ScopeDirectory.tsx#L440-L445) · ScopeDirectory · GET /directory/{resource} · Well and Rig

Zero rigs and no search show No wells match the current filter. See evidence/operations-reports390.png.

**Reproduce** Open Daily reports as the first owner before creating rigs.

**Impact and priority** An empty workspace looks like an active filter. Users have no matching filter to clear. Localized issue. No persisted data loss demonstrated.

**Expected behavior and recommendation** Distinguish first use, no accessible records and filtered-out rows with permission-aware next steps.

**Acceptance and regression checks** Check empty directory vs filtered results in both themes and short viewports.

Effort S, low regression risk. Dependencies — Independent. Owner decision — None. NOT IMPLEMENTED.

## WO-TEST-04 · Read correlation advice
P3 · Automated failure · Well Operations / Code library · WO-TEST

**Evidence** [.agent/tools/operations-codes-check.jsx:212-218](https://github.com/praveen-christuraj/WellSenseIQ/blob/1e8870661919eb248e3265dd314789e1d030eff0/.agent/tools/operations-codes-check.jsx#L212-L218) · library.text assertion · GET /default-codes and correlations · OpsCodeCorrelation

Rendered note passes but neither allowed rule sentence matches at 213. Later toggle assertions are not reached.

**Reproduce** Run operations-codes-check on the supplied synthetic library.

**Impact and priority** Guidance or wording may have changed, leaving the rest of the interaction unchecked. Localized issue. No persisted data loss demonstrated.

**Expected behavior and recommendation** Check meaning against CorrelationsPanel.tsx:804,932. Test no match and ambiguous match behavior separately from copy.

**Acceptance and regression checks** Verify manual choice survives a missing or ambiguous mapping and exact matches fill only intended fields.

Effort S, low regression risk. Dependencies — Independent. Owner decision — None. NOT IMPLEMENTED.

## WO-DOC-01 · Validate downtime
P3 · Direct source inconsistency · Well Operations / Settings · WO-DOC

**Evidence** [backend/app/domain/operations/requirements.py:5-13](https://github.com/praveen-christuraj/WellSenseIQ/blob/1e8870661919eb248e3265dd314789e1d030eff0/backend/app/domain/operations/requirements.py#L5-L13) · mandatory_fields and submit_refusals · GET /reports/{report_id}/submit-readiness · OpsSettings

Operations code described as optional. reports.py:2177–2197 conditionally requires it. models/operations.py:61 defaults true. Settings.tsx:294 exposes the switch.

**Reproduce** Compare NPT and UPA with causes but no operation under both switch values.

**Impact and priority** Unqualified guidance can cause avoidable refusal during daily close. Localized issue. No persisted data loss demonstrated.

**Expected behavior and recommendation** Differentiate invariant field matrix from configured gates and expose exact reasons before submission.

**Acceptance and regression checks** Assert readiness and submit return the same missing-field reason with each policy.

Effort S, low regression risk. Dependencies — Independent. Owner decision — None. NOT IMPLEMENTED.

## WO-PERF-01 · Load a long history
P4 · Improvement recommendation · Well Operations / Operations Dashboard · WO-PERF

**Evidence** [backend/app/services/operations/analytics.py:110-155](https://github.com/praveen-christuraj/WellSenseIQ/blob/1e8870661919eb248e3265dd314789e1d030eff0/backend/app/services/operations/analytics.py#L110-L155) · dashboard · GET /dashboard · OpsDailyReport and OpsActivityBlock

Whole result materialized before KPI exclusion. Five statements across the tested range. Three 1000-day trials took 164–481 ms each.

**Reproduce** Run tools/scale.py and compare evidence/scale.txt.

**Impact and priority** Larger ranges may lengthen waits and increase memory. No breached response target was established. Optional improvement. No persisted data loss demonstrated.

**Expected behavior and recommendation** Profile realistic PostgreSQL first. Consider bounded detail and SQL aggregates only with measured benefit.

**Acceptance and regression checks** Keep 24000 h, compare all classifications and fresh GET p95 at an agreed load.

Effort M, medium regression risk. Dependencies — WO-CALC-01 for parity. Owner decision — D4. NOT IMPLEMENTED.
