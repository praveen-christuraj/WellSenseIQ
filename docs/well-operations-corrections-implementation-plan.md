# Well Operations Module — corrective implementation plan

**Status:** Approved; implementation completed  
**Prepared:** 2 December 2026  
**Scope:** The seven requested Well Operations changes only  
**Execution constraints:** Do not run `pytest` or GitHub checks. Begin implementation only after explicit approval of this plan.

## 1. Objective and guardrails

Address the seven reported defects while preserving all existing report fields, data, calculations, permissions, audit history, exports, and workflows. The UI work is compaction and clearer progressive disclosure—not removal of functionality or data. Keep the flat daily-report register and the programme-activity view; keep both sequence outcome and schedule-position concepts distinct; do not silently discard unsaved edits.

The plan below records code-backed findings where possible. For the reported 422, the precise response body/request has not been supplied, so diagnosis must begin by capturing the failing request and validation detail rather than guessing at a single cause.

## 2. Findings from the current code

- **Bulk assignment scope:** `frontend/src/components/operations/BulkAssignDialog.tsx` currently constructs a payload with an empty `block_ids` array. The dialog receives the selected blocks from `ReportDetail.tsx`, but the request does not send their IDs. In `backend/app/services/operations/bulk_assign.py`, an empty block list permits the request to load all blocks for the report; `_targets()` also treats no block IDs as the report-level target. This aligns directly with the “selected-only changes all blocks” report.
- **Cause-code rule:** `backend/app/domain/operations/requirements.py` already makes `cause_code` mandatory for Activity classifications `NPT` and `UPA`, and `validate_blocks()` returns a 422 when required fields are missing. The remaining work is to verify that Activity selection updates the persisted classification and that the editor visibly marks, collects, and validates Cause Code in the same interaction. Allocation (PT/NPT/UPA/SP) is explicitly a separate axis from Activity classification.
- **Lag Provenance:** `backend/app/services/operations/seq_codes.py::_provenance_out()` obtains NPT/UPA provenance from `ledger.unplanned.npt_hours` / `upa_hours`. However, `reports.py::_contributions()` allows an activity-block contribution with a plan item ID to enter the programme-code ledger, while only contributions without a plan item enter the unplanned ledger. This is a likely source of incomplete provenance when an NPT/UPA block is also linked to a programme code. The correction must account for both coded and uncoded contributions without double-counting.
- **Programme summary / 422:** `Reports.tsx` requests `GET /operations/reports/sequence-summary?well_id=…&scope=…` when the “By programme activity” view is selected. The backend declares `well_id` as a required query parameter and restricts `scope` to empty, `drilling`, or `completion`. The actual 422 detail is not present in the report, so inspect the browser Network request/response first (including query values and response body) to determine whether it is malformed input, scope validation, or another request validation issue.
- **Analytics graph:** The analytics response already has both `lag_series` (schedule position from programme/depth comparison) and `lead_lag_series` (milestone/sequence-ledger lead/lag, including signed `lead_days` and `comparison`). `Analytics.tsx` currently assigns `data?.lag_series` to `lag`, plots `lag_days`, and titles the graph “Schedule position · ahead (+) / behind (−)”. This is the central mismatch with the requested proper lead/lag calculation.
- **Draft + sequence-code flow:** `ReportDetail.tsx` holds edited report blocks in component state, marks changes `dirty`, persists them through `persist()`/`saveReport()`, and opens the full-page sequence assignment route. `AssignSequencePage.tsx` then applies sequence assignments through a separate API request and navigates back. Navigation must not discard dirty block edits or run the sequence assignment against stale server state. On return, report blocks and the sequence-code/ledger data need to be reloaded from their persisted source so already-saved codes are populated rather than appearing blank.
- **Well-path diagram:** The page currently renders a single `ChartPanel` titled “Casing, hole and trajectory” containing one `WellDiagram` SVG. That SVG draws construction on MD and vertical section on TVD side by side, but also puts annotations and two rows of symbol key inside the same fixed-width SVG. This is vulnerable to collisions/clipping at narrow rendered widths. The attached reference shows the labels for the latest survey, report date/hole depth and bit depth overlapping near 1,333 m MD, with the legend also crowded.

