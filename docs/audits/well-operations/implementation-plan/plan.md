# WellSenseIQ | Well Operations improvement plan

**Implemented on `arena/999319d7-wellsenseiq` • 2026-12-16 • API `0.42.0` · Alembic `f3a9c1e24b78`**

> *Companion artifacts:* `allocation.html` and `Daily-allocation.xlsx` were updated on 2026-12-16 to enforce slow progress `<= Planned / PT` (not total logged hours) and exact integer half-up Hamilton reconciliation across both days (3 dp) and `% of 24 h` (2 dp). Note: `WellSenseIQ-Operations-Plan.docx` is the pre-implementation review snapshot and has not been regenerated.

## 1. Daily reporting rule

For one well and one operating date, credit only the time actually assigned. A date with three activity types still has one 24-hour budget. Each minute belongs to one base category. The number of categories present has no effect on the weights.

- Enter hours and minutes or review extracted intervals. Preserve existing integer minutes as the calculation source. Decimal hours equal minutes divided by 60. Days equal minutes divided by 1,440.
- Sum all intervals of each type before dividing. Total days equal total unique credited minutes divided by 1,440. Never divide by the number of entries or by hours logged that day. A 12-hour log is 0.5 days.
- Validate without rounding. For 10 Planned + 11 UPA + 4 NPT, flag 25 hours, 60 minutes over budget. Highlight the affected intervals. Preserve the source for correction and prevent submission. Do not clamp to 1, scale the figures or choose which hour to remove.
- Track dates with logs separately. A 6-hour day and a 12-hour day count as two dates and 0.75 logged days. For multiple wells, label the sum as well-days. Filter and subtotal by well before rolling up.
- Use the workspace operating-day start and zone. Split any interval crossing that boundary into its actual portions, preserving original timestamps and source identity. Never duplicate a line in both dates. Honor the existing 23:59 full-day convention only when its precise conditions hold.
- The 24-hour limit is a ceiling. A shorter report period retains its own lower limit. A completeness tolerance cannot authorize excess time. A short log stays short even where policy allows submission. Keep measurement-only mud reports separate from missing operational time.

### Worked example

One possible corrected distribution follows. Only the reporting engineer can identify the actual hour to correct.

| Activity | Hours | Daily fraction | Percent of 24 h |
|---|---:|---:|---:|
| Planned | 10 | 0.416667 | 41.67% |
| UPA | 10 | 0.416667 | 41.67% |
| NPT | 4 | 0.166667 | 16.67% |
| Total calculated from minutes | 24 | 1.000000 | 100% |

The fractions above are individually rounded for illustration. Independently rounding 10/24, 10/24 and 4/24 to three decimals produces 1.001. Proposed display policy for additive tables is to floor each exact fraction to thousandths, then distribute the remaining thousandths by largest remainder, breaking ties in fixed category order. The example displays 0.417, 0.417 and 0.166. Provide exact hours alongside. Use this only for display. Compute totals from minutes, never by summing rounded rows. Apply the same presentation policy to percentages where users expect displayed shares to add up.

## 2. Separate the time measures

1. **Logged activity time.** Proposed source for Planned, UPA and NPT is the reviewed activity type saved on the block. Confirm this mapping with Operations because the current system also stores an allocation. Retired or renamed master records must leave the submitted snapshot intact.
2. **Allocation and slow progress.** Keep PT, UPA, NPT and SP as their own analysis. PT and Planned have different meanings. Count duration once. Preserve the current treatment of a slow-progress flag as a subset of eligible hours. Two slow hours inside ten Planned hours still contribute ten hours, with 0.0833 slow-progress days disclosed separately. A full SP line also needs one base category. Never add an SP flag on top of a full SP allocation. Validate nonnegative duration, eligibility and remaining parent duration.
3. **Programme budget.** Planned programme hours are a baseline, distinct from logged Planned work. For a 24-hour code with 18 confirmed hours, show 6 hours remaining. Do not recognize early completion before closure. Keep an explicit unplanned remainder for split contributions. A sequence correction cannot add clock hours.
4. **Schedule elapsed time.** Milestone-to-report duration, programme start, relative first log and printed drilling days are distinct from logged activity days. The 1 vs 54 test discrepancy requires a separate ruling. Display basis and date alongside the chart. Preserve unknown values when no valid origin exists.
5. **Report population.** Use current, nondeleted, submitted or approved records for official figures. Preserve an explicitly marked draft view. Exclude superseded revisions and linked duplicate sources. Drilling and completion stay separate in scope views. For combined well/date reporting, flag overlaps across scopes and require reconciliation before publishing a single total. Do not silently merge concurrent activities or allocate another 24 hours.

## 3. Delivery sequence

### Phase A — Agree on definitions and preserve the baseline

**Owners — Operations lead and QA.** Resolve the decisions in section 6. Capture expected results for the worked examples and one anonymized multi-day drilling and completion history. Attach expected minute totals to every fixture. Inventory consumers of the existing API fields before changing their meaning.

