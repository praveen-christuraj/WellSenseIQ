# One physical well, multiple drilling paths and a permanent wellbore register

Implementation specification for WellSenseIQ · reviewed against main `ec811169821ab7dbdb389c29f442fb25a3b57c4b` · [Agent instructions](AGENT-PROMPT.md)

This is a design for implementation and testing. Publication of this document does not authorize changing production records, grouping wells, releasing software or executing live migrations.

## 1. Outcome and terms

An engineer should open one well, follow the entire drilling history through pilot, main and successive sidetracks, and see which intervals were actually drilled. A cost controller should be able to maintain path worksheets under the same or different AFEs and reconcile them to one total. A manager should be able to reproduce an annual count from the underlying verified records.

| Entity | Meaning and rule |
|---|---|
| Physical well | Existing Well ID remains the identity for an ordinary well across rigs, paths, budgets, scopes and years. A separately approved historical grouping can give several legacy records one reporting identity. |
| Scope | Retain Drilling and Completion with their existing independent statuses, plans, permissions, milestones and deletion rules. |
| Drilling path | PH for Pilot Hole, MH for Main Hole, ST for Sidetrack. One or more per drilling scope. PH/MH order describes the programme. Only an explicit parent establishes physical lineage. |
| Wellbore (drilled section) | The user's management unit. One identifiable occurrence of a section on a path, even when the same Hole Section master size recurs. A plan row reserves an identity. Confirmed physical drilling qualifies it for the drilled count. |
| Phase and activity | Work inside a section. Additional phases, days, trips, reaming and rate lines do not create wellbores. |
| AFE | Financial authority. A path may use several AFEs and an AFE can cover multiple paths within the same well and scope. |
| Completion | Use the existing completion workflow with one COMPLETE section for new configurations, completion phases and zero drilling wellbores. An optional reference to the final producing path is informational. |

**Acceptance boundary.** Existing conventional wells must work with no extra user steps, re-entry or changes to recorded facts. Preserve financial, time, status, approval, milestone, document, survey, security and audit results. Only explicit new actions can change future business records. Approved grouping changes the interpretation in a separately labelled consolidated view. Keep the original register and original totals available.

**Exclusions.** No new general-purpose workflow engine, workspace split, unrelated redesign, new drilling categories beyond PH/MH/ST, automated event classification, AI inference of lineage, cross-module synchronization, broad permission changes or unrelated repairs. No Docker, infrastructure or security remediation changes. Do not modify signed-off reports or reconstruct missing history by guessing.

## 2. Map the existing implementation before changing it

Read `AGENTS.md`, `.agent/README.md`, `.agent/memory/project.md` including standing conventions, the graph, feature/RBAC/UI/review instructions and [Operations and Costing independence](../../operations-costing-decoupling.md). Review [elapsed time and unplanned sections](../../casing-policy-elapsed-time-unplanned-section-plan.md) and [planned surveys](../planned-surveys-and-expanded-visuals.md). Record intervening changes at the actual base SHA. Paths below are relative to backend/app or frontend/src. Trace all imports, DTOs, calculators, drawers, snapshots, print/export paths and background jobs before finalizing migrations.

| Area | Entry points and existing constraint | Required work |
|---|---|---|
| Foundation | models/rig_well.py, api/rig_well.py, services/well_lifecycle.py, models/master_data.py. Well has a current rig/block, independent scope fields and one policy per scope. | Add identities and dated assignments. Preserve lifecycle checks including scope restore, purge and final review. |
| Configuration | api/rig_well.py save_well_configuration rebuilds section rows. WellSection order is unique across a well/scope. services/sow_adjustment.py _validate_plan_grid mirrors duplicate and depth checks. | Keep durable identity separate from editable configuration rows. Make both validators and both editors agree. |
| Estimates | models/afe.py, services/afe.py, models/sow_adjustment.py, services/sow_adjustment.py, api/sow_adjustment.py | Use occurrence-aware rates, phase allowances, before/after pairs, day quantities and funding relationships. |
| Daily costs | models/daily_cost.py, services/daily_cost.py, daily_cost_elapsed.py, operational_time.py. Unique well/date/AFE header. Rate snapshots per well and baselines per AFE. | Retain headers and original prices. Audit all lookups keyed by hole size, section, phase, well/date and AFE for collisions. |
| Related costs | models and services for mud_cost, lih_cost, fuel_cost, cost_reconciliation, invoice_processing and invoice_management | Preserve one physical stock movement, charge or invoice allocation. Add attribution without creating extra actuals. |
| Operations | models/operations.py, api/operations.py, services/operations/{scope,reports,plans,bulk_assign,summary,elapsed,analytics,register}.py, domain/operations/accounting.py | Keep one report and daily metric per organization/well/scope/date. Identify individual activity blocks, plan items, revisions and measurements. |
| Engineering | services/operations/{openwells,extraction,survey_import,plan_surveys,well_path,documents}.py | Keep actual and planned stations, tie-ins, imports and documents correctly scoped. |
| Reporting | services/{casing_policy_report,daily_cost,cost_intelligence}.py, usage reports, dashboards, report engine, database browser, templates, AI context, printed reports | Reconcile current totals first. Inspect joins, caches, filters, snapshots, reporting permissions and exported rows. |
| UI | pages/{RigWellOverview,Rigs,Blocks,Wells,RigWellDeleted,WellSubActivities}.tsx, components/{WellConfigurationDialog,PlanAdjustmentDialog,WellLifecycle,CasingPolicyAssignDialog}.tsx, AFE and daily-cost components, pages/operations | Keep conventional workflows intact. Extend existing screens, routing, types, selectors and deep links. |
| Portability | Alembic, model registration, services/backup.py, scope deletion dependency lists, API version checks, route inventory | Test fresh, populated, restored and mixed-client states. No new table may bypass ownership, backup or retention checks. |

### Required discovery evidence

1. Record branch, clean/dirty status, SHA, current single migration head and client/API versions. Use a separate implementation branch and isolated test databases.
2. Trace one ordinary well from creation through closure and reopening, including both scopes. Capture representative database facts, API outputs and normalized exports before changes. Record existing failed test IDs and causes on this same base.
3. List every key that collapses sections by master ID or path by well ID. Include frontend maps, validators, baseline generation, rate lookup, chart series, report grouping, import deduplication, unique indexes and snapshot matching. Give each an explicit preserve/change decision.
4. Confirm no cross-boundary foreign keys or service reads between Operations and Costing. Keep this automated assertion throughout the delivery. Both may reference the shared foundation. No writes from one module into the other's history, time, plan, approvals or ledger via the foundation.