## 3. Work packages and acceptance criteria

### WP1 — Make bulk assignment selection-safe

**Primary files:**
- `frontend/src/components/operations/BulkAssignDialog.tsx`
- `frontend/src/pages/operations/ReportDetail.tsx`
- `frontend/src/lib/operations.ts` (bulk request contract, if adjustment is needed)
- `backend/app/services/operations/bulk_assign.py`
- `backend/app/api/operations.py` (only if request validation/contract needs to become explicit)

**Implementation approach:**
1. Send the exact selected block IDs in both preview and apply requests. Ensure the dialog's selected set—not a display count or report-wide fallback—is the payload source.
2. Make the target scope visible before applying: selected lines and count when selected; an explicit “all blocks in this report” scope when none are selected. Do not let an empty ID array ambiguously mean “all” without the UI clearly telling the user.
3. Harden the backend contract so a malformed/empty targeted request cannot silently broaden an intended selection. Preserve a separately explicit report-wide operation if that is the existing supported path.
4. Keep current per-block activity-type restrictions, preview-before-write, skipped-line reasons, audit records, and draft-only behavior.

**Acceptance criteria:**
- Selecting a subset changes exactly those block IDs; all unselected block values remain byte-for-byte unchanged.
- Preview and apply show the same target set and counts.
- A no-selection action is clearly scoped and cannot be mistaken for selected-only assignment.
- Stale/foreign block IDs fail safely; they never broaden the target.
- Existing permission, validation, and audit semantics remain intact.

### WP2 — Enforce UPA/NPT Cause Code and correct Lag Provenance

**Primary files:**
- `backend/app/domain/operations/requirements.py`
- `backend/app/services/operations/bulk_assign.py`
- `backend/app/services/operations/reports.py` (`_contributions` and ledger inputs)
- `backend/app/services/operations/seq_codes.py` (`_provenance_out` / summary serialization)
- `frontend/src/components/operations/report/RowInspector.tsx`
- `frontend/src/components/operations/report/ActivityGrid.tsx` (only if Activity editing is wired there)
- `frontend/src/pages/operations/CommandCentre.tsx`
- relevant operations schemas in `backend/app/schemas/operations.py` and `frontend/src/lib/operations.ts`

**Implementation approach:**
1. Trace Activity selection from the editor through the selected master-data record, classification snapshot, save payload, and backend validation. Retain the established rule: Activity of type UPA or NPT requires Cause Code; planned Activity does not. Surface this as an immediate required-field cue and a clear block-level save/submit message, not only a later generic 422.
2. Establish the intended provenance source of truth and counting policy for both programme-coded and uncoded blocks. Include UPA/NPT contributions that currently flow through a plan item in the appropriate Lag Provenance values, while keeping sequence-code actuals and aggregate lag arithmetic correct and avoiding duplicate contribution totals.
3. Verify that Command Centre reads the same canonical response as the programme summary and presents `UPA` and `NPT` distinctly, including known zero versus unavailable/unknown values as the existing API contract allows.
4. Keep SP as a label on already-counted hours, not an extra subtraction; preserve the current lead/lag accounting convention.

**Acceptance criteria:**
- Selecting an NPT or UPA Activity marks Cause Code required immediately; blank Cause Code cannot be saved/submitted, and a valid library code can be saved.
- Planned Activity does not acquire a false Cause Code requirement.
- Lag Provenance correctly reflects NPT and UPA for both programme-coded and unplanned lines according to the canonical ledger, without double counting.
- Command Centre and the report/programme summary reconcile for the same well, scope, and as-of data.
- Existing totals and permission/audit behavior are preserved.

### WP3 — Resolve and prevent the “By programme activity” 422

**Primary files:**
- `frontend/src/pages/operations/Reports.tsx`
- `frontend/src/lib/operations.ts` (`reportSequenceSummary`)
- `backend/app/api/operations.py` (`reports_sequence_summary`)
- `backend/app/services/operations/seq_codes.py` (`sequence_summary`)
- associated `OpsReportSequenceSummaryOut` schema