Compare the previous 63 passing and 12 failing Operations cases on the same revision. Keep the wider 107 backend failures separate. Record existing failures by test name and classify outdated expectations, changed policy and confirmed application defects. Do not update expected values simply to obtain passing tests.

**Exit gate —** The same worked records can be independently reconciled by an engineer and a tester.

### Phase B — Establish a shared calculation and validation path

**Owners — Backend and QA.** Work in backend/app/domain/operations and services/operations. Centralize interval validity, operating-date assignment, duration, category totals and display conversion. Reuse durations.py and metrics.py. Compare reports.py lines 268–347 and 2122–2227 with API readiness and submission logic.

- Make header period, intervals and user-entered duration agree. Where they conflict, show the variance and require correction. Accept adjacent intervals. Reject overlaps even when total hours are below 24.
- Check manual entry, spreadsheet and PDF extraction, supplemental sources, bulk updates, restoration, reopen and resubmission. Quarantine conflicting imported rows for review. Keep a rejected draft out of official reporting.
- Return per-category minutes, total, missing and excess minutes, slow-progress subset, reporting basis, date, scope, revision and offending row references. Preserve compatible existing fields. Assess schema needs only after the code and data inventory.
- Recheck at final submission within the transaction. Verify concurrent saves against the expected update stamp and ensure two simultaneous submissions cannot both claim the same time.

**Exit gate —** The editor, readiness endpoint and submission independently report the same offending rows and totals. No accepted operating date exceeds 1,440 minutes.

### Phase C — Reconcile every screen and export

**Owners — API, frontend and reporting engineers.** Compare elapsed.py lines 24–39, analytics.py lines 44–69, summary.py lines 254–262 and 487–496, and reports.py brief output. Current readers use different precedence rules. Replace local interpretations with the approved definitions.

- Daily Reports and ReportDetail should show each category in hours and days, the remaining or excess minutes and a separate slow-progress note. Explain why submission is unavailable and link to the affected row.
- Elapsed Days should distinguish dates with logs, logged equivalents and allocation totals. Keep existing units and explain any updated labels. Show when drafts are included.
- Operation Summary, Dashboard and Analytics should use identical date, well, scope, revision and status filters for comparisons. Refresh affected views after submit, reopen, restore and correction. Distinguish percent of logged time from percent of 24 hours.
- Keep completion progress ordinal and drilling depth metric. Preserve ROP as matched footage divided by measured rotating hours, with no rate on completion or zero rotating time.
- Update frontend/src/lib/operations.ts, register exports, PDF reports, CSV and Excel together. Include units, filters and basis. Export raw minutes or equivalent precision for reconciliation. Recalculate from raw values after filtering.

**Exit gate —** A reviewer can trace a chart value back to its contributing intervals. The same selection reconciles to the minute across API, screen and downloaded files.

### Phase D — Streamline daily work and protect history

**Owners — Product, frontend and backend.** Retain the current design system. Prioritize the actions that prevent incorrect closeout.

- Preserve rig, well, date and scope when returning from editor to register. Distinguish a new workspace from an empty search. Retain Save, Continue editing and Discard protection.
- Show proposed and reviewed classifications alongside source evidence. Require a cause for NPT and UPA. Apply configured operations-code, agency and reason rules consistently. Keep uncertain correlations visible and manual corrections intact.
- Bulk assignment should identify selected rows, preview before/after values, explain skipped rows and reject empty selection clearly. Never infer a whole day from an empty selection.
- Preserve report history on amendment. Recalculate only the effective revision, keep actor and reason, and compare before/after totals. Preserve issued historical outputs until a change policy is approved.
- Keep sequence outcomes at code level. Verify skipped budget releases once, splits conserve time, and overrun auto-close respects settings. Reconcile the separate 15-hour review variance discrepancy before changing expected tests.

**Exit gate —** One full synthetic shift can be imported, reviewed, corrected, submitted, reopened and resubmitted without double counting or losing traceability.

### Phase E — Regression, performance and release

**Owners — QA and platform engineering.** Repair the missing Overview test target and the correlation guidance assertion. Separate sequence export wording from numeric assertions. Exercise both policy settings and planned row selection. Rerun the Operations suite, full backend suite, TypeScript build, design lint and browser checks in both themes.

Use disposable PostgreSQL for concurrent edits, plan activation and report transitions. Repeat the 1,000-report, 4,000-block benchmark with realistic wells and 50 warm requests. Treat p95 under one second as a proposed target. Verify 24,000 logged hours and measure memory before optimizing. Keep Keploy replay supplementary. Native capture still requires a compatible isolated environment.

Run old and proposed calculations side by side on approved sample data. Report differences by date, well, category, status and reason. Review exceptions with the reporting owner. Pilot on a limited workspace, retain a reversible switch to the prior reader and stop rollout on any duplicate, unexplained difference or lost revision. Never silently backfill signed history.

**Exit gate —** All critical calculation tests pass, no new unexplained regressions, remaining baseline failures have owners and release decisions, and the reporting owner approves reconciliation.

## 4. Acceptance cases