## 3. Storage design and invariants

Use additive typed relational tables and nullable references. The following names are proposed. Reuse an equivalent existing entity where it meets the constraints and document the mapping. Follow existing ID types, exact decimals, unit conversion, business time, precision, soft-delete and tenant conventions. No serialized business data or JSON columns. Expose stable IDs, readable codes and snapshot labels separately.

| Record | Minimum fields and constraints |
|---|---|
| well_drilling_paths | Organization, existing well, permanent ID, type, sequence within type, display code, programme order, planned/unplanned, parent path, decision time, reason, status, revision, planned and actual TD with units. Unique well/type/number and well/code including retired codes. No reassignment of ID or code after use. |
| well_section_instances | Organization, well, path, permanent ID, well-wide WB number and display code, master hole section, origin, execution state, optional verified start/finish, actual MD interval and unit, evidence state, revision. Unique well/WB number. Historical occurrences that cannot be proven remain pending. |
| well_path_origins | One physical origin per branching child. Reference parent path and parent section, kick-off MD, optional TVD, depth reference, survey tie-in reference through shared metadata or Operations-owned link, evidence, reason and approval. Separate this relation to avoid circular insertion dependencies. Never put an Operations FK on a shared record. |
| well_path_events and section events | Typed path or section ID, previous/new state, effective time, recorded time, reason, actor, verifier, authority, evidence reference and superseded-event ID. Append corrections, preserve prior evidence. Enforce one effective start per occurrence. |
| well_rig_assignments | Well, rig, scope, optional path, effective from/to, source, verification, reason, actor. One applicable primary assignment at a time for the same work. Resolve by event time. Preserve existing rig and block snapshots. |
| well_path_policy_history | Path, policy, inherited/override, effective interval, approval, reason, policy code/name snapshot. One effective policy per path and instant. Keep well-scope default and completion policy separate. |
| Plan links | Stable instance ID and path on planned sections, adjustment before/after rows and phase pairs. Persist immutable approved versions with source revision, effective time, original values and reason. Keep existing pair keys and row references. |
| afe_path_assignments and funding history | AFE, path, coverage interval, optional specific section, approval, funding kind, predecessor and replaced allocation where applicable. Unique coverage without overlapping duplicates. Typed budget shares per line/section or common. |
| daily_cost_path_sheets | Existing header ID, path or explicit common bucket, row ID, order, revision and status as needed. One worksheet per path/header and at most one common worksheet, enforced even where nulls do not compare equal. Child lines retain their existing header and get a worksheet link. |
| Cost allocations | Use typed source FKs or source-specific detail children, original line/version, target path/section, basis, quantity, weight, amount, currency, rounding residual, author and approval. Prevent orphan or duplicate distributions. |
| Operations references | Nullable shared path and occurrence IDs plus immutable display snapshots on activity blocks, revision blocks, plan items, surveys, document associations and relevant section-level measurements. Keep scope/day facts at their original level. |
| Historical grouping | Group ID, reporting well label, member original well ID, explicit path mapping, source alias, effective/reporting version, reviewer, status, reason and audit events. A member belongs to at most one approved group at a time. |
| Rollout records | Per-workspace enablement, migration batch, source record key, source revision, target key, outcome, exception reason, reviewer and timestamps. Unique mapping per source and purpose. Keep sensitive contents out of logs. |

### Integrity and upgrade details

- Ensure tenant, well, scope, parent and occurrence consistency in every API, batch, import, restore and scheduled job. Use composite constraints where possible and transactional checks for temporal and graph rules. An ID from another workspace must never resolve through a name match.
- Lock the well or a dedicated counter row before allocating PH-01, MH-01, ST-01, WB-001 etc. Support more than 99 paths and 999 sections. Reject cycles, self-parenting and concurrent conflicting changes. Use single-table locking compatible with PostgreSQL joined relationships. Roll back related writes and audit atomically. Provide idempotent create/approval/import retries.
- Use effective intervals with inclusive start and exclusive end. Require a reason and impact preview for retroactive changes. Do not relabel submitted history when defaults change.
- Keep WellSection as an editable plan projection if useful. Use a global display order within the current scope plus path-local sequence. Never use transient row IDs, depth, label, order or size as durable identity. Match unchanged rows by instance ID on save and editing. Protect referenced instances from cascading deletes. Snapshot historical rows even if a draft projection is rebuilt.
- Specifically address `uq_daily_cost_baseline_section` on baseline plus master hole section and the Mud section configuration key on well/scope/master hole section. Both can collapse repeated sizes. Prefer parallel occurrence-level snapshot/detail tables for new multi-path records, with an explicit reader selecting exactly one representation. Preserve old snapshots and IDs. A nullable column alone cannot remove an old unique constraint. Prove the design with repeated sizes on one AFE. If changing an index is necessary, stage a validated replacement with legacy uniqueness retained and rehearse SQLite batch and PostgreSQL upgrades first.
- Index tenant/well/path/code, parent, section/path, AFE/path, worksheet/header, event time, effective intervals, report date and migration source. Avoid per-row queries on annual summaries. Use restrictive FKs on historical records. Maintain portable SQLite and PostgreSQL constraints, including null uniqueness and concurrent first-use handling.
- Preserve existing permission behavior for conventional users. Extend shared identifiers only where needed. Review Report Builder, Database Browser, exports, audit, assistant and search catalogs before exposing newly registered models.

## 4. Field workflows and pages

### 4.1 Rigs, Blocks, Wells and Overview