**Implementation approach:**
1. Reproduce once in the UI and record URL, query parameters, HTTP response body, well identity, and selected scope. Confirm whether the failing request is specifically the sequence-summary request rather than another request on the page.
2. Match the request construction to the response model and endpoint contract; correct the actual invalid/missing parameter or service-level validation condition identified by the response. Confirm valid no-baseline and empty-data responses remain successful states rather than errors.
3. Improve the programme-view error message to show the actionable server validation detail safely and provide a retry or route back to “By day”, without hiding the failure.
4. Check scope changes and well changes during loading so a late response cannot display a previous well's summary/error.

**Acceptance criteria:**
- The By programme activity view loads for valid drilling and completion contexts and handles no active programme as the designed informational empty state.
- A malformed or genuinely invalid request is not masked; the user sees a useful error, and the request/response can be diagnosed.
- Switching well/scope cannot show stale programme data.
- The flat By day view, filters, selection, and exports remain unchanged.

### WP4 — Plot actual lead/lag rather than schedule-position series

**Primary files:**
- `frontend/src/pages/operations/Analytics.tsx`
- `frontend/src/lib/operations.ts` (`OpsTimeDepth` types)
- `backend/app/services/operations/analytics.py` (`time_depth` serialization; change only if the required series contract is incomplete)
- `backend/app/domain/operations/milestone.py` (calculation source; preserve unless a calculation defect is found)

**Implementation approach:**
1. Drive the lead/lag chart and its table field from `lead_lag_series` / `lead_days`, keyed by report ID. Keep `lag_series` available for a separately labelled schedule-position reading if it is still useful elsewhere; do not mix the two metrics in a single chart or column.
2. Use the canonical signed lead/lag convention from `compute_lead_lag`: positive means ahead, negative means behind, zero means on plan. Use `comparison` for semantic colouring/labels, and show unavailable values as gaps rather than zero.
3. Rename the figure, axis, tooltip/caption, and table column to explicitly say “Lead / lag (days)” and explain the basis (milestone elapsed time and confirmed sequence ledger). Where useful, retain schedule position only as a separate, clearly named secondary chart/table measure.
4. Align report selection/click behavior and dates to the lead/lag series' report IDs.

**Acceptance criteria:**
- The graph plots the same signed Actual Days lead/lag values shown by the lead/lag service for each report.
- Positive/negative signs and ahead/behind labels agree with `comparison` and the existing Operations guide.
- Missing origin/no-work/unknown readings remain missing, not plotted as zero.
- Schedule position is never presented as lead/lag; if retained, it is clearly separate and retains its existing meaning.

### WP5 — Compact the report-entry and operation-summary experience without removing data

**Primary files (initial scope):**
- `frontend/src/pages/operations/ReportDetail.tsx`
- `frontend/src/components/operations/report/ActivityGrid.tsx`
- `frontend/src/components/operations/report/RowInspector.tsx`
- `frontend/src/pages/operations/Summary.tsx`
- `frontend/src/components/operations/report/ReportSequenceSummary.tsx`
- related styles/layout components only where needed

**Implementation approach:**
1. Map the current entry page and operation summary into essential-at-a-glance, frequent actions, and detail-on-demand groups. Preserve every existing field, row, value, action, export, and validation path.
2. Reduce visual repetition and vertical density: concise labels, consistent field grouping, compact table row spacing, clearer hierarchy, and a pinned/steady action area where appropriate. Retain the full detailed inspector for the selected block instead of repeating its information across the grid and surrounding copy.
3. Use progressive disclosure for secondary/advanced groups (collapsed but discoverable), with clear counts/status and an obvious way to expand. Preserve direct access and keyboard/assistive-technology semantics.
4. On operation summary, prioritize key totals and the current status while retaining all existing detailed ledger rows, provenance, tables, filtering, exports, and explanatory content in compact sections or expandable detail.
5. Check desktop, tablet, and mobile layouts to ensure compactness does not create horizontal clipping or hide critical required fields/actions.

