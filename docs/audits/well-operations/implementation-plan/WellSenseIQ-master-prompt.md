# WellSenseIQ | Well Operations remediation

**Single implementation prompt and execution plan • PR #228 follow-up**

Implement the bounded changes below in praveen-christuraj/WellSenseIQ as one coordinated delivery. Work through the phases in order without pausing for routine approvals. This prompt authorizes implementation in the development checkout when given to the coding agent. It does not authorize remote publication, production changes, or unrelated repairs. Keep the changes reviewable by workstream and deliver one integrated result. Finish with the evidence and release recommendation in section 9.

## 1. Start from the correct code

- Review baseline is main at d1aae9a2c2be108903e7bdf2beb14f00e565ebaf, API 0.42.0, Alembic f3a9c1e24b78. The older audit commit 3180a96 lacks the PR #228 implementation. Verify git status, branch, HEAD, remote main and ancestry before editing. Fetch main. If the supplied local branch is clean and strictly behind, fast-forward only when safe. Preserve user changes and never reset, clean, overwrite unrelated files or force push. If main advanced, inspect intervening changes and retain fixes already present. Do not revert to the review revision.
- Read AGENTS.md, nested instructions, README.md, .agent/README.md, .agent/memory/project.md, the design system and UI skill, docs/operations/daily-workflow.md, docs/audits/well-operations/implementation-plan/plan.md, and reports 12–17 under docs/audits/well-operations/1e88706. Treat old status labels as historical. Verify behavior directly. Preserve the existing hours-based accounting, milestone-first policy, closed-code variance, revision snapshots and automatic overrun reversal.
- Use the existing isolated checkout, pinned runtimes and lockfiles. Use disposable, synthetic databases and local services only. Confirm test targets before any command that creates, drops or migrates tables. Never point test fixtures at development data that must be retained. Never use production credentials, real notifications or business transactions.
- Record the pre-change checks and exact failing test IDs. The reviewed SQLite run had 69 passes and 6 failures in 75 Operations pytest cases. Separately, 20 standalone checks, the frontend build, three focused UI checks and the SQLite upgrade passed. Design lint failed at AdvisoryPanel.tsx:137. The older repository-wide 107 failures belong to a different commit. Measure a fresh baseline for comparison.
- Before editing code, write a short task checklist with affected paths, current behavior, failing reproduction, intended result and validation per issue. Proceed directly to fixes. Reproduce defects in tests before correcting them where feasible.

## 2. Hard boundaries

**Allowed changes** are the minimum code, tests, CI steps, user guidance and regression evidence required by sections 3–9. Inspect dependencies freely. Every modified file must map to a requirement ID in the final manifest.

- Backend scope is backend/app/domain/operations/, backend/app/services/operations/, and Operations API, schemas and models. Prioritize accounting.py, durations.py, reports.py, extraction.py, bulk_assign.py, analytics.py, elapsed.py, summary.py, schedule.py and seq_codes.py. Touch Operations AI summary formatting only if needed for completion ROP or report population parity.
- Frontend scope is Operations pages, OperationsDashboard.tsx, Operations components, Operations API types, calculations and report export helpers. Preserve the existing design, theme tokens, navigation, keyboard behavior, responsive layouts, permissions and unsaved-change guard. The sole unrelated UI exception is the single lint correction in section 7.
- Tests and delivery scope includes backend/tests/test_operations*.py, backend/checks/, relevant .agent/tools/ Operations checks, focused Makefile or existing CI steps, Operations documentation and repository-required agent memory or import graph updates. Keep historical audit snapshots and old workbooks unchanged. Add new results separately.
- Preserve public endpoints and existing field meanings, units, precision and enum values. Prefer additive compatible fields. Do not silently change draft inclusion, approval rules, user roles, tenant isolation, authentication, retention, source evidence or audit semantics. Do not alter currency, cost calculations, AFE, invoices, master data ownership, Rig & Well lifecycle, shared login, unrelated dashboards or AI providers. No new dashboard, framework, dependency upgrade, broad refactor or visual redesign.
- Prefer existing timestamps, split lineage, revision and audit fields. If correctness demonstrably requires a schema change, limit it to an additive, reversible Operations-only Alembic revision following the actual current head. Document why existing fields are insufficient. Preserve normalized columns, avoid JSON storage and keep a single head. Exercise upgrade and downgrade on a disposable copy. Never edit a published migration, rewrite issued reports or automatically backfill business values.
- No live deployment, production migration, commit, push, pull request or changes to cloud privileges. If a required fix conflicts with these limits, isolate that item, explain the exact decision needed and finish independent work. Do not expand scope to make unrelated checks green.