1. Keep existing rig/block CRUD and selectors. Add assignment history with effective dates, rig, scope, reason and read-only historical drill-through. Distinguish current assignment, rigs that worked on a well and the rig credited for a milestone. Never require deleting Mud history to record a later handover. Retain the direct-edit protection for historical rig changes. Update rig validation in Operations scope resolution, AFE creation, daily costs, imports and historical viewing to use the applicable assignment. Keep prior records readable after transfer.
2. Retain the existing Drilling and Completion tabs and lifecycle badges. Expand a drilling row into PH/MH/ST children showing parent, policy, verified section count, status, planned/actual depth and dates. A parent row counts once. Paginate physical wells before expanding. Children do not consume primary rows or alter selection totals.
3. Provide actions to manage paths, configure, initiate ST, revise plan, open wellbore register, view assignment history, view costs and view Operations. Carry well, scope, path and section IDs in deep links. Hide actions without permission and enforce again on the server. Keep existing single-path workflows and old links.
4. Creating a conventional drilling well defaults to MH-01 without extra clicks. For a planned PH followed by MH allow explicit ordering and configuration before execution. An untouched default path is planned only and never counted as drilled. Adding a drilling scope later creates at most one default. Completion-only wells create none.
5. Rig and Block dashboards show distinct wells, paths by type, started/completed sections and ST incidence. Provide cost figures only through authorized financial reporting. Distinct counts across rigs/policies are recomputed at the requested level. A multi-rig well worked by two rigs is still one physical well.

### 4.2 Configuration and policies

- Add All Paths and individual path selectors. Display original plan, latest approved plan, pending revisions and actual execution separately. Allow section and phase editing in the current draft workflow. Scope-level Planned Days remains the sum of applicable phase days exactly once.
- Retain existing master sections, phases, activities and scoped sub-activities. Generate a WB code for each distinct planned occurrence. A repeated 8½″ size is legal on different paths or distinct justified intervals on one path. Reject duplicate occurrence IDs, duplicate phase within one occurrence, negative/inverted depths and unexplained overlapping intervals on a single path. Preserve current support for valid zero-length non-drilling work without awarding a drilled section. Validate normalized units before comparisons. Do not compare the last MD of one path with the first MD of the next.
- Inherited parent intervals are references only. Record any genuinely new interval separately. For pilot enlargement or redrilling require an explicit engineering decision on whether it is a new planned and physically executed section or work on the existing one. Reaming alone is never a new count.
- Apply identical validation to draft save, import, adjustment, copy, restore, backend and UI. A copy for another well gets new IDs and no execution evidence. Preserve configured-plan locks, existing scope policy requirement for activation, reopening controls and final-review restrictions.
- Assign the well's casing policy by default. Allow an approved path override with effective date and history. Bulk scope assignment previews affected paths and preserves overrides. A completion policy cannot be assigned to drilling. Policy comparisons retain the original well view and add path view using the applicable historical policy.
- For new completion configurations resolve the workspace COMPLETE master record by controlled mapping. If missing or ambiguous, show a configuration task. Never silently add a duplicate master or rewrite historical completion grids. Keep completion phases, duration, SOW, AFE and DCR functionality. No depth fabrication, PH/MH/ST controls or counted WB IDs. A producing-path reference must belong to the same well.

### 4.3 Initiate Sidetrack, including a second sidetrack

1. Open the originating path and select Initiate Sidetrack. Show the original well, scope, rig, policy, parent path and incident details. Capture incident depth separately from kick-off depth. Let the user select the actual parent section containing the kick-off point, which may differ from the incident section.
2. Capture reason, decision timestamp, planned/unplanned, kick-off MD and optional TVD, units/datum, proposed TD, remarks, evidence, proposed policy, parent disposition and new sections/phases. Validate kick-off against the verified parent range. At a shared boundary require an explicit parent section. Planned origins can remain provisional pending verification. Block confirmed lineage and calculated geometry when evidence conflicts. Allow documented engineering review and correction.
3. Offer keep open, suspend, abandon or complete the parent as applicable. Never automatically mark the physical well completed, reset its spud date or discard work. Allow ST-02 from ST-01 or a sibling from MH-01. Display physical tree independently of execution order.
4. Save the ST proposal, its section identities and linked plan adjustment atomically. Show commercial options to authorized users only. Preserve separate financial approval. A stuck pipe or kick by itself does not create ST or force a time classification.
5. Allow authorized recording of urgent field activity against a provisional path before budget approval, within the existing open well and report workflow. Flag for review, never auto-approve, never invent an AFE. Do not block normal emergency history capture on financial readiness. Keep pending path evidence visible in exception reports. If rejected after work occurred, retain actuals and require reviewed attribution or abandonment. Do not erase facts.
6. Enforce path state transitions. Planned may become Active or Cancelled, Active may become Suspended, Completed or Abandoned, Suspended may resume or close. Cancellation is only for never-started work. Require reason and authorized correction for terminal states. Track actual evidence independently of proposed status. Check unresolved work before closing enhanced wells without changing existing conventional closure rules.

### 4.4 Plan revisions

Extend PlanAdjustmentDialog and the current approval service. Support duration, depth, phase, new/removed future section, PH, ST, abandonment and casing policy change. Show before/after rows by stable occurrence with an impact preview for affected paths, retained scope totals and existing agreements. Preserve original configured values and all approved snapshots.

Use the existing scope revision number. Each approved revision represents the complete effective plan, including unchanged paths. Start from the latest approved version. A path-only edit must never replace the entire well with just that path. Compare base revision on save and approve, reject stale changes and require explicit rebase. Preserve plan-adjust, plan-approve, void and existing separation of duties. Voiding restores the proper previous effective version, with explicit handling of dependent revisions. Executed facts remain.

Example: an original 30-day programme plus 7 incremental days becomes 37. If 3 unexecuted days are cancelled and replaced with 7, the effective total is 34. Actual 40.50 against 37 gives +3.50 against revised and +10.50 against original. Show both. Keep AFE SOW changes and Operations programme versions independently approved.

## 5. Costing implementation

### 5.1 AFE management, estimating and scope of work