**Acceptance criteria:**
- No field, data entry, row, calculation, action, permission gate, or export is removed.
- Users can still reach every existing workflow without a new dead-end or extra irreversible step.
- The default view presents the next likely action and selected block's essential details clearly, with lower-frequency detail available on demand.
- No crowded/stuffed text blocks or overlapping controls at supported viewport sizes; existing accessibility labels and keyboard behavior remain usable.

### WP6 — Preserve edits through sequence-code navigation and reload saved codes

**Primary files:**
- `frontend/src/pages/operations/ReportDetail.tsx` (`dirty`, `persist`, `openAssign`, `load/reset`)
- `frontend/src/pages/operations/AssignSequencePage.tsx`
- `frontend/src/components/operations/report/ActivityGrid.tsx`
- `frontend/src/components/operations/report/RowInspector.tsx`
- `frontend/src/lib/operations.ts` (report/block and sequence-code contracts)
- `backend/app/services/operations/seq_codes.py` (`report_codes`, `apply`, read/write response fields)
- `backend/app/services/operations/reports.py` (block serialization and persistence)

**Implementation approach:**
1. Add an explicit unsaved-change boundary before leaving ReportDetail for sequence assignment. Offer and implement a safe “save draft and continue” path (or an equivalent deliberate confirmation workflow); if save fails, stay on the report. Never navigate away and silently lose dirty activity codes or other block edits.
2. Ensure the sequence assignment runs against persisted, freshly loaded blocks after any requested draft save. Preserve the selected block IDs across the full-page route and return navigation.
3. Make the saved code mapping authoritative and consistent across report block serialization, timeline-code reads, and split-code records. On return, reload the report and sequence data; display the saved sequence number/code on each applicable block and restore budget figures for already-assigned lines.
4. Distinguish “no code assigned” from “could not load” and “selection not in the current report” in the UI. Avoid resetting a successful saved mapping to empty state while asynchronous reloads are pending or failing.
5. Keep separate line-level code assignments and split allocations intact; do not flatten or overwrite a split when reloading.

**Acceptance criteria:**
- Editing Activity/Allocation/Cause or other block fields, then opening sequence assignment, cannot silently discard edits. Save failure keeps the user on the report with edits intact.
- Applying a code returns to the report with the updated code visible without requiring a second save.
- Reopening a saved draft displays all prior codes and split allocations correctly; no blank picker state replaces saved values.
- A truly uncoded line remains visibly uncoded; load errors are not shown as empty success.
- Existing draft/submission immutability, permissions, audit trail, and sequence budget checks remain intact.

### WP7 — Separate well-construction and trajectory visuals; prevent label/legend collisions

**Primary files:**
- `frontend/src/pages/operations/WellPath.tsx`
- `frontend/src/components/operations/WellDiagram.tsx`
- `frontend/src/components/operations/WellVisualInspectors.tsx`
- `frontend/src/components/operations/WellPathPanel.tsx` and any compact dashboard callers of `WellDiagram`
- `frontend/src/lib/operations.ts` only if types need no more than a presentation-safe adjustment

**Implementation approach:**
1. Split the current combined “Casing, hole and trajectory” presentation into two distinct, independently titled and expandable visuals: **Well construction (MD)** for casing, shoes, open hole, hole/bit depth; and **Trajectory / vertical section (TVD)** for surveyed/planned trajectory. Retain the shared selected-station behavior and underlying path data.
2. Separate the SVG/layouts or make each subvisual responsive to its actual container width. Do not keep both drawings in a fixed 620-unit SVG that is merely scaled down on a narrow page.
3. Replace collision-prone free-position labels with a priority/avoidance strategy: place depth labels in reserved annotation gutters or use compact marker labels plus a readable detail/key outside the plot. If labels are near each other (for example last survey and hole/bit around 1,333 m), stagger them or use a non-overlapping callout/leader. Preserve exact values and report date in an accessible tooltip/detail area even when labels are abbreviated.
4. Move symbol legends out of the plot into a responsive, wrapping legend beneath the relevant visual; wrap or stack on narrow screens. Keep tooltip/ARIA descriptions and print/export behavior.
5. Verify colors, contrasts, all axis names (MD vs TVD), zoom/window, selection highlights, survey-vs-plan meaning, and unknown/unsurveyed/open-hole caveats remain explicit.