## 3. Accounting rules that all changes must preserve

**R1 — One physical minute receives one base classification.** Keep user-entered hours and existing integer-minute storage. Derive exact totals from validated intervals. Sum category minutes before converting to hours by dividing by 60 and to days by dividing by 1,440. Never assign a whole day to each activity present, allocate evenly by category count, normalize partial days to 100%, or derive elapsed time from row counts. Never silently clip, redistribute or discard excess time.

**R2 — Different measures answer different questions.** Keep reviewed activity types Planned, UPA and NPT distinct from PT, UPA and NPT allocations. Preserve existing pairing restrictions and historical labels. Slow progress is an included subset of eligible productive time, never an additional base duration or a second variance deduction. Preserve legacy full-line SP handling without double counting. Enforce parent eligibility, whole-minute precision, valid sequence association and the limit of its own eligible duration. Do not infer PT from Planned or overwrite a reviewed classification from allocation.

**R3 — One well/date ceiling.** Under the configured operating-day boundary, the sum of credited Planned, UPA and NPT minutes on a reconciled well/date must be at most 1,440. A shorter period has its own lower cap. Tolerance may allow documented shortfalls only. Do not use it to accept overtime. Preserve missing time, the measurement-only DMR exception and the exact existing printed 23:59 close rule. Record invalid inputs as actionable errors. Do not fabricate blocks.

**R4 — Precision.** Use the shared accounting implementation for exact half-up conversion and deterministic largest-remainder display reconciliation. Use raw minutes for all aggregation, filters, grouping and exports. Display days to three decimals and percentages to two where these conventions apply. For 600/600/240 minutes the activity display is 0.417/0.417/0.166 days and 41.67/41.67/16.66 percent of a full day. The one-thousandth adjustment is presentation only. Distinguish percent of logged time from percent of 24 hours.

**R5 — Population.** Official metrics use current, nondeleted submitted or approved revisions. Keep draft inclusion explicitly opt-in and visibly labeled. Exclude rejected and superseded contributions. Preserve independent register counts. A supplemental source or repeated extraction does not create another credited interval. The same filters and as-of point must give matching totals on all reporting surfaces.

## 4. Phase A — Fix the release blockers first

### A1. Bind the header and all intervals to the operating date

Reproduce the same drilling well accepting two full-day reports dated March 2 and March 3, both covering March 2 midnight to March 3 midnight in Africa/Lagos. The second report currently succeeds when its custom period repeats the earlier instants. This is a same-scope defect, independent of combined scope reporting.

1. Inspect reports.create_report, save_report, _validate_blocks, submit_refusals and submit_report. At the reviewed revision, focus on reports.py lines 1236–1265, 1675–1774 and 2572–2603. Trace manual entry, header-only edits, imports, extraction, supplemental sources, bulk changes, restore, reopen and resubmission.
2. Derive the permitted window from workspace timezone, configured boundary and report date. Compare actual UTC instants using half-open intervals [start, end). Reject a custom header outside its operating day, a zero or reversed window, contradictory duration, or a window exceeding the daily cap. Preserve legitimate shorter periods. Revalidate existing blocks even when an edit changes only header fields.
3. Check same-well, same-scope active intervals across reports using actual instants, including neighboring dates and legacy mismatches. Exclude the edited record itself and inactive revisions. Adjacent intervals are legal. Distinguish a copied date from a real forward spill. Never repurpose a mismatched header as a valid spill.
4. Enforce the same rules on the server at persistence and under lock at final submission. Share the rules with readiness. Preserve established 422 validation and 409 conflict conventions. Give the date, specific rows, conflict range, minutes affected and a clear correction. Do not expose inaccessible records.
5. Test midnight and 06:00 boundaries, exact endpoint contact, zero duration, one-minute excess, copied header, prior-day overlap, header-only change, restore conflict and settings changes. If non-24-hour local calendar days are supported, preserve exact instants and flag incompatible periods for review. Never silently lose or invent minutes.