- Preserve the existing well, rig, configuration scope, AFE code, currencies, status and saved-estimate requirements. Filter candidate paths by the same tenant, well, drilling scope and effective period. Completion AFEs retain existing scope selection. Keep the estimate breakdown selectable by path, occurrence, phase and common allowance. Update templates, import/export, print and comparison reports.
- Support one AFE for all paths, one for PH+MH and one for ST, separate AFEs for each, or several authorized AFEs for a path. An assignment grants coverage. A budget amount comes from an actual funding line. Never multiply a budget by the number of assigned paths, rates or days. Display unallocated shared coverage as common. Require an explicit approved budget split before claiming path-level variance against a shared amount.
- Track original funding, incremental supplement, replacement and revision separately. Store the affected prior authority and effective date. A replacement supersedes only the identified coverage. Reject cycles, overlapping replacements and double funding of the same allowance. Preserve previous financial history, prior actuals, amendments and original approvals.
- Use existing effective approved SOW logic. An original $8m plus a $1.5m increment gives $9.5m. A replacement approved for the entire $9.5m also gives $9.5m. Never add the full replaced $8m again. An estimate or proposed change must remain visibly distinct from approved funding. Separate balances by currency and flag missing conversions.
- Carry permanent occurrence IDs through section/phase rates, cost items, grouped services, quantities, consumables, tangibles and baseline snapshots. Avoid selecting rates by size alone. Preserve existing immutable well rate and AFE baseline values and justified overrides. For a new ST after baseline lock, use an approved supplemental breakdown or existing permitted unplanned-cost route, with explicit mapping and no repricing of earlier work. An unplanned section or Side Track expense alone creates no path, approved allowance or verified WB.
- Check cumulative cost and forecast code for repeated baseline planned days across multiple AFEs. For enhanced wells derive effective duration once per scope/occurrence. Show original and revised separately. Preserve historic published figures. If a previously reported calculation differs, produce a discrepancy report for approval before changing any legacy view.

### 5.2 Daily Cost worksheets

Keep the current unique organization/well/cost date/AFE header and daily code. Different AFEs on the same date keep separate headers. Under one header support distinct PH, MH, ST and Common worksheets, each separately editable, printable, filterable and exportable. A normal one-path sheet opens directly. Preserve parent submission, amendment, deleted entries, audit and day totals. Show worksheet readiness and require all applicable worksheets valid at submission. A submitted parent changes only through the existing amendment process.

1. Select rig, well, scope, path, eligible AFE, occurrence and phase. Default only an unambiguous applicable choice. Present Common deliberately. Do not assign an earlier charge to whichever path is active today. Validate IDs again on writes including copy previous day, paste, import, duplicate, bulk save and amendments.
2. Associate each service, consumable, tangible or expense line with exactly one worksheet and optionally a compatible occurrence. Derive child rate and item attribution from its parent. Validate same header, allowed AFE coverage, scope, unit, dates and path. Null historical attribution must be shown as Unassigned, never silently treated as common.
3. Save with header and worksheet revision checks. Acquire consistent locks and calculate totals from canonical lines in one transaction. Prevent an old client replacing another worksheet's lines. A failed save must roll back all changes. Retain warning acknowledgements, attachment links, submission history, exact original rates and signed corrections.
4. Give each worksheet a stable report reference and subtotal. Include date, original well code, path, occurrence, AFE and currency on exports. Export All from the parent must equal its underlying rows once. A path export must include assigned distributions with a link to source and distinguish direct versus allocated.
5. Preserve independent daily costing time calculations. Update deduplication keys to distinguish true intervals from repeated charges, including split billings across worksheets or AFEs. Use a costing-owned work allocation ID for shared service time. Maintain day-rate rules, units, excluded charges and existing legacy results. Flag ambiguous historical duplicates for review. Financial line hours and parallel vendor service hours may exceed 24 in sum. They are never a substitute for the physical elapsed day.

### 5.3 Common costs and related registers

Offer manual amounts, approved percentages, costing-recorded hours/days, verified eligible metres from authorized shared facts, or retain common. Do not read Operations time or surveys to compute a financial allocation. Require an explicit basis and source date/version, eligible targets, nonzero denominator and a clear residual. Store exact decimals and assign rounding residual deterministically using a documented rule. Reject excessive allocation. Reconcile credits and reversals at their original sign. Retain approval and version history.

For each source, direct amounts plus common source amounts give the well total. Path views redistribute only the allocated portion. For $300,000 split 20/60/20, show $60,000, $180,000 and $60,000. Common remainder is zero. A partial allocation of $200,000 leaves $100,000 common. Never add distributions to the source again.

| Area | Delivery rule |
|---|---|
| Mud | Preserve one stock ledger and opening/receipts/closing sequence per existing scope of stock. Split consumption by path/occurrence on a handover day with typed details. Keep mud type, volume, rates, unit cost, prior snapshots and reconciliation attribution distinct for repeated sizes. Count only the existing eligible adjustment once. |
| LIH | Preserve the existing well/day header constraint. Attribute equipment loss at item level with path, occurrence and eligible AFE when multiple authorities share a date. Keep prior header snapshots and no-AFE treatment. Use item sums in path reports without repeating the header. |
| Fuel | Preserve the rig/date AGO ledger, carry-forward, consumption and savings rules. Offer explicit dated attribution only. No duplicate stock movement, implicit well expense or reposting of fuel already billed. |
| Services and consumables reconciliation | Carry the path through quantities, reversals, adjustments and unplanned breakdown. Attribute only the eligible delta. Keep currency-specific branches and current effective reporting states. |
| Invoices | Extend eligible operational allocation rows within the authorized costing module. Validate total shares against the existing invoice allocation ceiling. Keep IDVS signers, approval, payment and verification controls unchanged. Invoices are evidence or settlements unless the current accounting rule recognizes a separate actual. |
| Other and incident costs | Link an incident reference for analysis. Fishing or LIH charged to MH stays on MH even if it led to ST. Show direct ST cost and associated incident impact as separate measures, with unique contributing transaction IDs. |
| Analysis, intelligence, reports | Update well comparison, policy reports, usage, cost dashboard, cost intelligence, approved report sources and exports. Label original, effective and actual, include-drafts state and unassigned amounts. Keep existing currency and source permission rules, including AFE redaction. |

Build one tested costing aggregation service or reuse the existing authoritative calculator. Pre-aggregate each source by its unique transaction key and reporting currency before joining relationships. Do not use DISTINCT on amounts. Equal charges can both be real. Daily eligible actuals plus existing eligible LIH and reconciliation deltas are counted once. Unplanned, incident and shared breakdowns are subsets. Keep excluded, draft, void, reversed and deleted behavior explicit. A filter by path, AFE or section must not cause the full budget to reappear for each row.

## 6. Operations, programme and engineering

### 6.1 Daily history and time

