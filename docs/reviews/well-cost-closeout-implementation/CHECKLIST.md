# Well cost closeout, lifecycle enforcement and typed Backdated Records — implementation checklist

> For current conversion and import recovery instructions, use [Stage 3](STAGE-3.md). The original steps below are historical.

Authoritative scope: `docs/reviews/well-cost-lifecycle-and-backdated-records-plan.md`
against base `21cfd89` (plan commit) on branch `arena/af8e1cbf-wellsenseiq`.
Status values: `[ ]` pending · `[~]` in progress · `[x]` implemented · `[v]` verified with evidence.
Unaudited claims are marked *pending*, never verified.

## Package A — Baseline (write-path inventory, capability map, data profile tooling)

- [x] Read plan, AGENTS.md, .agent/README.md, .agent/memory/project.md, .agent/memory/design-system.md, .agent/skills/ui-design.md, SAST revalidation report (2026-12-30).
- [x] Inventory implicit-activation paths: `services/daily_cost.py:create_entry` (auto_start), `update_well_progress` spud (auto_start).
- [x] Inventory forecast consumers: `well_cost_summary` (unconditional avg×remaining), `domain/cost_intelligence.forecast`, `services/cost_intelligence.overview` portfolio fallback, `services/cost_intelligence_ai`, `services/assistant._answer_forecast`, frontend `DailyCostAnalysis.tsx`, `CostIntelligence.tsx`.
- [x] Inventory custom-data readers/writers: JSON `data` column, `column_expression` (report catalog), import preview/commit, export.
- [x] Add read-only legacy profile/discrepancy tool `python -m app.custom_data_profile` (sizes, malformed, duplicate keys, float-precision flags).
- [x] C-note: see git log Package C commit; suites: daily_cost 52, business_dashboard+cost_intelligence green.
- [x] Baseline focused tests recorded: 31 passed / 1 pre-existing failure (SAST downgrade guard) before changes; after Package B: `test_well_lifecycle` 11 passed + same pre-existing failure; `test_daily_cost` 51 passed.

## Package B — Lifecycle

- [x] One operation policy in `well_lifecycle.py` (actions: create_day, edit_existing, submit_existing, reopen_sheet, structural_change, reconcile, amend_progress) with stable reason codes.
- [x] Upcoming: create/copy/import new sheet denied; no auto-activation from cost entry or spud/progress (`auto_start` calls removed from `daily_cost.create_entry`/`update_well_progress`; helper retained unused for rollback internals — verify no callers remain in Package F grep).
- [x] Active: normal authorized operations.
- [x] Final Review: corrections to existing sheets only; redating/cloning/restoring/deleting/purging denied as structural (no clone endpoint exists — copy-to-new-date is create_day, denied). New unplanned section/path/funding creation goes through drilling-paths writers — partially covered: worksheet creation on an existing sheet is edit_existing (allowed); path creation endpoints are outside daily_cost — *pending audit* in Package F.
- [x] Completed: every financial mutation frozen from API and services (save, date, submit, reopen, delete, restore, purge, import, worksheets, reconciliation, progress instants) until reopened. Verified by `test_daily_sheets_follow_the_well_status_ladder` + suite (51 passed).
- [x] Scope resolution: persisted AFE/well relationships only (`persisted_entry_scope`); missing well denied (no silent pass). AFE scope column is NOT NULL with server default in practice; unresolvable scope falls back to the AFE row's stored value only.
- [x] Transition RBAC: `rig-well:start|final-review|complete|reactivate|reopen` in addition to existing update/rollback; provisioning + catalogue + migration; no silent grants to non-owners.
- [x] `expected_revision` optimistic concurrency on transitions (stale/duplicate → 409); well row locked with `SELECT … FOR UPDATE` before eligibility read.
- [x] Append-only `well_lifecycle_transitions` history (event id, org, well, scope, per-scope sequence, before/after well+plan status, action, actor id+snapshot, UTC time, reason, request id, closeout revision link).
- [x] Versioned immutable `well_closeouts` at sign-off (per scope/currency totals, tangible subtotal, source revision refs, approver); reopen preserves prior closeout; re-completion adds a revision.
- [ ] Complete blockers: unresolved drafts/returned sheets/open revisions/pending reconciliations with counts + tangible closeout check with explicit acknowledgement.
- [ ] Transition history API (paginated, filterable, permission-controlled) + audited export.
- [ ] Legacy baseline: existing completed scopes locked immediately; history shows labelled observed baseline with unknown actor/time (synthesised once by migration, marked `legacy_baseline`).
- [ ] Frontend: Wells/DataTable scope badges, last actor, history dialog, allowed-action reasons, 409 refresh without discarding work; Daily Cost register/sheet explanations.

## Package C — Forecast & tangible/anomaly accounting

- [x] Shared eligibility decision (scope status, as-of, state, reason, components) in domain; states final/under_review/budget_only/projected/insufficient_data/partial.
- [x] Completed: no forecast/bands/runway/predicted-overrun anywhere (summary, intelligence, assistant/AI, exports); final incurred + actual variance only.
- [x] Final Review: provisional actuals, no projection. Upcoming: authorized budget only.
- [x] Nullable forecast amounts end-to-end (API schema → TypeScript → charts/AI/exports); no manufactured zero.
- [x] Mixed wells: per-scope basis; combined outlook = closed actuals once + eligible active estimates once; incomplete coverage omits total (no AFE/actual fallback under a forecast label).
- [x] Recurring basis: recurring = total − net tangibles − separately classified one-time adjustments (no double subtraction); tangibles stay in actuals on booking date; pure posting days excluded from operational samples without deleting dates.
- [x] Active estimate = incurred + recurring rate × remaining effective planned days + unbooked tangible allowance (once, floored at zero, only while work remains).
- [x] `DailyCostAnalysis.tsx`: out-of-scope/unplanned/budget independent of forecast panel; chart breakdown markers/legend/tooltip for tangible postings.
- [x] Cache keys bumped / lifecycle revision included where forecast responses are cached.