**Acceptance criteria:**
- Construction and trajectory are two distinct, independently readable visual panels; no axis conflation.
- On narrow/mobile and standard desktop widths, casing/shoe/open-hole/hole-depth/bit-depth/last-station labels do not overlap, clip, or collide with each other or with the legend.
- The attached collision case is readable around 1,333 m MD, with report date, hole depth, bit depth, and last station still available and attributable.
- Legend items wrap without overlap; visual meaning remains available without relying on color alone.
- Existing zoom, selected survey, table cross-highlighting, expand/print, and data/provenance semantics are retained.

## 4. Suggested implementation order and dependencies

1. **WP1 bulk selection safety** — isolated, high-impact data-integrity fix.
2. **WP6 draft/sequence navigation** — protects edits and must be stable before polishing entry interactions.
3. **WP2 Cause Code + provenance** — validate classification wiring, then unify ledger aggregation and Command Centre presentation.
4. **WP3 422** — capture exact failing request and fix based on its actual validation/service error; can proceed independently after diagnosis.
5. **WP4 Analytics lead/lag** — consume the existing lead/lag series and keep schedule position distinct.
6. **WP7 Well-path split/responsive labels** — visual decomposition and collision treatment.
7. **WP5 density/flow compaction** — do after the data and navigation behaviors are stable, so visual reorganization does not conceal unresolved rules.

Parallel work is possible between WP3, WP4, and WP7 once relevant contracts are confirmed. WP2 should precede any summary layout changes that rely on provenance figures. WP6 should precede entry-page workflow compaction.

## 5. Validation plan after approval (without pytest or GitHub checks)

Per the standing instruction, **do not run pytests or GitHub checks**. After implementation, validate using focused code review and manual browser/API scenarios only, unless the user separately changes that constraint:

- Bulk assign: selected subset, no selection, all-block explicit scope, stale ID, mixed Activity types, preview/apply parity.
- Cause/provenance: planned vs NPT vs UPA Activity; coded and uncoded time; cause required/valid; verify totals do not double count and compare Command Centre with programme summary.
- Programme view: capture actual 422 response if reproducible; valid well/scope with and without active baseline; change well/scope during loading.
- Analytics: compare chart/table values and signs to the API lead_lag_series; check no-origin/no-work readings and separately named schedule position.
- Draft/sequence: unsaved edits → assignment route; save failure; assign then return; saved draft reload; split-coded line reload; true uncoded line.
- UI compaction: field/action inventory against current interface; desktop/tablet/mobile; keyboard and screen-reader labels; no lost entries/exports.
- Well path: attached 1,333 m collision scenario; narrow and wide viewports; no survey/partial survey/planned trajectory; expanded and print rendering.

## 6. Risks and controls

- **Lag attribution / double count:** UPA/NPT hours may be programme-coded or unplanned. Define the bucket attribution once in the service ledger and validate reconciliation identities before changing presentation.
- **Unsaved changes versus direct sequence write:** Saving the draft before sequence assignment can change the request timing and budget preview; make this order explicit and reload the server state before preview/apply.
- **Ambiguous 422:** Without the response body, a code change may mask the wrong failure. Collect request details first; retain useful validation messages.
- **Responsive SVG and print:** Splitting visuals can affect screenshot/export capture. Keep figure keys and export affordances valid and verify generated print output manually.
- **UI compaction regression:** Use a before/after inventory of existing fields, data, and actions as a scope guard; no removals or silent default changes.

## 7. Approval and implementation record

The user approved this plan on 2 December 2026. Implementation has been completed on the active branch. Frontend production build and Python syntax compilation succeeded. No pytests or GitHub checks were run. The exact original 422 response was not available during implementation; the UI now avoids requesting a scope-ambiguous programme summary and asks the user to choose Drilling or Completion.