- Preserve one DDR/DCR per existing organization/well/scope/WAT date and the existing revision, reopen, review, submission, daily metric and approval behavior. Keep one chronological well summary with All Paths default and selectable PH/MH/ST, section, scope, dates and draft filters. Retain Drilling and Completion identities. Do not create a second report because a path changed.
- Add path and instance to the timeline editor, quick entry, activity details, split/merge, bulk assignment, import review, sequence coding, source links, revision snapshot, report print, PDF bundle and summary. Split an interval at the actual handover. Preserve split lineage and total minutes. Do not merge unlike paths or consume the same planned allowance twice. Treat common nonsection work explicitly. Keep original attribution in closed revisions.
- Show one chronological feed with path changes, suspension, abandonment and milestones. Preserve original spud, path start, ST start and final completion times separately. Retain legacy display-only milestone label behavior. A change in name, policy, rig or path never restarts the elapsed well clock.
- Keep Operations duration accounting in the existing engine. Users allocate hours. Internally sum exact minutes and derive days by dividing minutes by 1,440 or hours by 24 before display rounding. Preserve distinct activity classification and allocation axes. Planned/UPA/NPT partition classification. PT/UPA/NPT partition allocation. Slow Progress is a non-additive subset under existing rules. Never add SP hours to the elapsed total or automatically classify a sidetrack as NPT.
- Split across WAT midnight. Validate the combined timeline across all paths of the same physical drilling day. Prevent conflicting overlapping durations and more than 24 elapsed hours. Preserve valid partial days. Show gaps and reject over-allocation with row-level correction, without clipping or proportionally rescaling. Never compute days by counting distinct dates per category. For consolidated scope views flag overlaps separately instead of claiming duplicated calendar days.
- Keep programme versions and the commercial plan independently approved. Include occurrence identity in plan items, sequence matching, carry-forward, skips, planned-hour consumption, overrun confirmation, lead/lag and elapsed views. Preserve recorded actuals if an item changes or is superseded. Let users explicitly review an updated shared configuration before adopting it. Do not post commercial changes into Operations.

### 6.2 Surveys and branch geometry

1. Bind actual surveys and planned survey versions to path, run/reference, datum, depth unit and source report where available. Retain separate station identities at equal MD on different paths. Deduplicate cumulative imports only within the correct run/reference. Preserve source station IDs and provenance.
2. Update OpenWells header extraction and review. Treat imported Wellbore Name, Excel suffixes and filenames as suggestions. Show workspace, well, path, section, reference, date and match confidence. Require explicit resolution of ambiguity. Reject wrong well, scope, impossible origin, incompatible datum and silent unit mismatch. Allow authorized correction without losing original evidence.
3. In Well Path render a parent trajectory to the approved tie-in once, then each branch independently. Use existing minimum-curvature and validation rules. Keep casing seats, liner intervals, bit/string observations, actual and planned overlays path-specific. Expose missing geometry as unknown. Do not interpolate across unrelated surveys or fabricate a kickoff coordinate. Missing geometry must not block a valid daily narrative.
4. Distinguish final MD, TVD, maximum reached depth and cumulative **new physical footage**. A parent drilled from 0 to 3,100 m and an ST from 2,600 to 3,600 m total 4,100 m of new footage with final ST MD 3,600 m. Count inherited intervals zero additional times. Physical footage, pilot enlargement and reaming require separate evidence. Never infer footage from the number of WB IDs.
5. Extend Reports, Documents, Library, Summary, Programme, Plans, Analytics, Elapsed Days, Well Path and relevant export views with state-preserving filters. Display unassigned legacy data in the complete history and quantify excluded rows in filtered views. Keep Operations permissions independent of costs.

## 7. Management reports and annual counting contract

Add Wellbore Register, Sidetrack Register and Well Delivery & Drilling Performance under the existing navigation. Provide expandable well, path and section breakdowns, rig/block/policy analyses, drilling success and abandonment, incident impact and well lifecycle cost. Use shared identifiers and independently authorized data sources. Keep Operations-only and finance-only users within their permissions. A combined page may present separately authorized panels without inter-module data transfer.

Use WAT business dates, inclusive displayed range with exclusive upper instant, explicit report cut-off and recorded correction version. Offer as-recorded and corrected views for approved historical changes. Show the counting basis, filters, draft scope and count of pending/unassigned records. Every KPI must drill to its reconciled register and export the same filtered population.

| KPI | Definition |
|---|---|
| Physical wells spudded | Distinct physical identities at first confirmed drilling spud in the period. PH then MH is one start. No ST, rig change or reopened report creates a new well. |
| Wells drilled to completion | Distinct physical identities at verified end of drilling in period. Keep separate from completion operations, financial closure and rig release. |
| Wells worked on | Distinct physical identities with qualifying drilling activity in period. A continuing well can be active in two years. |
| Paths started | Distinct confirmed PH, MH and ST starts by type. Also count distinct wells with ST separately. |
| Planned sections | Planned occurrence IDs as of original or approved version, clearly labelled. Never use as actual count. |
| Wellbores drilled | Distinct drilling occurrence IDs at their first verified physical drilling start in period. Include subsequently suspended or abandoned occurrences. Exclude cancelled-before-start, inherited, completion, duplicate activity, pure reaming and plan-only rows. |
| Wellbores completed or abandoned | Use the qualifying verified terminal event date for each distinct occurrence. Show partial and active separately. Outcomes by event year can differ from the start cohort. Reopening or correction must not create duplicate achievements. |
| Completion operations | Distinct completed completion scopes by verified event, no WB contribution. |
| ST incidence | Distinct wells with a verified ST in the chosen cohort divided by distinct eligible wells in the same cohort. Label cohort explicitly. Show unavailable on zero denominator. |
| Cost and days | Well, scope, path, WB, AFE and calendar-period totals using consistent filters. Show costs by currency or approved conversion, common residual, unassigned and incident subsets. Per-well and per-WB ratios use the same declared population and period. |

For the management sentence “We drilled N wells with X wellbores”, offer **Wells completed in year and all their verified wellbores through drilling completion** as a cohort report. Also offer **Wells spudded and wellbores started during year** as a separate activity report. Do not silently mix lifetime sections with annual starts. Show year-crossing records explicitly. Use event-time rig and policy for credit. Recompute distinct totals across groups. Never sum overlapping group counts.

## 8. API, security and client contract

Use existing versioned API prefixes, typed schemas, relative browser calls and module conventions. Preserve existing endpoints and response fields. Proposed suffixes indicate responsibilities. Reuse existing actions where appropriate.