## Package D — Typed Backdated Records foundation

- [x] Additive migration: typed cell table (text/NUMERIC(28,8)/DATE/TIMESTAMPTZ/BOOLEAN/option_id with storage-kind CHECK), select-option child table, schema-revision headers, row revision + record_date + business-key columns, dataset grants, reporting contract fields, import idempotency token. *(Package A migration `c8d3e5a71b42`; runtime wired in D.)*
- [x] Repository adapter shared by CRUD, import, matching, export, filter/sort and report source queries; legacy JSON retained read-only during rollout (reads fall back per-row until backfilled). *(`_write_cells` dual-write; `_typed_row_values`/`_values_for_rows` cell-first reads; `_typed_expr` → `typed_column_expression`; `refresh_links_core` and exports share it.)*
- [x] Exact Decimal parsing from original strings; overflow/scale rejected visibly; decimal strings returned to clients. *(Scale/overflow/bounds/integer-semantic rejections pinned by `test_exact_decimals_overflow_scale_and_bounds_rejected_visibly`.)*
- [x] Business-key uniqueness enforced by DB partial unique index on normalized length-delimited key + service pre-check. *(Composite keys incl. case-folding and delete-frees-key: `test_composite_business_key_uniqueness`.)*
- [x] Dataset grants enforced in list/rows/search/lookup/preview/matching/imports/exports/report catalog. *(New datasets default `restricted`; `test_restricted_dataset_grants_gate_every_surface` covers list/detail/query/export/catalog + read-vs-write import; schema right `custom-data:schema` gates grants/schema edits.)*
- [x] Archive read-only; destructive schema changes blocked for report-referenced fields/datasets. *(Type change/removal/purge blocked when a saved report references the column/dataset — `_report_referenced_columns`.)*
- [x] Backfill: resumable batched command with checkpoints + parity verification (`python -m app.custom_data_backfill`), float-precision flags surfaced not hidden. *(`test_backfill_converts_flags_and_verifies_parity`.)*
- [x] Report Builder `column_expression` reads typed cells via scalar subquery. *(`test_report_sum_reads_typed_cells` + existing virtual-source suite.)*

## Package E — Historical experience

- [x] Designer: unit/currency/semantics (integer/quantity/percentage/money), record-date column, composite key, permitted values, bounds, reference target, aggregation hint. *(Backend fields + enforcement in D; designer controls in ColumnBuilder, composite-key guidance, single record-date picker.)*
- [x] Grid: server filter/sort/pagination (20/50/100), paste multi-row preview with row errors, stale-row 409 resolution, provenance + history display. *(PasteRows dialog previews and commits through the audited create endpoint; DetailRail sends `expected_revision` and offers reload-on-409; history endpoint + rail timeline.)*
- [x] Import: atomic commit, idempotency token replay, stale preview rejection, replace requires replace-permission + confirmed deletion count, per-version mappings retained. *(Token bound to actor/tenant/dataset/payload fingerprint; `expected_schema_version`; replace gated on `custom-data:replace` + confirm + exact count + non-empty valid file; mappings retained on batch and reusable in the review screen; unchanged-row counting.)*
- [x] Export: formula-safe, precision-safe; errors downloadable with file row/column/reason. *(Existing safe-cell + exact-decimal export from D; errors.csv carries file_row/column/label/value/problem; preview problems downloadable too.)*
- [x] Power BI readiness: documented flat projection + bounded extract endpoint + data dictionary; no live connection/credentials. *(`docs/backdated-records-powerbi.md`; `/reporting/dictionary` + `/reporting/extract` with (since, cursor) high-water paging, tombstones, 5,000-row page cap; designer reporting panel.)*
- [x] Historical rows never write wells/rigs/blocks/costs (existing isolation preserved and regression-tested). *(`test_historical_rows_never_write_master_data` snapshots master counts across import + match.)*

## Package F — Release rehearsal & deliverables

- [x] Focused backend tests (lifecycle × scope × permission, races via locked rows, forecast examples §4.2, typed-cell round-trip, import modes/idempotency, grants). *(Stale-revision race test; §4.2 synthetic examples incl. completed-early final and tangible/recurring scoring; typed/grants/idempotency in D/E suites. True row-lock racing needs PostgreSQL — pending below.)*
- [x] Existing relevant suites green (well lifecycle, daily cost, custom data, cost intelligence, report builder). *(custom-data 22, report-builder 30, daily-cost+intelligence+dashboard 76, backup 26 passed; lifecycle+drilling-paths 29 passed with 1 pre-existing SAST-downgrade failure at `d7e3a91c4f60`, unrelated and present on base.)*
- [x] Frontend `tsc -b` + production build; design-lint on touched files. *(Green; design-lint clean, 346 files.)*
- [x] Migration upgrade → downgrade → upgrade on disposable SQLite; PostgreSQL 18 rehearsal recorded as pending if unavailable locally (do not claim). *(SQLite rehearsal verified incl. legacy JSON intact after downgrade; PG18 pending — no PostgreSQL in sandbox.)*
- [x] REPORT.md: completion matrix, modified files, migration instructions, RBAC matrix, data dictionary, verification results, rollback, limitations. *(+ synthetic `sample-extract.json`; drilling-paths Final Review writers audited and guarded, Package B note closed.)*
- [x] `.agent/memory/project.md` updated; `make graph` regenerated.
- [x] Commits per work package on `arena/af8e1cbf-wellsenseiq`, pushed; PR opened; main untouched.