**Acceptance** — A March 3 report cannot claim the March 2 interval. Valid partial reports remain possible. All tested write paths preserve the same date rule.

### A2. Preserve cross-boundary time under concurrent edits

Reproduce with two editors. Open an empty March 10 draft and retain its update stamp. Save March 9, 20:00 to March 10, 02:00 WAT. The March 10 draft gains two hours. Save the old March 10 view with only 04:00–05:00 and its old stamp. At the reviewed revision this succeeds and removes the two transferred hours.

1. Inspect reports.py around 1587, 1688 and 2060–2254, extraction.py around 562–640, and every operation that changes a report indirectly. Share the transfer logic where practical. Use one transaction and consistent lock order across affected reports. Re-read status, version, overlap, baseline compatibility and period under lock. Handle simultaneous creation of a missing target using existing uniqueness constraints and safe conflict handling.
2. On every actual change, advance the version or updated_at of every affected report, including a previously empty destination. Record the authorized actor and source/target linkage, update derived totals and invalidate stale readiness and client caches. Ensure a timestamp cannot stay equal after a write. Keep existing optimistic-concurrency behavior on manual, extraction, bulk and submit paths. Supply the loaded stamp from each relevant editor. Do not allow an unstamped replacement to erase newer transferred entries. Preserve compatibility for safe legacy requests and flag any unavoidable breaking contract for review.
3. A stale writer must receive 409 with a reload/reconcile action. Retain unsaved local work for comparison. Never replace the newer draft silently or retry an obsolete full payload automatically. A failed save must leave both logs, metrics and audit state consistent.
4. Split only at genuine workspace day boundaries. Conserve duration across parts, retain original timestamps, source identity and split lineage, and avoid duplicate depth, footage, rotating hours, slow progress or sequence credit. When attribution is ambiguous or exceeds the receiving segment, require review. Do not copy the entire measurement onto incompatible segments.
5. Repeated save, retry, extraction and supplemental upload must be idempotent. A source edit that shortens, moves or removes a split must reconcile its linked parts without deleting unrelated or independently edited rows. Never mutate locked, submitted, approved, deleted or incompatible target reports silently. Preserve unresolved spill details durably with a visible recovery path or reject atomically. A warning that disappears on reload is insufficient. Block submission if an unresolved conflict would lose or double-credit time.
6. Test the stale-writer sequence above, pre-existing destination content, overlapping target, short period, split disabled, midnight retry, two simultaneous transfers, concurrent submission, and rollback after a forced failure. PostgreSQL tests must use independent sessions and real interleaving.

**Acceptance** — The original six-hour interval credits four hours and two hours. The stale write fails. After reload a deliberate valid merge retains both transferred hours plus the new one. Repeating the transfer creates no extras.

## 5. Phase B — Reconcile reporting and exports

### B1. Distinguish effort from unique elapsed well time

Use one reviewed set of intervals for each workspace, well and operating date. Preserve both scope sections. The proposed default for simultaneous crews is to retain each crew's effort and count the union of their actual time intervals once for unique well time. Keep a separate overlap measure. Never use min(sum, 24) as a substitute for interval union.