| Responsibility | API behavior |
|---|---|
| GET /rig-well/wells/{id}/paths and /sections | Return permitted paths, tree/order, effective policy, origin, status and instance options with stable IDs. No financial data. |
| POST /rig-well/wells/{id}/paths and /sidetracks | Accept expected well revision, request key, proposed fields, sections and parent identity. Return created identity, current revision, pending approval and any validation tasks. |
| Path and section events | Explicit start, verify, suspend, resume, complete, abandon, cancel and correct actions with allowed transitions, reason, effective date, actor and evidence. No arbitrary status overwrite. |
| Configuration and plan adjustments | Extend read/save, impact preview, submit, approve and void. Return full scope version and path breakdown. Never accept client-calculated totals as authoritative. |
| Assignments, policies, registers | Dated change with preview and conflict check. Server-filtered wellbore/ST lists with counts, exports and as-of version. |
| AFE and daily routes | Coverage and funding preview, worksheet read/write, allocation preview/commit, aggregate submission and amendment using existing domain permissions. |
| Operations routes | Extend report, item, survey, import, revision, summary and programme payloads with nullable IDs and historical labels. Preserve original report key and existing endpoint contracts. |
| Historical grouping | Read-only candidate preview, conflict resolution, separate approval, effective report version and superseding correction. No physical merge endpoint. |

- Publish request/response examples and error codes in the implementation PR. Return validation errors with source row and field, stale-write conflicts with reload guidance, and tenant-safe denials. Require version checks on mutation. Replaying an identical request returns the existing result. Reusing a key with changed payload returns conflict.
- Missing IDs can resolve automatically only on an unambiguous conventional record. Preserve historical reads when mapping is pending. Reject ambiguous writes and older full-replacement payloads on enhanced wells with a clear upgrade message. Never default a multi-path well to its first path. Check API_VERSION and frontend REQUIRED_API_VERSION together, including cached clients, exports and import templates.
- Reuse existing capability names and precedence. Document role/action matrix before coding. Conventional creation and draft edits must work for existing authorized users. Scope plan changes require rig-well:plan-adjust and approval/void require rig-well:plan-approve under existing separation rules. Add narrowly scoped grants for enhanced path administration, execution verification, rig history and historical mapping proposal/approval where needed. No blanket grants. No self-approval of historical grouping. Keep existing explicitly permitted owner behavior within its current scope.
- Require specific cost/AFE/invoice/Operations read and export rights independently. A link, shared report, export, URL, drill-through, bulk action, cache, chart tooltip or assistant context must not reveal protected data. Keep document access under existing source permissions. Use typed references and original document access controls instead of duplicating attachments.
- Audit all writes, imports, exports, previews requiring audit, approvals and reversals with tenant, actor, object IDs, reason, date and safe change summary. Maintain append-only history. Protect closed records, child dependencies, soft deletes, deleted entries and authorized restore. Never purge used IDs, archive data or audit evidence. Charge attachment storage once.
- Follow the repository design system, light/dark mode, keyboard access, existing dialogs and components, responsive layouts, server pagination 20/50/100, quick and advanced filters, WAT ranges, bulk actions, local field errors and actionable dialogs. Guard unsaved edits on path switch, navigation and close. Preload the workspace currency. No decorative redesign.
- Support versioned XLSX/CSV input on applicable entry registers using preview, row errors, duplicate detection, scoped references and confirmation. Legacy formats remain valid on unambiguous records. Include Well Code, Scope, Path Code, WB Code, parent, date, units and reference fields as applicable. Same master size on two paths requires an occurrence. Imports cannot self-approve or mark execution verified without the exact same permission and evidence checks as interactive entry. Derived reports are read-only. Keep safe CSV/XLSX/PDF export and print with complete filtered rows, labels, currency, as-of date and audit receipts.

## 9. Protect existing wells and migrate by evidence

### 9.1 Expand first, activate last

1. Implement an organization-scoped switch defaulting to legacy behavior. Keep read-only preview, enhanced writes and enhanced reporting separately controllable. While disabled, no required new input or changed totals. Old clients must never be able to destroy an enhanced well's children, even during rollback.
2. Provide additive Alembic revisions from the actual single head. Create shared tables before optional references and indexes. No drop/recreate of business data, implicit renaming, rewriting approved snapshots, mass reopening or changes to existing defaults. Test on SQLite and PostgreSQL, including populated upgrades. Run expensive data work through a separate restartable, bounded operator process.
3. Ship a read-only inventory and dry run by default. Report per workspace and original ID proposed mapping, evidence, status, unmatched references, duplicate keys, initial balances, unresolved groups, volume estimates and expected counts. Export restricted review files with no secrets or raw attachments. Provide exact operator commands and flags in a runbook.
4. Require explicit workspace selection and explicit apply mode with a reviewed manifest/version, verified recovery point and authorized maintenance window. Restrict concurrent writes during cutover or check source revisions and retry changed records. Use bounded transactions per well/group, durable checkpoints, idempotent unique keys, safe retries, audit and abort on conflict. No silent partial activation.
5. Compare before/after outputs first with flags off and then with enhanced readers on in shadow mode. Enable a synthetic workspace, then an authorized pilot, then staged deployment only after acceptance. The implementation agent may exercise all modes only on disposable fixtures.

### 9.2 Mapping rules

| Existing case | Required treatment |
|---|---|
| Ordinary unambiguous drilling record | Preserve Well ID. Associate one default MH-01 using an idempotent mapping. Retain existing section and phase rows. Assign stable instances to unambiguous physical occurrences. Do not infer drilled status from configuration. |
| Upcoming or draft | Preserve original status, empty plans and incomplete data. No automatic execution dates, approval or cost baseline. |
| Completed, final review, closed or deleted | Preserve exact status, visibility, dates, version history and IDs. Sidecar mapping only where safe. Never reactivate or reset progress. Test restore and re-add scope behavior. |
| Completion only or mixed | No paths for completion. Retain legacy completion configurations even if they differ from COMPLETE. Only drilling rows may qualify as WB. |
| Duplicate sizes, revised historical depths, deleted/recreated section references | Prefer immutable source links, revision snapshots and confirmed mappings. Never match by label, depth or order alone. When ambiguous retain original values and mark Pending verification. |
| ST expenses, renamed milestones, unplanned sections, imported Wellbore Name | Suggestions only. No automatic creation of physical history. Link evidence through review without changing original money, dates or classifications. |
| Historical rig changes without dates | Preserve existing rig and all original snapshots. Show dates unknown. Never fabricate a historical interval from today's assignment. |
| Pre-existing rates, daily lines, approvals, invoices, LIH, Mud, surveys and revisions | Preserve every source ID and snapshot. No re-rating, stock recalculation, trajectory regeneration, file duplication, changed revision content or auto-approval during mapping. |