| Input or event | Expected behavior | Status (2026-12-16) |
|---|---|---|
| 10 Planned, 11 UPA, 4 NPT | 25 h. Reject submission with 60 min excess. | **Verified** (`test_dual_axis_and_legacy_sp`, `test_settings_24h_cap`, `submit_refusals`) |
| 10 Planned, 10 UPA, 4 NPT | 24 h. Total 1 day even at display precision. | **Verified** (`test_hamilton_reconciliation_and_tie_break`: `0.417 / 0.417 / 0.166`) |
| 6 Planned, 3 UPA, 3 NPT | 12 h. Total 0.5 days. Flag 12 h missing on a full day. | **Verified** (`test_remaining_acceptance_cases_and_reject_reversal`) |
| 1 hour in each category | 3 h or 0.125 days. No equal credit for merely appearing. | **Verified** (`test_remaining_acceptance_cases_and_reject_reversal`) |
| 8 h in each category | Exactly 1 day. Balance displayed fractions only. | **Verified** (`test_hamilton_reconciliation_and_tie_break`: `0.334 / 0.333 / 0.333`) |
| 24 h plus one minute | Reject even if display rounding or tolerance would conceal it. | **Verified** (`test_remaining_acceptance_cases_and_reject_reversal`: 1441 min -> 422) |
| 10 h including 2 slow hours | 10 credited hours, 2 disclosed separately. Reject 11 slow hours. | **Verified** (`slow_progress_unittest.py`, `test_pairing_blocked_on_save...`, `test_remaining_acceptance_cases...`) |
| One Planned hour allocated NPT | Contradictory pair blocked on save (422) and skipped in bulk assign; `UPA+PT` and `NPT+UPA` allowed and reported on each named axis. | **Verified** (`test_pairing_validation`, `test_pairing_blocked_on_save...`, `test_bulk_assign_rules_and_concurrency`) |
| 05:30–06:30 with 06:00 boundary | 30 minutes per date, one source interval. | **Verified** (`test_split_interval_across_boundaries`, `test_openwells_boundary_aware_clock`, `test_cross_boundary_split_and_quarantine`) |
| Adjacent entries vs one-minute overlap | Accept adjacency, reject overlap (409) regardless of total. | **Verified** (`test_remaining_acceptance_cases_and_reject_reversal`) |
| Exact printed close vs genuine gap | Normalize only the documented 23:59 case. Keep the actual gap otherwise. | **Verified** (`test_pairing_blocked_on_save...`, `test_remaining_acceptance_cases...`) |
| Missing, negative, zero or mismatched duration | Require correction (422) for timed rows. Preserve measurement-only DMR exception. | **Verified** (`test_remaining_acceptance_cases_and_reject_reversal`) |
| Two dates containing 6 h and 12 h | 2 dates with logs, 18 hours or 0.75 days. | **Verified** (`test_remaining_acceptance_cases_and_reject_reversal` on `/elapsed-days`) |
| Reimport or revised report | One effective set of intervals. No duplicate contribution; immutable snapshot on reopen. | **Verified** (`test_submit_concurrency_reopen_revisions_and_system_overrun_reversal`) |
| Overlapping drilling and completion | Preserve each scope as separate `scope_sections` (with `well-scope-days` label) rather than silently merging concurrent scopes. | **Verified** (`test_include_drafts_default_rejected_exclusion_and_scope_sections`, `test_remaining_acceptance_cases...`) |
| Two independent wells each logged 24 h | 1 day per well, 48 h (2 well-days) across portfolio. | **Verified** (`test_remaining_acceptance_cases_and_reject_reversal` on `/dashboard`) |
| Two users edit the same draft | Stale save/submit/bulk-assign refused (409), first change and audit history preserved. | **Verified** (`test_bulk_assign_rules_and_concurrency`, `test_submit_concurrency_reopen_revisions...`) |

## 5. Suggested work packages

1. Definitions, reconciliation fixtures and failing test inventory.
2. Shared calculations and server validation, with compatibility tests.
3. Daily editor and import review, followed by summaries and exports.
4. Sequence variance, revisions and concurrent-edit verification.
5. Regression harness repair, performance checks and limited rollout.

Keep these changes independently reviewable. Each package should include its tests, before/after example and rollback method. Leave costing and invoice calculations untouched.

## 6. Decisions to confirm before implementation

- **Category mapping.** Recommend using the reviewed activity type for the three-way total and retaining allocation as a separately named analysis. Confirm which selection wins when the two differ.
- **Slow progress.** Recommend preserving the existing included-hours approach. Confirm whether any business case treats it as a fourth mutually exclusive category. In either case, never exceed 24 hours.
- **Combined scopes.** Recommend one well/date ceiling for combined reporting and explicit reconciliation of concurrent work. Confirm treatment of genuinely parallel crews.
- **Schedule and variance.** Confirm the official elapsed-day origin and whether only closed codes earn final variance. These decisions are independent of the hours-to-days formula.
- **History.** Recommend preserving issued reports and requiring explicit approval for recalculated historical statements.
