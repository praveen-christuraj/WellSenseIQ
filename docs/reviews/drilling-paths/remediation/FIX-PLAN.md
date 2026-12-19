# WellSenseIQ | Drilling and cost remediation

**Implementation and acceptance plan · Revision 3.1**

**Reviewed source**  [main at 0f6bed979b31ec15a37c2f8ac7aeab985d74e9ad](https://github.com/praveen-christuraj/WellSenseIQ/tree/0f6bed979b31ec15a37c2f8ac7aeab985d74e9ad) · **Release recommendation**  Hold until verified

## 1. How to use this plan

**Revision 3.1 · Application code only.** Keep the VM on PostgreSQL **18.6** (`postgres:18.6-alpine3.24`). This instruction overrides any conflicting database guidance in older material. Limit changes to the required application code, Alembic schema and data migration code, tests, documentation and evidence. Every migration or rollback rehearsal in this plan concerns the application schema and records on the same database engine version.

**Leave infrastructure untouched.** Do not change PostgreSQL versions, image tags, digests, Compose files, Dockerfiles, Dependabot, deployment settings or volumes. Do not connect to the VM, run the deployment stack, recreate containers or mount `postgres18_data`. Use separate disposable test databases only. The repository image tag does not select the test target.

The goal is to follow one physical well through its entire life. An engineer can start directly with Main Hole (MH), start Pilot Hole (PH) alone, or plan both. A field decision may add one or more sidetracks (ST). A controller can price and reconcile separate work under shared or independent AFEs. Management can trace each reported well, drilled section, metre, day and amount to the evidence that qualified it.

Use [the implementation prompt](AGENT-PROMPT.md) and [the verification register](VERIFICATION.csv) together. Read the original [Revision 2 plan](../IMPLEMENTATION-PLAN.md) §§1–11 including every A01–A46 variant. It remains the scope contract. This supplement specifies fixes, additional regression tests, acceptance evidence and work order. If a previous completion claim conflicts with a reproduced result, use the result and retest the current branch. Preserve the earlier plan and historical [stage report](../STAGE-WISE-REPORT.md).

**Scope control.** One coordinated implementation branch and one integrated review. Deliver incremental, testable changes in dependency order. Keep the application deployable with enhanced features disabled. This plan does not authorize a production migration, live repair, deployment, direct push to main, data purge, unrelated UI redesign, new infrastructure, or changes to Compose, credentials or authentication policy. Retain intentional draft visibility and include/exclude-drafts behavior. Keep the existing permissions, approval boundaries and independent scope lifecycles. Follow [the Operations and Costing decision](../../../operations-costing-decoupling.md). Both modules may use shared Rig & Well facts. Neither may read or write the other's working records to implement this change.

### Accountability

- **F01–F30** correspond one for one to the 30 remediation priorities. Each contains an additional mandatory regression or delivery check. Numbers retain review order. F01–F10 are release blockers, F11–F19 engineering and financial workflows, F20–F25 operational integration and F26–F30 certification. All are required for this delivery.
- **A01–A46** retain the original inputs and expected results. The register reproduces them and links them to fix IDs. A red test in an earlier report is a starting point. A previous green smoke test earns no automatic pass.
- **G01–G08** are review gates in §10. The agent records evidence after each change. At each checkpoint list remaining cases, unresolved variants and blockers. A partial feature stays open. A test module, endpoint, table, successful build, skipped case or screenshot alone cannot close a workflow.
- **Required deliverables** include migrations and repair tooling, functioning backend and screens, imports, exports and reports, automated tests, a populated evidence register, reconciliation results, a restore and rollback runbook and a final change report. Preserve the empty register as the checklist. See §9 for the working copy and proof format.

### Execution sequence

| Wave | Work in this order | Exit condition |
|---|---|---|
| 0 · Baseline | Start F26–F30 immediately. Capture previous results, versions, fixtures and known failures. | G01. Every item has a planned test and owner. |
| 1 · Schema compatibility | F01, F02, F10. Expand schema with compatibility reads. Cover previously migrated schemas. | PostgreSQL 18.6 and SQLite reach the expected schema. Existing behavior survives with flags off. |
| 2 · Identities | F03, F09, F11, F12, F14, F23. Establish permanent identity, controlled changes and dates before downstream joins. | G02 and G03. Can follow one PH through an approved MH and an actual ST without reopening the well. |
| 3 · Measurements | F06–F08 and F13. Use those identities for authorization, evidence and period reporting. | G04. All numerical controls and corrections reproduce. |
| 4 · Commercial | F04, F15, F16, F05, F17–F19 and F22. Trace a source charge to every total. | G05. Coverage, worksheets, rate changes and physical transactions reconcile. |
| 5 · Operations and management | F20, F21, F24, F25 and affected reporting, imports and export clients. | G06. Users can complete the whole workflow in the application. |
| 6 · Certification | Finish F26–F30 on a clean release candidate. Run original scenarios and all additional regressions together. | G07 and G08. Record an explicit readiness recommendation and any release hold. |

A blocked dependency keeps downstream results provisional. Continue independent work. After any change to a shared key, calculation or approval, rerun affected consumers and the integrated acceptance case.

### Evidence from the review

These are historical observations at the reviewed SHA, not test results for a future candidate. Reproduce with synthetic records before fixing. Save both outcomes under the same case ID.

| Observation | Reproduction and risk | Required check |
|---|---|---|
| Prior isolated test stopped at `f3a9c1e24b78` | Revision `d1e2f3a4b5c6` compared Boolean flags to 0. This earlier test used a different major version. Recheck on 18.6. | F01, F27 |
| Migrated SQLite could not read two SOW scope tables | ORM expected `plan_side` and `pair_key`. Determine inherited schema intent before repair. | F02 |
| A repeated hole size lost its PH baseline | PH 0–1,000 and MH 0–3,000 gave two configurations and only one frozen section. | F03, F04 |
| Edited item kept another price | Changing A to B yielded $100. A fresh B yielded $240. A future price also appeared on an earlier sheet. | F05, F17 |
| Edited depth changed the untouched endpoint | Correcting 100–1,000 ft to 100–1,100 ft yielded 325.989696 m. Pending and rejected corrections removed the prior 274.320 m. | F06, F07 |
| Trip crashed meterage | A verified 120–120 m trip triggered an empty-list error. | F08 |
| Path ownership could change | One supplied occurrence ID was accepted twice across PH and MH. | F03 |
| Approval and field checks failed | A fictitious adjustment authorized MH creation. An ST could start inside an undrilled gap or before drilling. | F09, F12 |
| Rollout and baselines diverged | PH was created with writes off. A 1,000 m draft edited to 900 m still showed 1,000 m first authorized. | F10, F13 |

Other items stem from incomplete integration, missing evidence or code inspection. Do not describe them as reproduced production incidents. At review time 10 of 14 isolated focused tests passed. A combined run also had SQLite teardown errors. The full suite and all 46 scenarios remain to be demonstrated.

## 2. Baseline and technical contract

Read `AGENTS.md`, `.agent/README.md`, `.agent/memory/project.md` including standing conventions, design guidance, applicable repository skills and graph. Read the previous reports as history. Confirm current repository versions, diff the reviewed commit to the actual base and preserve intervening work. Locate the exact current implementations before changing them. Backend paths below start at `backend/app/`, frontend paths at `frontend/src/` unless otherwise stated.

### Required inventories before implementation

1. Trace one conventional well through both scopes, configuration, approval, cost entry, DDR, close and historical export. Trace one PH-only well from draft through submission. Save anonymized fixture IDs, API responses, source counts, unit and rate origins, audit events and normalized report values.
2. Make a table of every place a section master, section code, depth, display name, index, path type or date is treated as unique. Inspect relational keys, DTOs, form state, selectors, dictionaries, unique constraints, charge scopes, filters, cached summaries, charts, reports, imports and background jobs. Name each replacement and regression. Preserve master IDs for catalogue relationships.
3. List every depth reader/writer with source unit, raw/normalized state, datum, quantity type, stored precision, formula version and display rounding. List every price reader/writer with lock, authority, date, scope, UOM, currency, conversion and override policy. Include imports, bulk actions, report engine and assistant facts.
4. Trace lifecycle transitions, approval rights, rollback, release, deletion, retention and restore across all new and existing tables. Inventory read and edit roles, restricted workspaces and old API clients. Maintain an automated check for Operations and Costing independence.
5. Use isolated disposable database, upload and backup directories. Verify target identity before commands that create, modify or drop data. Keep production credentials and data out of tests and evidence.

### Shared identity and time rules

| Record | Stable identity and ownership | Required integrity |
|---|---|---|
| Well | Existing workspace + Well ID with independent Drilling and Completion scope | One physical identity, original spud preserved. Scope deletion and restoration do not renumber historical records. |
| Path | Well + permanent path ID and unique display code | PH or MH may be original. Late MH is revision-added. ST is always an unplanned field decision, even after approval. Programme order is independent of parentage. |
| Section / WB | Well + permanent occurrence ID + owning path | Master hole size is reusable. WB code is unique in the well and never recycled. Editable plan rows may be rebuilt while WB identity persists. Completion uses COMPLETE with no WB. |
| Planned work | Scope revision + occurrence + phase identity and work type | Keep before/after pairs and source keys stable across reordering, changes, cancellation and rebase. Preserve approval and effective instants. |
| Actual work | Evidence ID, occurrence, path, effective time, verification event and correction chain | A correction retains the original and supersedes it only on approval. Preserve as-issued and currently effective results separately. |
| Finance | AFE, scope and price versions, worksheet, persistent source line, allocations and reversals | Track contract and allowance independently of engineering approval. Reconciliation uses permanent source IDs. Equal amounts can be different transactions. |
| Time | Actual instant and WAT reporting date, plus recording and approval instants | Store timezone-aware instants consistently. Use Africa/Lagos business dates and half-open time ranges. Keep historical approval knowledge distinct from effective dates. |

Use typed relational columns, appropriate indexes, foreign keys and uniqueness. Keep company and well ownership consistent across links through database constraints where supported and service validation within one transaction. Keep money, depth and time arithmetic exact. Reject stale expected revisions with a reviewable conflict. Associate mutating requests with an operation, scoped request key and comparable payload. Replaying the same request returns its original result. Reusing its key with changed content must fail. Lock the relevant parent first, acquire child locks consistently and enforce uniqueness as the final check.

An audit event must identify the authorized actor, action, subject, previous/new revision, reason, effective time and outcome under existing audit rules. A failed edit must never leave a partial financial posting, reparented WB or orphaned price. Filter reads, previews, lookups, imports and exports by the same tenant, role and scope rules as the final command.

## 3. Release blockers

### F01 · Repair the Alembic migration on PostgreSQL 18.6

**Start in** `backend/alembic/versions/d1e2f3a4b5c6_drilling_paths_meterage_and_supplemental_rates.py`, especially the backfill around line 534, and the migration history on the current branch.

1. Run the original migration on a disposable PostgreSQL 18.6 fixture at `f3a9c1e24b78`. Capture the actual result and, on failure, the statement and schema after rollback. Compare offline generated SQL and actual online execution where supported.
2. Replace integer comparisons on `drilling_is_deleted` and `drilling_purged` with typed Boolean predicates compatible with PostgreSQL and SQLite. Inspect every default, raw comparison, timestamp binding, FK creation, duplicate key and batch alteration in the affected migration. Test the rest of the path after the first error is removed.
3. A later migration alone cannot unblock a database stopped before this revision. Apply the smallest compatible correction to the blocked upgrade path under repository migration policy. Ensure this path does not make irreversible assumptions about ambiguous legacy wells. Add a forward, idempotent corrective migration for databases already at or beyond this revision. Document the historical file change and the two upgrade routes. Never stamp over a failed step or rebuild a user's database.
4. Separate schema expansion from reviewed data mapping. Track mapping source, version, outcome and exception as F10 requires. Assert one Alembic head and supported startup/API compatibility.

**Prove** Fresh and populated schemas on isolated PostgreSQL 18.6 and SQLite reach one Alembic head. Repeat schema migration and actual mapping twice. Capture server version, schema revision, stable IDs, exclusion of deleted/purged records, counts, constraints and unchanged totals.

### F02 · Reconcile SOW scope models and database migrations

**Start in** `models/sow_adjustment.py` around `SowLineRecord`, `AfeSowServiceScopeRate` and `AfeSowServiceScopeDays`, the `d7e3a91c4f60` migration, subsequent revisions and SOW service constructors.

1. Compare actual columns, constraints, indexes and inserts on Alembic-built databases with mapped metadata for `afe_sow_service_scope_rates` and `afe_sow_service_scope_days`. Record whether the mismatch predates the drilling change.
2. Determine whether the parent service line owns the before/after side and pair. If children inherit that identity logically, map them through the correct base and parent relationship. If a child needs independent pairing, add typed nullable columns, backfill from proven parent/source data, validate ownership and constrain after reconciliation. Never invent blanket after values or random pairings.
3. Check adjacent SOW line variants, cloning, save, reopen, before/after comparison, approval, void, print and restore. Model-generated test tables alone conceal migration drift.

**Prove** Select, insert and round-trip both child collections on fresh and migrated schemas on PostgreSQL 18.6 and SQLite with before/after rates and quantities. Show correct side, pair, unit and aggregate after approval and void, plus zero unresolved schema differences in affected tables.

### F03 · Make permanent wellbore identity enforceable

**Start in** `api/rig_well.py::save_well_configuration`, `services/drilling_paths.py::reconcile_section_instances`, `models/{rig_well,drilling_path}.py`, request schemas and `components/WellConfigurationDialog.tsx`.

1. Resolve the full incoming grid before deleting or rebuilding editable rows. Validate all IDs against the locked well, organization, scope, path, occurrence, status and expected revision. Reject duplicate supplied identities, foreign IDs, undocumented moves and conflicting master changes. An unknown supplied ID is an error. Only an explicit new row may mint a new occurrence.
2. Remove silent reassignment such as `instance.path_id = row.path_id` during ordinary save. Reorder, phase edits and revised depth keep the original occurrence. Preserve used sections on cancellation or replacement with reviewable history. Reserve new WB numbers atomically. Duplicate ID in an active grid must fail even on simultaneous requests. Allow historical versions of the same occurrence.
3. Normalize each endpoint before per-path comparisons. Reject inverted or unexplained overlapping intervals, duplicate phases within an occurrence and duplicate occurrence rows. Keep justified same-size sections on one path and equal MD intervals on distinct paths. Mark inheritance, enlargement and non-drilling work explicitly.
4. Match legacy input without IDs only when one unambiguous mapping exists. Refuse old full saves that could flatten multiple paths. If historical records already conflict, freeze affected changes and provide a reviewed mapping preview with source IDs.

**Prove** Reuse a PH occurrence on MH and twice on PH. Both saves fail atomically with row errors. Reload and compare tree, rates, plan and history to the prior state. Reorder two legal same-size occurrences and verify identities survive. Race two creates and test stale clients.

### F04 · Retain every occurrence through approved cost baselines

**Start in** `services/daily_cost.py` near `section_snapshots` and `_derive_entry_path`, `models/daily_cost.py` baseline uniqueness, AFE, SOW and corresponding client selectors.

1. Replace the dictionary keyed only by `hole_section_id` and the equivalent database uniqueness rule. Use the permanent occurrence within baseline/revision. Include phase occurrence, charge basis and other pricing dimensions where applicable. Keep a separate completion identity without requiring a drilling WB.
2. Update rate lookup, planned days, phase matching, snapshots, copy/import, templates, calculations, frontend keys, summaries, search and print together. Persist resolved path and WB references on the source lines. Do not infer paths from equal depths or the last matching size.
3. Detect collapsed historical baselines by comparing original approved source rows with frozen rows. Show a discrepancy list. Use a reviewed supplementary link or version for corrections where evidence exists. Keep issued rates and amounts intact. Withhold affected certified breakdowns when the missing attribution cannot be reconstructed.

**Prove** Configure PH 0–1,000 and MH 0–3,000 using one master size, distinct rates and phases. Approve and open Daily Cost. Two frozen rows survive reload and export. Add same-size ST under a later authority and verify three individually selectable occurrences with untouched PH/MH snapshots.

### F05 · Price the selected item on the correct date

**Start in** `services/daily_cost.py::resolve_catalogue_rate`, line update logic near lines 2302–2350, item snapshots, reference options and Daily Cost editors.

1. Load the existing persisted line from the authorized sheet. Compare the saved item kind and stable ID, scope, contractual context, price basis, date, UOM, provider, version and currency with the requested use. A line ID alone cannot authorize price reuse. An unchanged saved item retains its locked price. A quantity-only edit recomputes the extension.
2. On substitution or a relevant context change, discard incompatible price, allowance match, FX and override references for the proposed edit. Resolve the new use server-side with F17–F18 and show a before/after preview. Confirm a material repricing through normal edit or amendment controls. Keep the historical version.
3. Check original catalogue locks, supplemental versions, approved financial terms and master histories against the cost date. A future snapshot cannot block a valid earlier evidenced price or be applied retrospectively. If no valid price exists, retain pending usage. Preserve existing saved lines during all new-use checks.

**Prove** Save 8 bags of A at $12.50 = $100. Edit that row to B at $30 = $240, identical to a fresh B. Verify the $140 change once, including budget and export. On 10 October a 1 November $22 rate is ineligible. Test older valid, absent, undated and same-day versions, deleted items and reused codes.

### F06 · Convert raw units once, including partial edits

**Start in** `core/units.py`, `services/drilling_meterage.py::record_interval` and `correct_interval`, `domain/entry_statistics.py`, `frontend/src/lib/units.ts` and the source inventory in §2.

1. Store the original decimal endpoint and original unit separately from canonical metre values. Preserve per-endpoint input where units differ. Record datum, quantity type, conversion version and source precision. Reject ambiguous unit and datum combinations with a review message. Do not store converted metres in an input field tagged ft.
2. Normalize raw feet by exact decimal multiplication by 0.3048. Pass normalized metres through once. For corrections retain untouched endpoints with original unit and value. Treat omitted or null fields explicitly. Preserve zero. A display toggle never relabels or mutates a saved value.
3. Calculate range differences, unions, fees, totals and variances before display rounding. Keep sufficient storage precision through every intermediate. Show metres at the project display precision. Preserve MD/TVD distinction, equipment inches and commercial denominators. Check ROP and gradients dimensionally.
4. Use issued historical values for prior documents. Show a separate precise projection only when raw input provenance supports it. Preserve normalized-only values. Flag unknown or suspect rows, including previously double-converted inputs, for reviewed correction. Do not reverse-engineer original feet from an uncertain number.

**Prove** A verified 100–1,000 ft interval is 274.320 m. Correct only the end to 1,100 ft and approve. The result must be 304.800 m, never 325.989696 m. Test start-only, zero, mixed units, toggles, ten adjacent feet = 3.048 m, and 1,000 ft at $2/ft = $2,000 everywhere.

### F07 · Keep approved measurement evidence effective until replacement

**Start in** `services/drilling_meterage.py::correct_interval`, `set_interval_verification`, `_verified_intervals`, interval schemas and event history.

1. Model the original and proposed replacement as separate records with a stable chain, reason, evidence, submitter, effective time and decision history. While pending, the proposal has no effect on certified metres. Do not reject the verified original on submission.
2. On approval lock the effective predecessor, check authority, expected version and concurrent proposals. In one transaction activate the replacement, supersede the predecessor and recompute affected interval unions, period and occurrence aggregates. Preserve historical as-of queries. Reject stale competitors and repeated incompatible decisions.
3. Rejection or withdrawal closes only the proposal. A later correction targets the current approved version. Preserve audit identity of the original verifier. Inventory old chains where rejected proposals already suppressed prior evidence. Route ambiguous chains to review.

**Prove** In separate runs retain 274.320 m while pending, after rejection and after withdrawal. An approved replacement switches once to 304.800 m. Old reports still show 274.320 m. Test a second correction, duplicate retry and two competing approvals on separate PostgreSQL 18.6 sessions.

### F08 · Fix empty ranges, trips and overlap handling

**Start in** `services/drilling_meterage.py::union_length`, `subtract_ranges`, `outside_ranges` and all work-kind callers.

1. Validate incoming intervals. Reject inverted ranges and invalid new-hole claims. Permit legitimate stationary events. Normalize and filter eligible positive-length ranges before accessing the first element. Empty or all-degenerate eligible sets have length zero. Apply this to each planned, actual, inherited, enlargement and other-work bucket.
2. Merge intersecting or adjoining ranges on the correct path. Preserve source events and distinguish the current bit position from drilled length. A repeated interval, trip, reaming, survey or cost line cannot create new metres. Keep an unknown baseline distinct from zero work.

**Prove** Verify 0–100, 90–150, duplicate 90–150, and trip 120–120. All reads return 150 m and no exception. Correct one duplicate to 145 and retain 150 until both are approved at 145. Verify all-empty input, repeated trips, nested ranges and randomized union invariants.

### F09 · Require actual authority for a late MH

**Start in** `services/drilling_paths.py::create_path`, `api/drilling_paths.py`, plan adjustment transitions, copied configurations and import commands.

1. Use the approved engineering revision as authority. Resolve a real adjustment, matching organization, drilling scope, well, approved status, effective date, current base version and explicit MH content. Check permission and lifecycle state. A nonempty reference alone is insufficient.
2. Centralize activation in the adjustment approval transaction or its idempotent authorized application. Protect against direct generic creation, stale import and replay. Draft MH proposals may reserve an identity, but must remain distinct from active scope. Ensure at most one authorized MH under the current programme rules.
3. Keep original MH-only creation and PH+MH initial planning working without a fictitious adjustment. Keep financial authority separate.

**Prove** Submit `plan_adjustment_id="no-approved-plan"`, missing, pending, rejected, withdrawn, voided, unrelated and superseded IDs. None activates MH or modifies PH. A matching approved change activates once, including concurrent retries. Verify no automatic AFE allowance.

### F10 · Protect legacy wells, switches and historical evidence

**Start in** the drilling migration, `services/drilling_paths.py::ensure_default_paths`, `api/rig_well.py`, reporting readers, rollout routes and `services/backup.py`.

1. Support a dry run with per-workspace source ID, prior revision, proposed target, evidence, confidence, exception and mapping batch. Ordinary confirmed drilling gets one default MH and one WB per proven configured occurrence. PH-only, undecided, ST-like, suffix-based and ambiguous histories require evidence or review. No blanket MH from the existence of sections. Completion, deleted, purged and closed scopes retain their exact lifecycle.
2. Populate historical original ranges only from the first proven authorized source. Missing is unknown. Preserve issued measurements, documents, rates, days, event dates, IDs, deleted records and open drafts. Avoid bulk repricing. Propose reviewed repairs for existing blind MH assignments, missing occurrence links or collapsed charges. Never erase original evidence.
3. Implement separate organization-level preview, enhanced writes and reporting controls. Check every configuration save, adjustment, bulk operation, import, API, interval, finance action and report path. With writes off an explicit enhanced request must fail clearly and ordinary authorized legacy use must keep working. No silent PH-to-MH fallback. With reporting off preserve legacy outputs. Authorized compatibility reads must still expose saved multi-path details safely.
4. Protect enhanced wells from destructive old-client saves after flags are disabled. Keep late-item support for eligible conventional wells independent of multi-path activation. Keep scope rollback, final review, re-add, retention, backup and restore consistent across path data and both scopes.

**Prove** Run the four write/report flag combinations and permitted preview separately in two workspaces. Verify PH creation is refused with writes off, conventional records remain usable, closed history stays closed, repeated mapping yields zero duplicate identities and a legacy reader cannot flatten a multi-path record.

## 4. Complete the engineering and financial workflows

### F11 · Add MH while PH remains active

**Start in** Wells, Configuration, Plan Adjustments, `components/{WellConfigurationDialog,PlanAdjustmentDialog}.tsx`, `api/rig_well.py` and `services/sow_adjustment.py`.

1. Offer three initial choices. MH alone is the conventional default. PH alone creates no dummy MH row, target, days, WB or budget. PH+MH captures explicit ownership on each row. ST is absent from preplanning. Completion has only the existing complete-section workflow.
2. Provide **Add Main Hole** from Wells, Configuration and Plan Adjustments when eligible. All invoke one command. Create a working revision from the effective scope, preserving PH identity, phases, rig, policies, status, original spud, completed days, actuals and existing commercial history. Do not send the active well back to Draft.
3. Let users enter sections, phases, work type, targets, units, dates, planned days, policy and justification. Show original, active and proposed changes by path and occurrence. Warn about affected draft estimates and funded scopes only where authorized. Keep logging PH while the proposal is open.
4. Submit, reject, withdraw, revise and approve with F09. If an intervening close changed actuals refresh the impact view. If the underlying revision changed, require a reviewed rebase. On approval expose new scope once and link to independent commercial review. A planned row is not a drilled WB.

**Prove** Use the real UI to submit a PH-only AFE and record PH work. Propose MH, close another PH day, approve MH and continue. Repeat rejection, withdrawal, concurrent update and retry. Check no rollback-to-Draft call, no lost inputs, no phantom PH on MH-only wells and no premature MH count.

### F12 · Initiate a sidetrack from verified field history

**Start in** `services/drilling_paths.py::initiate_sidetrack`, path origin and occurrence events, Wells path tree and field decisions.

1. Only the explicit **Initiate Sidetrack** command may originate an ST. Refuse advance creation through plan templates, imports, generic path commands, estimates, copies, SOW and bulk actions. The server stamps unplanned field origin permanently. A stuck pipe, kick or incident alone neither creates an ST nor determines NPT.
2. Resolve verified drilling available for the parent at the actual decision instant. Require a valid decision time, reason, evidence, parent well/path, incident location, kick-off MD, datum, units and containing parent occurrence. Validate against actual eligible interval coverage as of that time. Min/max depth and later progress are insufficient. Require explicit section selection on a boundary. Treat any authorized provisional incident separately from confirmed geometry.
3. Capture incident section and depth independently from tie-in section and depth, optional TVD, proposed target, policy, remarks and parent disposition. Prevent self-links, cycles, impossible lineage, cross-well links and incompatible datum. Model siblings and nested ST independently of execution order.
4. Save field decision, immutable origin, pending recovery plan, applicable section identities and audit together. Support keep open, suspend, abandon and complete for the parent under existing rules. Preserve actual work, original spud and chronology even if the proposed recovery or funding is rejected. Urgent work may be documented provisionally where permitted. Withhold unsupported geometry, certified attribution and unauthorized postings.

**Prove** Parent verified on 1 June for 0–100 m and 200–300 m. Block confirmed kick-off at 150 m and a 1 May decision at 60 m. Test valid selection at 60 m in June, ambiguous boundary, incident at 3,100 m with kick-off at 2,600 m on a different section, nested and simultaneous ST requests.

### F13 · Use authorized plans and physical interval arithmetic

**Start in** `services/drilling_paths.py::reconcile_section_instances`, `services/drilling_meterage.py::_planned_ranges_by_path`, `_original_planned_by_path`, `meterage_rollup` and approval history.

1. Identify the existing transition that makes a technical plan authoritative. Record that transition with actor, version, effective time and immutable ranges. Draft saves can reserve identities only. Derive original, first authorized per path, current approved and pending from real version history. Expose pending full proposal and signed delta separately. Do not hardcode pending to zero or copy the original into every first target.
2. Late MH and ST contribute zero to the original well target. Retain each first approved target once authorized. Carry unchanged intervals forward. Cancel unexecuted scope exactly once. Do not replace the plan with actual depth. Keep prior approved snapshots reproducible after void, retroactive approval or reporting cut-off.
3. For each physical path, take the union of eligible approved new-hole ranges P and verified actual new-hole ranges D. Clip inherited portions at the tie-in. Exclude pure enlargement, reaming and repeat work. Distinct branches cutting new formation may share numeric depths. Keep verified advances later abandoned. Show each path, then sum lengths across paths.
4. Planned = length(P). Actual = length(D). Remaining = length(P minus D). Outside = length(D minus P). Variances are actual minus each approved target. Show both remaining and outside even when they offset. Show undefined percentages as unavailable. Report last reading, deepest reached, approved target, final achieved path MD and TVD separately.
5. Credit overlap only once to the first eligible physical advance. Split across WAT period boundaries using measured evidence. If unresolved, report the missing split and withhold affected certification. Keep cumulative totals distinct from work-in-period in payloads and labels. A query for a year with no activity must show zero period work. Preserve legacy as-issued views.

**Prove** Save draft 1,000, edit to 900, approve 900. Original = 900 m. A pending 950 proposal leaves 900 approved with +50 pending. Execute the worked examples in §8. Test later void, rejected ST target, annual cut-off with and without measured split, and a first authorization after an earlier draft.

### F14 · Make Plan Adjustments and SOW occurrence-aware

**Start in** `models/sow_adjustment.py`, `services/sow_adjustment.py::_validate_plan_grid`, `api/sow_adjustment.py`, Plan and SOW dialogs, previews, histories and exports.

1. Reuse the same per-path grid validation as Configuration. Replace a single global previous-depth check with independent path ordering. Include path, occurrence, phase, stable pair, work kind, source plan revision, raw input and canonical units on applicable before/after rows. Distinguish replacement, addition, cancellation, extension, suspension and reactivation.
2. Show signed deltas for days, metres, applicable phases, rate coverage and authorized financial impacts. Use only effective phase quantities once. Preserve actual work already performed. Detect conflicting proposals. Prevent empty unlinked adjustments from activating scope.
3. Engineering approval changes the authorized technical plan only. Financial approval publishes an effective-dated SOW authority for precisely linked costs. Rebase eligible future use. Rejection, withdrawal and void preserve earlier approvals, original estimates, submitted sheets and amendment history. For dependent approvals show impact and require resolution before reversal.
4. Display the approved technical plan, priced version and open differences to authorized users. Support a documented no-cost-impact outcome if existing commercial terms truly cover the change. A plan change alone cannot create financial authority.

**Prove** A PH ending at 1,000 m and MH beginning at 0 m validate on separate paths. Starting from 30 days, approve +7 and separately +7 with 3 unexecuted days cancelled. Get 37 and 34, never both adjustments twice. Exercise before/after pairing after reorder, stale approval, rejection and void.

### F15 · Connect AFE coverage, estimation and revision funding

**Start in** `AfePathAssignment`, `models/afe.py`, `services/afe.py`, estimate calculators, AFE Management, Estimate, Overview, Register, scope assignment, bulk editors and print.

1. Implement actual create, view, change, review and effective resolution of assignment records. Bind workspace, well, scope, path, optional occurrence/phase, covered source, effective window, plan revision and financial authority. Keep conventional coverage available. Reject ambiguous overlaps, cross-well links and mismatched service/phase ownership.
2. Support shared AFE, separate AFEs and an additional ST AFE. Track original funding, true increment and replacement with explicit predecessor and coverage. Detect circular, duplicate or overlapping replacements. Compute active allowances once. Multiple financial references never multiply physical plan days or metres.
3. Pin each estimate to its technical revision, rates, units, policies, currencies and quantities. Show a change comparison by occurrence with added, removed, altered and unchanged items. For drafts, rebase only after preview and confirmation. Recompute derived quantities, charges, existing taxes/uplifts and FX once. Preserve fixed/manual amounts and request review where the basis changed.
4. Submitted, approved and issued estimates remain immutable. Direct differences to an authorized revision, SOW, supplementary or replacement AFE, or documented existing coverage. Display original and effective budget, estimates awaiting decision, as-booked actuals, current attribution and balances separately. Resolve SOW rates by effective date for new charges. Prevent stale open tabs from posting under an invalid version.

**Prove** Run all three AFE mappings, with and without existing sheets. $8m plus a $1.5m supplement and a separate $9.5m replacement scenario each yield $9.5m. Change a service from $100/day to $120/day on D. Existing lines stay locked. Only new eligible use from D takes $120 while the authority is active.

### F16 · Deliver editable path worksheets on one daily header

**Start in** `DailyCostPathWorksheet`, `api/daily_cost.py`, `services/daily_cost.py`, `frontend/src/lib/dailyCost.ts`, Daily Cost Management, Sheet, dialogs, analysis and print.

1. Preserve the existing organization/well/date/AFE uniqueness and submission authority. Add child worksheets by path and an explicit common area. Create or reopen a worksheet safely on retry. Persist worksheet and occurrence ownership on each applicable line. A header-level path filter alone cannot represent a mixed day.
2. Provide an All Paths view and separately editable PH, MH, ST and common tabs. Show path/WB code, phase, effective coverage, item identity, rate origin, planned and actual values. Block ambiguous selection and preserve draft lines when navigating. Permit independent AFEs on the same date within existing rules.
3. Recalculate each line once, total worksheets once, and validate aggregate header submission, amendment, reversal and reopen. Keep common and unassigned residuals visible. Use consistent filtering across register, dashboard, print and file exports. Preserve the one-path workflow without forcing redundant inputs.
4. Reconcile physical time independently of billed durations. Parallel eligible service charges may coexist. Never multiply a day by the number of worksheets, vendors or AFEs.

**Prove** On the same date and same AFE create PH and MH charges using the same hole size, plus a common charge. Reload, edit only MH, submit, amend and print. Verify one header, distinct child rows, no PH mutation and matching grand totals. Repeat with a separate ST AFE and simultaneous edits.

### F17 · Make late catalogue items usable in every entry method

**Start in** master/reference APIs, supplemental price snapshots, `DailyCostSheet.tsx` near template and costing-set filtering, single, advanced and bulk dialogs and import services.

1. Separate active discovery, pricing, budget coverage and activity classification. Refresh candidates on picker open or explicit refresh while retaining unsaved input. Join active authorized masters with saved historical references. Never filter out a valid active item merely because its original frozen price is missing. Keep inactive items readable on old lines.
2. Share one server resolver across preview and commit. Return stable kind/ID, UOM, scope, vendor, price origin, effective version, FX, budget match, reason and allowed actions. For a new use follow the table below. Keep an unchanged line's saved price. New copies use the destination date and authority.
3. Capture the first committed supplemental price outside the original lock. Key by applicable workspace, well, kind, item, pricing basis and version/contract context. Preserve original lock identity, count and timestamp. Subsequent applicable usage retains the locked price until an authorized prospective change. A generic master edit alone cannot reprice it. Keep separate dated versions for evidenced backdating.
4. Revalidate the read-only quote on save. Reject a stale quote with refreshed comparison and retained inputs. Lock deterministically and commit supplemental snapshot, line, match, totals and audit atomically. A failed save leaves no orphan. Store provenance including original quantity, unit/final cost, currency, FX source, source revision, effective window, capture time, actor, reason and line ID.
5. Apply to mud chemicals, cement additives, eligible fuel consumables, bits, tangibles and services in both scopes. Exercise single, advanced, multi-select, bulk paste, CSV/XLSX preview and commit, sets, templates, prior-day copy, duplicate, saved edit, amendment and API. Explain every skipped row. Support after submission, under review, after approval before first sheet, after lock and with a second AFE.

| New-use decision | Price action | Coverage action |
|---|---|---|
| Applicable approved contractual term | Resolve exact item/service, provider, component, basis, occurrence, phase and date first. | Link only its authorized scope. |
| Applicable original lock or supplement | Use eligible compatible locked version. Check effective date on both. | A category envelope can cover a new chemical. An allowance is never a unit rate. |
| Missing eligible lock | Resolve evidenced master revision as of cost date, break same-day ties by valid revision, apply final cost or uplift once. | Capture eligible supplemental price on successful save. Do not create budget. |
| Documented permitted override | Retain captured source price, override, authority and reason for this line only. | Keep override and outside-allowance reasons independent. |
| Unsupported UOM, FX, rate, authority or undated evidence | Retain pending usage and request review. Never assume zero or 1:1 FX. Document genuine free supply separately. | Exclude unresolved values from posted totals. Prevent misleading final submission. |

**Prove** In a tab opened before the new chemical existed, price 8 × $12.50 = $100 without restarting, overriding or resetting AFE. A $1,000 category has $900 left. Without coverage show one $100 exception. Test later $15 edit, two-session first use, stale quote, failed save and retry across every entry method.

### F18 · Permit legitimate services during Planned work

**Start in** `services/daily_cost.py` service matching near line 2025, service editors, pricing validation, approval and exception reports.

1. Remove the dependency between a missing AFE tariff and mandatory UPA/NPT classification. Preserve the user's actual activity. Do not route genuine new items through Other Expenses.
2. Resolve eligible third-party and in-house providers, service components, charge categories, basis, quantities, contract dates and applicable rates. If no matching estimated rate exists, allow an independently documented valid contract or authorized justified manual rate under current controls. Do not borrow a different provider or section tariff.
3. Retain unpriced or unauthorized evidence for review without posted amounts. Maintain all existing locks, permissions and separation of duties. An eligible actual outside allowance remains visible and is not itself an increase to funding. A later SOW may change current coverage without hiding the as-booked exception.

**Prove** Enter an unestimated service during Planned, UPA and NPT separately. All three retain their original classification. Verify vendor, charge, amount and exception. Test missing provider, missing price, unauthorized override, closed period and later SOW coverage without duplicate expenditure.

### F19 · Reconcile common costs and consolidated expenditure

**Start in** worksheet allocations, funding and actual aggregation, Cost Intelligence, report sources and exported totals.

1. Preserve a single source posting with attribution children. Validate allocations against the source currency, sign and amount. Use deterministic rounding at stored currency precision and a visible common residual. For consolidated totals count the source once. For attributed totals show distributed amounts plus residual. Avoid joining both parent and children as spend.
2. Preserve allocation versions, credits, transfers, amendments and reversals. Aggregate by source before joining path, occurrence, funding and period. Never deduplicate by equal dollar amount. Keep incident/LIH subsets labelled as included. Separate currencies until an approved conversion is available.
3. Expose original, effective, pending, actual, exception, balance and as-booked versus current attribution with drill-through. Filter by well, path, WB, AFE, date, currency, policy and rig. Recompute ratios from the selected population. Separate completion cost from drilling and include each once in lifecycle cost.

**Prove** Split $300,000 at 20/60/20 into $60,000, $180,000 and $60,000. Test partially allocated, repeating decimals, negative credit, retry, concurrent allocation, transfer, reversal and two equal genuine charges. Reconcile the examples in §8 to register, print and export.

## 5. Operations, related registers and management

### F20 · Keep one chronological Operations history

**Start in** `models/operations.py`, `api/operations.py`, `services/operations/{scope,reports,plans,bulk_assign,summary,elapsed,analytics,register}.py`, `domain/operations/accounting.py` and `pages/operations/`.

1. Preserve one report and one daily metric per existing organization/well/scope/WAT date key. Attribute activity blocks, programme items, measurements, revisions, imports and source links to path and WB where applicable. Support common nonsection work explicitly.
2. Update quick entry, detail, bulk assignment, split/merge, coding, sequence matching, rollover, skips, overruns, approval, print and bundles. Split at the actual handover with lineage. Do not merge unlike paths or consume the same allowance twice. A revised technical configuration requires deliberate programme adoption.
3. Show All Paths by default with PH/MH/ST, section, scope, period and draft filters. Preserve existing audience and draft behavior. Keep report number, revisions, reopen controls, close, actual spud and milestones. Display the incident and path history in sequence. Emergency field work remains visible regardless of commercial readiness.
4. Keep separate Operations and Costing approvals and time engines. No DDR-to-cost posting, imported cost-based NPT classification or cost-to-DDR dependency. A shared technical fact must carry its own authority and evidence.

**Prove** Perform a same-day MH-to-ST handover, revise and reopen a report, then print filtered and whole-well histories. Verify one report, one daily metric, one timeline, unchanged spud and zero writes to costing. Repeat a cost amendment and show unchanged Operations facts.

### F21 · Enforce hours and day fractions across all paths

1. Sum exact elapsed minutes across the physical drilling date before division. Use minutes / 1,440 or decimal hours / 24. Split at WAT midnight. Preserve partial days. Reject overlapping elapsed intervals and totals exceeding 24 hours with actionable row errors. Never redistribute, cap or scale the entered time.
2. Preserve the existing Planned/UPA/NPT classification and PT/UPA/NPT allocation dimensions. Slow Progress (SP) is a subset under the existing rules. Do not add it to elapsed time. Multiple billable services do not create elapsed hours. Keep independent scope histories and flag overlaps on consolidation.
3. Use the same time contract in the independent module calculators, rollups, dashboards, reports, exports and assistant evidence. Aggregate unrounded amounts first. Show a consistent total despite display rounding. Validate save, import, bulk split, reopen and two simultaneous edits against the combined day.

**Prove** MH 6 NPT + 4 UPA and ST 6 UPA + 8 Planned yields MH 10/24, ST 14/24, Planned 8/24, UPA 10/24, NPT 6/24 and exactly one day. Reject 10 Planned + 11 UPA + 4 NPT as one hour over. Six elapsed hours with two SP hours remain 0.25 day.

### F22 · Keep Mud, LIH, fuel, invoices and reconciliation in balance

**Start in** models, services, APIs and client registers for `mud_cost`, `lih_cost`, `fuel_cost`, `invoice_processing`, `invoice_management` and `cost_reconciliation`.

1. Record path and occurrence attribution at the correct transaction or allocation level. Preserve the working stock, rig, supplier, delivery, charge, invoice and payment identities. Do not recreate accounting postings merely to split a path. Use F19 for common charges.
2. Mud opening + receipts ± transfers/adjustments − consumption = closing under existing stock policy. Carry stock across PH/MH/ST without a second receipt. Preserve the applicable section occurrence, unit, rate and prior-day quantities. Separate mud consumption and the actual cost source to prevent a duplicate expense.
3. Link LIH incident to affected path and source actual once. Separate incident and kick-off references. Preserve rig-based fuel continuity across a well or rig handover and use existing allocation controls. Preserve invoice line totals through split allocation, credit, payment, reversal and reconciliation. Keep existing IDVS/approval boundaries.
4. Maintain current assignment restrictions when Mud or other dependencies exist. A handover is a dated change with dependency review. Do not bypass a guard or transfer earlier records to make a change succeed. Surface unresolved balances for review.

**Prove** Split a day with opening stock 100, receipts 40 and PH/MH/ST use 10/20/5. Closing is 105. Reconcile physical movements, fuel carry-forward, one LIH actual, allocation of one invoice to two paths, a credit and reversal to source-level totals. No extra spend from invoice matching.

### F23 · Preserve rig, block, policy and lifecycle history

**Start in** `WellRigAssignment`, `WellPathPolicyHistory`, `services/well_lifecycle.py`, Rig & Well Overview, Rigs, Blocks, Wells, Deleted Entries, scoped sub-activities, configuration and casing-policy screens.

1. Implement effective-dated assignment and policy create/read/change operations, conflict checks, history and preview. Resolve the rig and block applicable to the event. Preserve previous associations in reports. Make inherited well/scope policy and explicit path override visible with effective version, actor and reason. A policy change cannot reclassify previously issued work.
2. Enforce workspace, eligible rig, dependency and non-overlap rules. Handle handovers, suspension, resume and completion independently. Separately preserve operational completion, rig release, commercial close and review. Protect soft delete, restore, retention and authorized purge dependency guards, including backup and audit history.
3. Expand one physical well row into paths, WB codes, parent tree, phases, plans, actuals, incidents and status. Provide permission-aware actions and history links. Preserve one distinct well count across multiple rigs. Count separate activity cohorts correctly for each rig and block.

**Prove** Change rigs with earlier Mud history, apply an ST policy override, change scope to completion and test restore/re-add. Earlier filters retain the original rig, block and policy, later work uses the correct versions, and drilling counts never increase from a completion row.

### F24 · Complete surveys, imports and branch diagrams

**Start in** `services/operations/{openwells,extraction,survey_import,plan_surveys,well_path,documents}.py`, trajectory domain functions, programme and visual components.

1. Scope actual and planned station identities by well, drilling path, run, reference and version. Include source station and evidence. Deduplicate cumulative imports only within the correct run. Verify unit, datum and origin before accepting data. Preserve separate stations at equal MD on different paths.
2. Preview source Wellbore Name, spreadsheet suffix, filename, date, confidence, well, path, occurrence and reference. Treat names as hints. Require explicit resolution for conflicts. Prevent importing a future or unverified ST as an approved plan. Preserve original documents and reviewed mapping history.
3. Build each branch from its verified parent tie-in with existing trajectory calculations. Draw the inherited segment once and each branch independently. Keep surveys, casing seats, liners, bit position, plan overlays, dogleg calculations, labels, tables, snapshots and exports on the right path. For missing tie-in evidence show an unresolved state without fabricating geometry.

**Prove** Import equal MD stations on PH and ST, repeat import, then test a wrong well, mixed units, unknown datum, ambiguous reference and missing tie-in. Compare diagram, underlying coordinates, planned versus actual versions, attached evidence and PDF after restore.

### F25 · Deliver auditable annual and commercial reporting

**Start in** Rig & Well dashboards, `services/{business_dashboard,casing_policy_report,cost_intelligence,assistant}.py`, usage reports, Operations summaries, reporting engine, database browser, templates, print and exports.

1. Provide searchable wellbore and ST registers with parent/incident, date, status, policy, rig, block, source and drill-through. Capture actual start/finish, verification, suspension, abandonment and correction events under authorized transitions. A plan reserves identity. Only verified qualifying physical drilling starts count a WB. Keep missing evidence visible and outside certified counts.
2. Publish activity-year and drilling-completion cohort views. Count physical wells spudded, worked and drilling-completed separately. Count PH/MH/ST starts, distinct wells with ST, WB starts, completions and abandonments by their own qualifying event dates. Include a started WB later abandoned. Exclude plan-only, cancelled-before-start, completion, inherited, duplicate, trip and pure reaming records. Report completion operations separately.
3. Show ST incidence using a declared common cohort, reason, incident cost, original/revised/actual/remaining metres and days, productive and unplanned breakdown, cost per qualified metre or WB, and path/AFE/well totals. Ratios with zero or unknown denominators are unavailable. Keep period and lifetime distinct. Aggregate separately by currency until approved FX exists.
4. Provide reviewed reversible grouping of historical PH/MH/ST-labelled wells without moving original records or AFEs. Preserve original report numbers and users' access boundaries. Preview overlapping reports and potential repeated invoices, resolve by evidence and mark affected consolidated views uncertified until resolved. Restore the prior mapping view through a versioned reversal.
5. Use the same permissions, filter population, as-of time, source versions and measures across charts, registers, assistant answers, CSV/XLSX, PDF and print. Recompute distinct totals at each grouping level. Do not include amounts in an unauthorized response, export, cached search or tooltip.

**Prove** WELL-101 with PH, four MH occurrences and one ST yields one physical well, three paths, six WB starts, five completed and one abandoned when executed accordingly. Test three wells with 6 + 4 + 7 starts = 17 WBs, a December/January crossing, a completion-only scope, multiple rigs and a reversible historical grouping.

## 6. Screen and API completion contract

Apply this checklist to F01–F25 wherever relevant. Verify the full interaction in the existing UI and the underlying API. A new table or an isolated backend demonstration cannot satisfy a user action.

| Surface | What a user must be able to do | Failure or recovery behavior |
|---|---|---|
| Rigs, Blocks, Wells, Overview | Expand one well, see current and historical assignments, start PH-only or direct MH, initiate actual ST, view parent and WB history. | Preserve restrictions on inactive scopes. Show missing evidence and permission-safe alternatives. |
| Configuration and Plan Adjustments | Select path and occurrence after initial save. Add MH without reopening PH. Preview phases, targets, authorized and pending deltas. | Identify the exact row and incompatible version. Retain typed work on conflict. |
| Engineering measurements | Enter source units and datum, verify advances, correct a single bound, reject or withdraw, inspect as-issued totals. | Display pending effects separately. Unknown baselines remain unknown. |
| AFE Management, Estimate and SOW | Assign authority, compare current and priced scope, rebase drafts, approve a financial change, print versions. | Protected submissions remain intact. Show unpriced scope and stale approvals. |
| Daily Cost, costing sets and amendments | Switch path worksheets, find a new master without restart, check preview, common allocation, authorization, amount and balance. | Explain skips before commit. No loss of lines on refresh, stale quotes or duplicate submission. |
| Operations and surveys | Enter/split activity, retain chronology, select path/run, review ambiguity, inspect diagrams and evidence. | Reject invalid duration and unmapped geometry with a repair path. Keep emergency history. |
| Related registers and management | Navigate from KPI to original source, reconcile residuals, review historic groupings and export selected results. | Preserve role restrictions, visible exceptions and uncertainty indicators. |

Use the repository's existing versioned routes and DTO conventions. Carry expected revision, stable source IDs, effective date and request key on applicable commands. Return canonical values and meaningful errors for invalid data, stale versions, illegal transitions and forbidden changes. Preserve old responses when safe. Update client types, route inventory, API compatibility checks, navigation, help and release notes together.

Respect design tokens, light/dark themes, responsive layout, keyboard access, table pagination 20/50/100, quick and advanced filters, WAT date ranges, stable deep links, unsaved changes, workspace default currency, authorized bulk actions, row errors and existing audit conventions. Preview CSV/XLSX inputs with row-level outcomes. Verify PDF, CSV, XLSX and print on filtered and complete views. Apply existing role checks to every newly exposed action. Retain each existing module's lifecycle, reporting and draft conventions.

## 7. Verification and release work

### F26 · Turn the original acceptance plan into executable tests

1. Create a row for every ID in the working register before editing. Break multi-part cases into named subtests. Record every input variant and expected outcome. Use synthetic authorized fixtures, deterministic time and reproducible setup. Keep all existing passing assertions or document a justified correction to a defective expectation.
2. Fix the SQLite fixture lifecycle. Inspect FK cycles and teardown order, isolate test databases and clean connections using the project patterns. Keep FK enforcement during business tests. Run the three focused modules together, individually and with the full suite.
3. Repair A05 duplicate master setup by creating one shared record or unique independent fixtures. A25 should assert the stable validation contract, rejected result and absence of side effects. Resolve A30/A32 `id` versus `instance_id` at the actual API boundary. Freeze time for cross-year cases without weakening future-date rejection. Fix A31 in product logic under F08.
4. Replace placeholder adjustment strings in positive MH tests with real approved revisions. Remove reliance on a helper reopening an active plan for the late-MH case. Retain these simulated shortcuts as negative tests. Test the actual UI/HTTP workflow in addition to service-level coverage. Test both date-separated and same-date worksheets.

**Prove** Produce a machine-readable list of all 46 unique scenario IDs and every named variant linked to executable tests, results, artifacts and the tested SHA. Verify that no affected case is skipped, expected to fail, silently deselected or only smoke-tested.

### F27 · Rehearse schema migrations on representative fixtures

Prepare fresh databases, populated pre-change databases at the previous schema, databases already at the reviewed revision, and restored archives. Use PostgreSQL 18.6 throughout, plus the existing SQLite regression suite. Include ordinary drilling, PH-only, ambiguous suffixes, same-size sections, separate AFEs, old rates, completion, deleted and restored scopes, drafts, documents, surveys, stock, permissions and two organizations. Use real Alembic creation and normal application reads and writes.

**Prove** Verify PostgreSQL 18.6, run Alembic, preview and apply mapping on fixtures, restart the test app and rerun. Demonstrate identical second-run source mappings, IDs and facts. Test interrupted migration and safe retry, schema metadata parity, SOW reads and writes, one head, FK integrity and no startup requirement for a blank database.

### F28 · Rehearse backup, restore and rollback

Inventory all new/changed tables, file references, historical versions, locks, supplemental rates, evidence, permissions, audit and mapping dependencies in backup, restore, retention and purge tooling. Restore a legacy archive and an enhanced archive into separate clean environments. Check attachment content hashes and role-specific reads. Test a failed restore without changing the original database.

Before enhanced writes, revert flags and verify legacy reads. After enhanced data exists, disable affected writes and retain a compatible reader. Use a verified forward repair. Never run an old writer over multi-path history, drop evidence, or auto-restore a live backup. Document operator decision points, last safe revision, recovery instructions, verification and restart sequence.

**Prove** Recover both archive generations on isolated PostgreSQL 18.6, run normal reads, historical exports and a new permitted transaction on each restored copy. Verify issued 3,281 ft result of 1,000.000 m where previously issued and exact 1,000.049 m where supported. Show unchanged saved prices, identities and evidence.

### F29 · Verify concurrent commands, permissions and usability

1. Use distinct PostgreSQL 18.6 test connections and transactions with synchronization barriers. Race path numbering, nested ST initiation, competing MH approvals, plan updates, WB edits, meterage corrections, first use of a supplemental price, worksheet saves, submissions, allocations and reversals. Include same key/same request and same key/different request. Inject failure after snapshot insertion and before commit.
2. Exercise permitted engineering, verifier, Operations, estimator, finance, approver and read-only roles plus a different workspace. Check direct API behavior and UI visibility for reads, writes, lookups, search, files, reports, restore, exports and assistant facts. Preserve separation of duties and existing access controls.
3. Run browser walkthroughs in both themes on desktop and a narrow layout with keyboard, draft protection, offline/error recovery where supported, unsaved navigation and stale clients. Measure query count and latency relative to the captured multi-year fixture baseline. Fix new unbounded queries and material regressions.

**Prove** Include PostgreSQL 18.6 overlapping transaction traces, responses and final persisted counts. Expect one permitted effect per intended operation or a clear retryable conflict, no orphan, deadlock leak or duplicated amount. Include role-by-action outcomes and browser artifacts tied to the candidate.

### F30 · Reconcile historical and new results before handover

Compare at stored precision by workspace, original well, scope, date, AFE, currency and source ID. Add reviewed mapping, path and occurrence dimensions where applicable. Present original and current facts side by side. Include row IDs missing or added, pre/post values, signed delta, reason, source approval, reviewer and disposition.

| Population | Compare before and after |
|---|---|
| Wells and plans | IDs, scope status, rig, block, policy, lifecycle dates, phases, days, raw units, original approvals, submitted revisions and tombstones |
| Execution and reports | Spud, completion and WB dates, exact minutes by classification and allocation, SP subset, revisions, audiences, intervals, sources, documents and surveys |
| Finance | Original, supplement, replacement, effective allowances, locks, quantities, service components, rates, FX, vendor, actuals, common residuals, reversals, exceptions and balances |
| Other ledgers | Mud, LIH, fuel, stock carry, allocations, invoice settlement and reconciliation source links |
| Outputs | API, registers, charts, filtered exports, print and issued snapshots. Normalize volatile metadata only. Keep separate conversion-only comparisons. |

**Prove** Deliver a source-level difference report and independent totals. Require zero unexplained differences and zero unauthorized historical changes. Offsetting errors at different wells or charges fail. Show unresolved mapping and missing evidence explicitly and hold affected certification.

## 8. Numerical controls and the end-to-end demonstration

Keep these fixtures independent so a passing grand total cannot conceal a failed intermediate step. Execute the complete A46 journey with the technical and small-dollar commercial fixtures together. Use real permissions, persisted transitions and the normal browser screens. Record the source IDs and ledger totals after every step.

### Engineering control for A30–A32

| Step | New-hole length counted | Check |
|---|---|---|
| PH originally planned and drilled 0–1,000 m | 1,000 m | Original freezes on approval. |
| MH enlarges 0–1,000 m and plans 1,000–3,000 m new | 2,000 m planned | Approved revised total now 3,000 m. Enlargement is separate. |
| MH reaches 2,600 m | 1,600 m actual | PH + MH new length = 2,600 m. |
| Field decision at 2,200 m, approve ST target 3,200 m and cancel 400 m unused MH | 1,000 m planned ST | Revised = 3,000 − 400 + 1,000 = 3,600 m. |
| ST reaches 3,150 m | 950 m actual ST | Actual = 3,550 m. Variance to revised = −50 m. Remaining = 50 m. Final ST MD = 3,150 m. |

Also test two distinct paths planned at 100 m each and drilled 120 and 70 m. Total planned = 200 m, actual = 190 m, variance = −10 m, remaining = 30 m and outside = 20 m. For a December–January interval with measured start 0 m, WAT midnight 40 m and end 100 m, allocate 40 m and 60 m. Remove the midnight observation and flag unresolved attribution. Never split by elapsed time.

### Commercial control for A46

| Stage | Effective funding | Actual | Balance |
|---|---:|---:|---:|
| Submit AFE-A with $1,000 including mud. Capture PH $200 under valid workflow and approve. | $1,000 | $200 | $800 |
| Approve MH technically. Propose +$400 SOW, still pending. | $1,000 | $200 | $800 |
| Approve SOW. Issue new chemical on MH for $100. | $1,400 | $300 | $1,100 |
| Approve ST recovery and separate supplemental AFE-B $600. Record ST service $150 and tangible $50. | $2,000 | $500 | $1,500 |

Preserve PH $200, MH $100 and ST $200. Verify AFE-A original $1,000, effective $1,400 and actual $300. Verify B $600 and $200. Close, export, reopen read-only and retry the last saved operation. No additional charge, approval, plan length or daily record may appear. Use a permission-limited role to confirm engineering history remains available without commercial amounts.

### Independent high-value reconciliation for A10

| Scope | Authorized | Actual | Balance |
|---|---:|---:|---:|
| AFE-001, PH $850,000 and MH $5,650,000 including $400,000 LIH | $7,000,000 | $6,500,000 | $500,000 |
| AFE-002, ST | $2,000,000 | $1,550,000 | $450,000 |
| Total drilling | $9,000,000 | $8,050,000 | $950,000 |

Add $1,200,000 completion expenditure. Lifecycle actual = $9,250,000. Do not add LIH again. Repeat in separate currencies with missing FX and verify that unsupported combined amounts are withheld.

## 9. Evidence, test commands and handover

### Working register

Copy `VERIFICATION.csv` to a tracked `evidence/results.csv` in this folder on the implementation branch. Keep the template unchanged. If using the companion workbook, export the populated rows with the same IDs and fields. One source of truth must be named. Never maintain two conflicting result sets.

1. Record the base SHA and candidate code SHA, database versions, schema, fixture version, environment, approver role, feature state and timestamp for every run. Link the raw run manifest rather than repeating it in every cell. Use the last tested code SHA plus a documented evidence-only diff if committing the run report afterward.
2. For each F, A and G row populate owner, test IDs or reproducible commands, actual result, artifact location and code SHA. Add blocker or follow-up details where relevant. Track all subcases in an attached manifest with individual inputs, expected, observed and outcome. A parent cannot pass if one mandatory variant is missing. Keep sanitized artifacts in the repository or an accessible durable CI run. Temporary files and local smoke scripts are insufficient.
3. Use only **Open**, **In progress**, **Blocked**, **Fail** or **Pass**. Mark Pass only after inspecting the expected business result, all variants and the failure paths. A single run may support multiple IDs when it asserts each outcome separately. No credit for a checkbox, stub, skipped test, hidden warning or pending manual verification.
4. Before declaring success, compare the exact ID sets against F01–F30, the original A01–A46 table and G01–G08. Fail the release check on missing or duplicate IDs, incomplete proof fields, missing variants, unexpected test collection changes, stale SHA, unresolved failures, skipped required tests or inaccessible evidence. Automate this check on the implementation branch and include its output.

### Minimum execution commands

Verify isolated targets before running commands. On each disposable PostgreSQL test connection record `SHOW server_version;` and `SHOW server_version_num;` (expect `180006`). Check that migrations and tests use the intended fixtures. If 18.6 is unavailable, mark only dependent checks Blocked, continue independent work and withhold certification. SQLite cannot certify PostgreSQL behavior. Never substitute another PostgreSQL version or use live data.

```sh
git status --short
git rev-parse HEAD
(cd backend && alembic heads && alembic current)
(cd backend && alembic upgrade head && alembic current)
(cd backend && alembic upgrade head && alembic current)
(cd backend && python -m pytest -q tests/test_drilling_paths.py tests/test_supplemental_rates.py tests/test_depth_and_usd_standardization.py)
PYTHONPATH=backend python -m unittest discover -s backend/checks -p '*unittest.py' -v
(cd backend && python -m pytest -q)
(cd backend && python -m app.core.route_inventory)
(cd frontend && npm ci && npm run test:security && npm run build)
make graph
git diff --check
```

Rerunning Alembic at head alone proves no backfill idempotency. Invoke the real mapping workflow twice and compare target IDs. Add commands for the branch's migration fixtures, schema check, browser tests, PostgreSQL concurrency, backup/restore, performance, UI exports, role checks, reconciliation and register validator. Document those exact commands alongside the evidence. Execute the current CI equivalents including applicable existing checks. Regenerate and review the tracked route inventory if routes or dependencies change. Update durable project memory and graph for implemented changes only.

Run affected suites for Rig & Well, scope deletion, lifecycle, SOW, AFE, Daily Cost, progress, usage, Mud, LIH, fuel, invoice, permissions, reporting, Operations and backups. Capture node IDs, exit statuses, warnings and skips. Run the same failing tests on the unmodified baseline. Resolve failures affecting this scope. Record unrelated inherited failures separately without making an unqualified green claim.

## 10. Release gates

Each gate needs independent evidence. The gates express verification order. A higher gate remains open when a prerequisite fails.

### G01 · Scope and reproducible baseline

**Prove** Preserve base and candidate references, original requirements, current test failures, fixture definitions, key/unit/price inventories, API versions and a named owner/test plan for every ID. Demonstrate isolated targets and untouched unrelated work.

### G02 · Safe migration and conventional compatibility

**Prove** Show isolated PostgreSQL 18.6 version evidence, fresh and prior schema paths, ORM parity, repeat mappings, MH and completion parity, rollout states, old clients and exceptions. Confirm no historical rewrite or infrastructure diff.

### G03 · Engineering authority and stable ownership

**Prove** Exercise MH-only, PH-only, PH+MH, late MH, nested and sibling ST, invalid lineage and duplicates through real commands and UI. Show effective approvals, history, event-based WB identity and concurrency controls.

### G04 · Correct measurements and effective history

**Prove** Demonstrate every metre fixture, legacy as-issued comparison, amount per foot, approval-based baselines, zero-length trip, rejection and approval of corrections, first-advance attribution and WAT boundary behavior.

### G05 · Reconciled finance

**Prove** Demonstrate shared and separate AFEs on the same day, revised scope and prices, correctly attributed duplicate sizes, all late-item entry methods, common residuals, service exceptions and related registers. Reconcile every §8 financial checkpoint.

### G06 · Operations and management acceptance

**Prove** Demonstrate the single chronology, exact day accounting, surveys and evidence, effective policies, annual event and cohort counts, reversible historical groups, role-safe drill-through, printed and exported results. Demonstrate module independence.

### G07 · Recovery, compatibility and regression

**Prove** Provide current CI results, focused and full suites, browser and role checks, actual PostgreSQL 18.6 race outcomes, legacy and enhanced archive restores, interrupted recovery, compatible rollback and measured performance comparisons. List every unresolved inherited issue.

### G08 · Final release decision

**Prove** Check G01–G07 and the other 76 rows against accessible evidence on the final candidate. Execute A46 from a clean fixture. Verify zero unexplained differences and no missing mandatory variants. Attach reconciliation and an explicit hold or readiness decision. Update G08 last and rerun the completeness check over all 84 rows.

### Final response required from the implementing agent

- State the exact branch, base, tested candidate and delivered SHA, tested PostgreSQL 18.6 server version, Alembic paths and flag states. Verify no infrastructure files changed in the implementation diff.
- Report counts and all non-passing IDs separately for fixes, scenarios and gates. Link the results, subcase manifest, commands, code changes, screenshots, reports and artifacts.
- Include before/after results for every reproduced defect and the §8 money, metres and hours controls. Explain any residual risk to existing wells or approved charges.
- Provide the operator runbook, mapping exceptions, restore verification and rollback limits. Document any later rollout separately. Stop at code and test evidence. Leave the VM, live data and production flags untouched.
- If blocked, identify exactly what remains, its consequences, the last safe state and the next executable action. Keep the release on hold. Never describe partial delivery as completed.