**Historical Well Grouping.** Identify candidates such as WELL-101-PH, WELL-101-MH and WELL-101-ST. Before approval retain three independent records. Require reviewers to inspect block/location, scope, chronology, references, AFE relationships, report overlaps, duplicate financial postings, units and survey origins. Show before/after counts and per-currency totals with conflicts and source links. Require explicit member-to-path/section mapping and independent approval. No name-only matching, cross-workspace grouping, FK rewrites, loss of original codes or automatic consolidation of transactions. Keep historical records under their original identities. Future data entry uses an explicitly designated primary record with valid underlying permissions and financial references. Never move an AFE across wells implicitly.

For approved groups, provide a read-only consolidated timeline over original reports. Preserve report numbers, amendments and source links. When two records cover overlapping time, present a review queue and withhold affected certified totals until approved interval attribution resolves the conflict. Never suppress a duplicate-looking cost by amount or conceal an unresolved difference. Reversal creates a superseding mapping version without rewriting history. Old reports remain reproducible.

### 9.3 Reconciliation and rollback

Before and after each rehearsal compare by workspace, original well ID, scope, date, AFE, currency and source ID. Use exact stored precision before display formatting. A zero difference in a grand total cannot hide offsetting differences between wells.

| Evidence | Acceptance |
|---|---|
| Physical well, rig, block, scope, status, dates, policy, plan, approval, deletion and revision snapshots | All original IDs and values identical. Record new identities separately. |
| AFE original, approved revisions, daily totals, item rates, balances, LIH, mud/fuel opening and closing stocks, reconciliation and invoices | Zero unexplained difference per record and currency. Preserve included/excluded drafts. |
| Original programme, exact activity minutes, classification, allocations, SP, report count, depths, surveys and revisions | Identical historical facts. No new elapsed days, inherited footage or duplicated approved events. |
| Documents, hashes, access, storage usage, audit, attachments and references | No lost, reassigned or double-charged files. New audit events separately traceable. No dangling references or tenant leakage. |
| Existing exports and dashboards | Normalized values match with original filters and authorization. New grouped KPIs reconcile through a documented member mapping. Count pending evidence explicitly. |

Test new backups and restores including tenant ownership, table dependencies, branch origins, historical grouping and document associations. Rehearse a pre-feature archive with new tables present. Require impact preview and existing preservation approvals. Block any restore that would orphan or misapply newer evidence. Validate counts, hashes and rollbacks after injected failure.

Stop on any unexplained difference, permission leak, duplicated hours, wrong stock, broken restore or missing evidence. Pause affected writes and preserve logs and recovery points. Before enhanced writes, revert flags to the legacy reader. After multi-path data exists, use a compatible reader in read-only mode and a forward fix. An old binary must never flatten multiple paths. Do not drop schema, delete history or restore live data as an automatic rollback. Document explicit operator decisions and recovery verification.

## 10. Delivery order and checkpoints

Each slice includes schema, service, typed client, UI, RBAC, audit, migration tests, fixtures and documentation as applicable. Integrate on one branch with reviewable commits. A dependency is complete only when its acceptance examples pass. Keep enhanced production writes disabled throughout development.

| Stage | Depends on | Deliverable and exit check |
|---|---|---|
| P0 | Current base | Dependency/key inventory, before fixtures, reproducible baseline failures, permission matrix, acceptance IDs, rollback design. |
| P1 | P0 | Shared path, permanent section, origin, event and assignment entities, migration scaffolding, compatibility switch, restore registration. Fresh/populated upgrade and one-path parity. |
| P2 | P1 | Rig/Block/Wells screens, path tree, configuration, policies, completion, execution evidence and register. Repeat sizes and ordinary wells pass. |
| P3 | P2 | Sidetrack proposal, lineage, verified events, plan adjustment, stale approval and void. Parent history and totals survive. |
| P4 | P3 | AFE assignment, funding types, SOW, estimation and frozen occurrence-level rates. Shared and replacement budgets reconcile. |
| P5 | P4 | Daily worksheets, common attribution, related registers, invoicing and costing reports. Same-day same-AFE and multi-AFE scenarios reconcile. |
| P6 | P3 | Operations timeline, reports, revisions, programme and summaries. Independent of P4/P5 financial state. Mixed-day tests pass. |
| P7 | P6 | Actual/planned surveys, documents, branch diagrams, import provenance and footage. Tie-in tests pass. |
| P8 | P5–P7 | Annual management reporting, authorized drill-through, exports and historical grouping. Distinct counts and disclosure tests pass. |
| P9 | All | Rehearse migration twice, reconcile, restore, rollback, test browser workflows and produce evidence package. Keep live activation separate. |

## 11. Executable acceptance scenarios

Turn the following into automated tests with stable IDs. Use disposable fixtures with two organizations, restricted users, preparer and independent approver. Values are test examples rather than production defaults.