- Reproduce March 2 with drilling and completion each covering the entire same day. Existing totals of 48 well-scope-hours and 2 well-scope-days are valid effort. Add a distinct unique well-time result of 24 h, 1 day and an overlap of 24 h. Clearly identify concurrency. Preserve the separate drilling and completion views.
- With drilling 00:00–10:00 and completion 06:00–14:00, show 18 effort hours, 14 unique hours, 4 overlap hours and 10 unlogged hours against a full-day window. Adjacent 12-hour scopes yield 24 unique hours and zero overlap. Two different wells each working 24 hours yield two well-days. Never deduplicate across wells.
- If overlapping scopes disagree on classification, show the overlap as unresolved for the combined categorical breakdown. Preserve both original classifications. Do not invent a category priority, award both, or silently distribute time. Show undisputed amounts and a clear reconciliation warning. Withhold a definitive combined activity split until supported by reviewed evidence. Unique elapsed time can still be shown. Do not introduce a new approval workflow or block otherwise valid individual scope reports merely because crews worked concurrently.
- Preserve existing API effort fields and add explicit unique-time, overlap, unit and conflict information as necessary. Keep the meaning consistent for a single scope, combined scopes, multiple dates, multiple wells, partial filters and empty populations. Do not count scopes represented only by excluded records as active contributors.
- Verify common logic in elapsed.py, summary.py and analytics.py. Inspect OperationsDashboard.tsx:241–245, CommandCentre.tsx, ElapsedDays.tsx, Summary.tsx, Analytics.tsx, ReportDetail.tsx, report registers, KPI cards, chart labels and Operations exports. Replace ambiguous hardcoded units where required. Distinguish dates with logs, activity-equivalent days, scope effort, time since milestone and schedule variance. Show the basis of any percentages.

### B2. Reconcile the complete user workflow

- For the same well, scope, status, date range and revision, compare the saved source blocks, readiness response, API totals, editor, register, dashboard, elapsed page, operation summary, charts, existing PDF, CSV and XLSX outputs. Verify actual file contents, numerical cells, dates, filters, underlying precision, displayed rounding and units. An export audit event alone does not verify the exported values. Preserve existing selection and filtered-list behavior.
- Refresh all affected views after saving a spill, submission, approval, rejection, reopening, restoration and resubmission. Confirm the original submitted revision remains available and only the current eligible revision votes. Never retrospectively change an issued document.
- Preserve accurate ROP for drilling using matched measured footage and rotating time, with missing or zero denominator handled as unknown. Completion ROP remains N/A in the API presentation, UI, export and existing assistant summary. Preserve chart units, signed schedule lead/lag and completion activity ordinals.
- Keep the existing report editor and design. Add only necessary status labels, conflict messages and linked-row guidance. Confirm keyboard navigation, existing Save/Discard/Continue behavior, scope context, both themes and representative 1366×768 and 390×844 layouts. Verify a populated report and an empty workspace.

## 6. Phase C — Resolve every outstanding pytest failure

Run each case alone and again with the full suite. For each, record the first failing assertion, business rule, root cause, changed behavior or fixture and evidence. Distinguish a test relying on obsolete behavior from a product defect. Preserve or strengthen business assertions. Never skip, mark expected failure, loosen numeric tolerances, delete meaningful checks, silently replace missing data with zero, or update snapshots simply to make the build pass. Continue past the original failure to verify later assertions.

All paths below are relative to backend/tests/. Line numbers are for d1aae9a.

### C1. Completion summary and ROP

**test_operations_codes.py:1131** — `test_completion_scope_is_recognised_from_the_summary_and_never_carries_a_rate`

The case creates a draft but requests a confirmed-only summary. Verify the default excludes draft measurements. Separately request include_drafts=true for draft preview, then produce a valid submitted completion report and verify the default view. Test explicit completion scope, inferred completion-only summary, mixed scopes and no data. Keep the assistant context assertions. Do not convert blank or unknown input into a fabricated drilling rate or change official defaults to accommodate the fixture.

### C2. Unplanned hours and realized lead