| ID | Inputs and action | Required result |
|---|---|---|
| A01 | Existing ordinary well with four sections, approved plan, saved rates, submitted costs, DDRs, documents and surveys. Run migration twice. | Same ID, one default MH, four stable instances, no externally visible legacy changes, no repeated mappings. Unverified sections excluded from certified totals. |
| A02 | Completion only, combined scopes, deleted scope, re-added scope and completed well. | COMPLETE for new completion plans, no completion WB, no automatic reopening. Re-add respects previous tombstones and unique codes. |
| A03 | WELL-101 with PH 8½″, MH 26″, 17½″, 12¼″ and 8½″, then ST 8½″. Execute all six. Abandon final MH interval after partial drilling. | One physical well, three paths, five original plus one additional WB, six started, five completed, one abandoned, one ST. Completion adds zero. |
| A04 | MH 12¼″ ends at 2,800 m, MH 8½″ stuck at 3,100 m. ST begins at 2,600 m and reaches 3,600 m. | Parent origin is the 12¼″ interval. Incident is on 8½″. Cross-path overlap allowed. Parent plus ST new footage is 4,100 m excluding any separate pilot. Final MD 3,600 m. |
| A05 | ST-02 from ST-01 and ST-03 from MH. Attempt cycle, foreign parent, invalid MD and two simultaneous creates. | Correct tree and unique codes. Reject invalid links atomically. Retry does not duplicate. |
| A06 | Same size twice in one path at different valid intervals and on another path. Revise depth, reorder, duplicate phase, remove used section. | Distinct occurrence rates, mud configuration and phase keys. Stable IDs through edits. Invalid duplicate and destructive removal refused. |
| A07 | Original 30 days, +7 ST, alternate revision with 3 cancelled future days. Exercise competing revisions, rejection and void. | 37 or 34 as specified. Original preserved. No lost updates. Valid independent approval and previous effective version restored. |
| A08 | ST pending financial approval, normal emergency report, subsequent rejection or approval. | Field history retained. No unauthorized finance posting or implicit budget. No spud reset. |
| A09 | PH and MH on AFE-001, ST on AFE-002. Repeat with one shared AFE and three separate AFEs. Same date handover. | Correct headers, standalone path worksheets, frozen rates, one allowance per approved amount and no duplicated day totals. |
| A10 | USD PH 850,000, MH 5,650,000 including 400,000 LIH, ST 1,550,000. Budgets 7m and 2m. Completion 1,200,000. | AFE actuals 6.5m and 1.55m. Drilling 8.05m, balance 0.95m, lifecycle 9.25m. LIH once. Repeat with separate currencies, pending conversion and draft filters. |
| A11 | Split $300,000 common 20/60/20, partial distribution, repeating decimals, credit, amendment, reversal and duplicate retry. | $60k/$180k/$60k. Parent total unchanged. Residual explicit. Excess refused. Signed amounts and precision reconcile. |
| A12 | Shared original $8m, $1.5m supplementary versus $9.5m replacement. Same amount on two valid actual lines. | Each budget scenario $9.5m. Both real charges included. No multiplier from paths, phase joins or assigned budgets. |
| A13 | MH 6 h NPT + 4 h UPA. ST 6 h UPA + 8 h Planned. | One DDR. MH 10/24, ST 14/24 day. Planned 8/24, UPA 10/24, NPT 6/24. Total exactly 1 day before display rounding. |
| A14 | 10 h Planned + 11 h UPA + 4 h NPT on one date. Also test a partial day, midnight, SP subset, parallel billing, report reopen and bulk split. | 25 h rejected with 1 h excess. No clipping. Partial day stays fractional. No SP duplication, cross-day leakage or duplicate financial time. |
| A15 | Rig handover drilling to completion after Mud history. Policy override on ST. | No deletion or reassignment of historical records. Original and new rig filters correct. Distinct well total one. Prior policy remains reproducible. |
| A16 | Split Mud/LIH day, rig fuel carry-forward, invoice allocations and reconciliation adjustments across paths. | Stock and amounts reconcile to one posting each. No duplicate fuel, LIH, settlement or adjustment. |
| A17 | Survey at same MD on different paths, duplicate import, unknown tie-in, ambiguous header and branch-specific programme. | Separate stations, reviewed identity, correct branch display, unknown geometry flagged, unchanged parent. |
| A18 | Three suffix-named historical wells with overlapping DDRs and possible repeated invoices. Approve then reverse mapping. | No automatic merge. Conflicts surfaced, certified totals withheld until resolved. Original references intact and each reporting version reproducible. |
| A19 | Well starts December, finishes January. Two WBs start December and one starts January. | One spud in December, one drilling completion in January, 2 and 1 annual starts respectively, January completion cohort has three WBs. No duplicate on reopen. |
| A20 | Restricted Operations user, finance-only user, reviewer, wrong tenant, direct URL, export, report, assistant, restored backup. | No unauthorized amounts, hidden path metadata, documents or writes. No cross-module FK, import or ledger read. |
| A21 | Old API client sends full save on multi-path well. Simulate interruption, stale revision, partial migration, rollback and restore from both archive generations. | Safe conflict, no flattening or partial publish, repeatable recovery and verified parity. |
| A22 | Normal single-path user and enhanced user in both themes. Test import preview, keyboard navigation, unsaved edits, deep links, pagination, filtered CSV/XLSX/PDF and print. | No extra mandatory clicks for conventional work, correct counts and permissions, complete export with readable grouping, no lost inputs. |

### Verification and release evidence

Run current repository CI equivalents in isolated environments. Confirm database URLs and backup paths are disposable before migration or tests. Never rely on a previous run's pass count. Starting commands from repository root are below.

~~~sh
git status --short
git rev-parse HEAD
(cd backend && alembic heads)
(cd backend && alembic upgrade head)
PYTHONPATH=backend python -m unittest discover -s backend/checks -p '*unittest.py' -v
(cd backend && python -m pytest -q)
(cd backend && python -m app.core.route_inventory)
(cd frontend && npm ci && npm run test:security && npm run build)
make graph
git diff --check
~~~

Include focused tests alongside test_rig_well, test_well_lifecycle, test_scoped_sub_activities_and_well_deletion, test_sow_adjustment, test_afe, test_daily_cost, test_well_progress, test_usage_reports, Mud, LIH, fuel, invoice, backup, reporting, RBAC and Operations suites. Add real PostgreSQL multi-session tests for path numbering, submissions, parent changes, allocations and approvals. Test browser workflows with synthetic fixtures. Validate bounded queries on a representative multi-year register. Compare latency and query counts with the recorded baseline.

Deliver a change map, API and schema documentation, user walkthrough, role matrix, migration and recovery runbook, tests mapped to A01–A22, sanitized reconciliation output, release notes and remaining risks. Update durable memory and generated inventories according to repository instructions. Record exact commands, environments, exit codes and failed/skipped IDs. Verify baseline failures separately. Previously observed failures in shared modules cannot be dismissed without independent evidence covering the affected workflow. Never weaken assertions to obtain a green result.

**Release gate.** No unexplained historical differences, new regression, unresolved access-control issue, uncertified migration, untested restore path or missing critical scenario can be called production-ready. Report incomplete items and retain an inactive compatibility mode. Actual data conversion, production enablement and deployment are separate operator decisions.