**test_operations_sequence_codes.py:372** — `test_unplanned_hours_are_a_bucket_and_reduce_a_realised_lead`

Submission currently stops with 422 asking for the Operations code. Inspect the selected activity, allocation, cause and settings. Supply a valid workspace Operations code when required. Preserve a genuinely uncoded programme sequence. An Operations code and a programme sequence code serve different purposes. Keep the 20 h unplanned bucket, −20 h effect, a separate +4 h closed-code lead and the expected −16 h net result when applicable. Test the configured rule both enabled and disabled, including a negative missing-code case.

### C3. Export arithmetic and wording

**test_operations_sequence_codes.py:652** — `test_the_export_carries_the_buckets_and_the_arithmetic_note`

Repair the same submission prerequisite using shared fixture setup. Verify that export execution is reached, the six-hour unplanned row survives, the planned and actual figures reconcile, the arithmetic explanation reflects confirmed hours and the skip policy is correct. Separate required formula semantics from incidental punctuation. Do not remove the explanatory-note check.

### C4. Closed-code outcome versus individual lines

**test_operations_timeline_hours.py:211** — `test_the_system_compares_the_matched_activity_in_hours_not_calendar_days`

The API currently returns on for a line where the test expects behind. The approved rule is that a closed sequence owns the numeric variance. Confirm 3 hours behind and 2 hours ahead on the correct closed codes. Keep line variance fields empty for coded lines. Show code state in context without counting it twice. If a legacy neutral enum must remain for compatibility, do not render it as evidence that the code finished on time. Preserve a genuine engineer-entered comparison and its reason. Test a multi-line and multi-day code.

### C5. Corrected hours and repeat suggestions

**test_operations_timeline_hours.py:251** — `test_an_engineer_correction_recomputes_the_variance_and_survives_a_resuggest`

Apply the same comparison contract as C4. A 12-hour planned task corrected to 13 hours must show a one-hour lag once at closed-code level. Confirm correction, author, notes and review state survive suggestion refresh. Verify clearing the correction restores measured time, and reopening or rejecting reverses only the applicable automatic result. Do not overwrite a manual closure or reuse a stale cached total.

### C6. Time-depth position and missing anchors

**test_operations_workflow.py:245** — `test_real_programme_to_reviewed_daily_kpis`

The 1.0-day and 4,127 m assertion now passes. The following access to lag_series[0] fails on an empty series. Inspect schedule.elapsed_from, schedule.position and analytics.time_depth. Keep separate tests for an anchored baseline with an actual milestone or valid planned start and for a relative-only first reported period. The anchored case must assert a known, correctly signed checkpoint position. The relative case must assert the correct basis, an intentional absence of authoritative lag and a clear unavailable state. Verify a future origin does not create a false zero. Printed DFS of 54 is reference evidence only. Continue through programme replacement, historical baseline, submission, approval and retention assertions.

**Exit gate** — All six named cases must pass for reasons supported by the approved contracts. Keep all other original tests and all standalone checks passing. Report any remaining failure individually instead of declaring the work complete.

## 7. Phase D — Remaining engineering and verification work

### D1. Regression automation and design lint

- Add a normal CI step for the separate unittest discovery command in section 8. Inspect .github/workflows/security.yml and Makefile. Preserve all current jobs, checks and triggers. Ensure both test families execute even if a preceding test family fails, and both propagate failures. Never grant new permissions. Confirm the standalone and pytest suites use isolated databases, especially where CI defines TEST_DATABASE_URL. Confirm discovery counts against the baseline and new cases. Zero tests or silently omitted files are failures.
- Keep the Code Library, Overview/Command Centre and Well Visuals checks passing. Ensure changes to correlation advice, zero-rig messaging, deleted entries and dirty navigation do not regress prior fixes. Include the new critical cases in automated tests rather than relying on manual demonstration.
- Fix only the invalid 11.8 font size in frontend/src/components/advisory/AdvisoryPanel.tsx around line 137 using the nearest appropriate existing design-system token or approved scale step. No layout, color, wording or behavior change. Run make design-lint without modifying lint rules.
- Use the existing Graphify workflow for impact review if available. Update the repository import map only when required by structural changes. Keep generated external graph caches, raw logs, local databases, credentials and virtual environments out of Git.

### D2. PostgreSQL, performance and migration integrity

- Exercise the supported PostgreSQL 18.6 configuration in a dedicated disposable environment. Verify test setup does not fall back to SQLite. Use independent sessions for stale saves, simultaneous transfer into one draft, transfer versus submit, concurrent period edits, restoration and activation. Check that a rejected transaction leaves no partial source or target change and that retry does not duplicate credit.
- Exercise a fresh install and upgrade from f3a9c1e24b78 if a new migration is necessary. Check constraints, current revision counts, snapshot retention, source links, timestamps and existing records. No destructive alterations or automatic repair of historical discrepancies.
- Benchmark the same filtered and unfiltered dashboard requests before and after using 1,000 full-day reports and 4,000 six-hour blocks, plus mixed-scope fixtures. Expect 24,000 logged hours for the non-overlapping baseline. Record cold timing separately, at least 50 warm requests per scenario, p50, p95, query count, peak memory and returned totals. The suggested warm p95 under one second is a review target, not an approved SLA. Inspect query plans before proposing changes. Fix measured regressions only in the affected Operations paths. Defer broad optimizations and infrastructure changes.
- Produce a read-only discrepancy report on synthetic or explicitly authorized local copies for mismatched dates, overlaps, lost/duplicate spill lineage and unexplained KPI differences. Use anonymized counts and examples. Do not correct historical data automatically.

### D3. Keploy and limitations

Use the existing development-only Keploy 3.8.4+oss setup and the audited health fixture. Run repeatable local replay with a new disposable database and check fresh reports and nonzero case counts. If the pinned health response references 0.41.0, compare the current public response and update only the development fixture's expected version and genuinely changed stable metadata. Keep status and response assertions meaningful.

Native recording was unavailable on the review host. Where an already approved, compatible isolated runner is available, verify a synthetic public health recording and two replays. Do not capture authenticated sessions, live traffic, cookies, secrets or private documents. Do not request privileged containers or change host safeguards. Use the ordinary application regression suite for authenticated business flows. Distinguish a handwritten fixture from a native recording. If recording remains unavailable, report that limitation and finish the rest. Production installation of Keploy is excluded.

## 8. Mandatory acceptance matrix and execution

For each row retain the test identifier, input, expected and observed output, status and relevant changed files. Use exact minutes as the comparison source. Exercise at least the following cases in addition to C1–C6.

| ID | Scenario | Required result |
|---|---|---|
| T01 | 10 Planned, 10 UPA, 4 NPT | 1,440 minutes, 1.000 day, displayed parts sum correctly |
| T02 | 10 Planned, 11 UPA, 4 NPT claimed on one date | Reject the impossible same-day allocation. Show 60 minutes excess or identify the overlap. |
| T03 | The same 25 hours actually span midnight | 24 h on date one, 1 h on date two when authorized. No double count. |
| T04 | One 25-hour block or 24 h plus one minute on one date | Reject. No silent truncation, rounding or tolerance override. |
| T05 | 6 Planned, 3 UPA, 3 NPT | 0.500 day. Full-day log short by 720 min. Authorized 12-hour period can close. |
| T06 | One hour in each category, then eight each | 0.125 and 1.000 day respectively. Stable rounding and category order. |
| T07 | Ten eligible hours with two slow hours | 10 total, two disclosed separately. Reject excess SP and double-credit. |
| T08 | Midnight, 06:00 boundary, consecutive rows, overlap, genuine gap and printed 23:59 | Split only valid crossings, refuse overlap, preserve gaps, normalize only exact printed close. |
| T09 | Same well and physical interval under two report dates | Second inconsistent claim blocked, including header-only edit. |
| T10 | March 9–10 stale transfer sequence | Destination stamp advances. Stale save 409. Reload preserves two carried hours. |
| T11 | Retry, reimport, supplemental document, short or locked destination | No duplicate or orphan, no silent loss, actionable review state. |
| T12 | Concurrent and adjacent drilling/completion, then two wells | Report unique time, scope effort and overlaps as in B1. |
| T13 | Draft, reviewed, submitted, approved, rejected, deleted, restored, reopened and resubmitted | Official population and audit history correct after every transition. |
| T14 | Programme superseded, code split, skipped, unplanned or overrun | Preserve original baseline, no repeated credit, correct reversal, auto-close on and off. |
| T15 | Drilling matched ROP, zero rotation, missing MD, completion | Correct matched rate, no invented measurements, completion N/A. |
| T16 | Export a mixed day and multi-day filtered selection | Screen, API and actual downloadable files reconcile to exact minutes. |
| T17 | Measurement-only DMR, retired reference and restricted user | No fabricated hours or permission changes. Historical descriptions preserved. |
| T18 | Stale saves and simultaneous PostgreSQL writes | No lost update or partially committed spill. Repeat with concurrent target creation. |
| T19 | Dark/light, narrow desktop and mobile, unsaved navigation | Labels and errors readable. Continue retains edits, discard and save behave correctly. |
| T20 | Volume fixture and repeated public health replay | Timings and environment documented, totals unchanged, actual replay outcomes reported. |

Run the repository-supported equivalents of these commands, from the repository root unless shown. Use the pinned environment. Run test families separately so failures do not suppress subsequent evidence.

~~~sh
git status --short
git rev-parse HEAD
(cd backend && ../.venv/bin/alembic heads)
(cd backend && ../.venv/bin/python -m pytest -q tests/test_operations*.py --tb=short)
PYTHONPATH=backend .venv/bin/python -m unittest discover -s backend/checks -p '*unittest.py' -v
(cd backend && ../.venv/bin/python -m pytest -q)
(cd frontend && npm run build)
(cd frontend && npm run test:security)
make operations-codes-check
make operations-overview-check
make well-visuals-check
make design-lint
git diff --check
git status --short
~~~

Run required database setup and targeted browser checks separately. Use a distinct disposable database for each destructive test process. Check the actual test runner's exit code and verify fresh result timestamps. Do not run parallel test processes against one database. Identify any unrelated full-suite failures by comparing exact node IDs with the starting run. Report unrelated issues without changing those modules.

## 9. Final delivery and stop condition

Deliver a single integrated working-tree change set and one new review report under docs/audits/well-operations/ in a revision-specific directory. Include the following evidence.

1. Baseline and final revision, runtime versions, touched paths and workstream mapping. Explain any shared-file change.
2. Root cause, repair, regression case and measured result for A1, A2, B1, B2, C1–C6 and D1–D3. Include the T01–T20 matrix and mark each Passed, Failed, Partial, Blocked or Not run.
3. Before/after counts for original Operations cases, new cases, standalone checks, full backend, frontend, migration, CI, lint, PostgreSQL, browser, performance and Keploy. Distinguish a local CI-equivalent run from hosted CI.
4. An anonymized example tracing a corrected mixed day from source line through report, dashboard, summary and export. Show the cross-midnight and same-day combined-scope examples separately.
5. Known limitations, outstanding decisions, historical data exceptions and a rollback plan preserving all reports and revisions. Separate release blockers from optional tooling limitations. Never claim production readiness from SQLite alone.
6. Review the complete diff and untracked files against section 2. Confirm no unrelated product changes, no weakened tests, no accidental generated data and no production action. Preserve user changes.

**Stop after local implementation, validation and reporting.** Do not commit, push, open a pull request, deploy, migrate production, modify historic data or begin unrelated work. If an external environment prevents a check, report its exact impact and the minimum next step. Never mark blocked work as completed.
