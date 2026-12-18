# Implementation prompt for WellSenseIQ · Revision 2

Copy the instructions below into the implementation agent. The [implementation plan](IMPLEMENTATION-PLAN.md) contains the authoritative scope and expected results.

---

Implement the WellSenseIQ physical well, drilling path and wellbore management enhancement end to end. Read `docs/reviews/drilling-paths/IMPLEMENTATION-PLAN.md` in full before editing. Treat its sections 1–11, delivery stages P0–P9 and acceptance scenarios A01–A46 as the implementation contract. This is an implementation request. Deliver working backend, migrations, client, reports, tests, operator tools and evidence. Do not stop after design or scaffolding.

Use the current Revision 2 of both documents. Confirm the plan contains §§4.5–4.7, 5.4–5.6, 9.4 and A46. The original 22 scenarios remain required alongside the 24 additions. These rules supersede conflicting earlier examples and the old feet conversion convention for new engineering calculations.

## Establish the baseline

1. Read AGENTS.md, .agent/README.md, .agent/memory/project.md, design-system guidance, relevant repository skills, graph and the linked decision records. Preserve docs/operations-costing-decoupling.md.
2. Start on a dedicated implementation branch from the latest main or use the assigned implementation branch. Preserve unrelated work. Record the base SHA and compare against the plan's reviewed source. Verify current paths, permissions, schema head, API/client versions and existing changes. Keep this plan and prompt intact.
3. Before migrations or tests, ensure all database, file and backup targets are isolated and disposable. Capture pre-change tests and normalized fixture results. Inventory every section-size lookup, unique key, frozen baseline, adjustment pair, approval path, worksheet line, time aggregation, report join, backup dependency and client that could collapse paths or duplicate a total. Produce a traceability checklist against P0–P9 and A01–A46.

## Implement in dependency order

- P1–P3. Preserve existing Well IDs and drilling/completion lifecycles. Add stable PH, MH, ST and section identities, evidence events, dated rig assignments, policy history, the expandable well register, occurrence-aware configuration and revision approvals. Preserve conventional single-path behavior. Implement nested sidetracks with explicit parent section, incident and kick-off depths, provisional field evidence and independent approvals. No auto-merging by code.
- P4–P5. Support all AFE mappings, original/supplementary/replacement funding, SOW and immutable rates. Keep the daily header key. Add separately editable path worksheets and common cost distribution. Include Mud, LIH, rig fuel, invoices, reconciliation, analytics, exports and printing. Prove no repeated budgets, planned days, stock, billed time or charges. Keep currencies separate without approved conversion.
- P6–P7. Preserve one daily Operations report per current key and one chronological history. Attribute individual activities, programme items, revisions, survey runs, geometry and documents to the correct branch. Preserve classification, allocation and Slow Progress rules. Calculate fractions from exact time. Reject 25 hours on one physical drilling date. Retain emergency field history without bypassing finance approval.
- P8–P9. Deliver auditable registers, yearly activity and completion-cohort reports, separate permissions for financial panels, reversible historical group views, dry-run tools, migration reconciliation, backup/restore testing and rollback instructions. Keep all enhanced production writes off.

## Implement the following critical workflows across the stages

### 1. PH, MH and ST

Allow conventional MH, PH only, and PH with MH planned together. PH alone is sufficient to configure, estimate, submit, approve, start operations and post eligible costs. No dummy MH or hidden MH allowance. While PH is active, provide Add Main Hole through the existing plan adjustment and approval workflow. Preserve PH scope status, original configuration, time, spud, financial baselines, history and active reporting. Compare against the latest approved full scope, handle concurrent changes and retain unmodified paths.

ST is always initiated in response to actual field circumstances after parent drilling has begun. Prevent advance ST creation everywhere including direct APIs, original plans, proposals before execution, templates, imports and copies. Require documented decision time, physical parent, originating section, incident and kick-off information. Preserve an unplanned origin forever, including after an approved recovery target, SOW or new AFE. Record urgent activity without inventing funding or geometry. Historical grouping requires review. An ST never automatically determines time classification.

### 2. Engineering quantities and units

Implement one authoritative conversion contract throughout the application. One international foot is exactly 0.3048 m. Preserve raw input, unit, reference, precision and conversion version. Convert once, aggregate before rounding and return final engineering values in metres. Sweep all backend and browser helpers, validation, imports, reports, print, charts, survey tools, dashboard labels, calculators, AI guidance and tests, including existing 3.281 assumptions. Preserve commercial rate denominators, nominal inch sizes, currencies and issued historical evidence. Never reprice an existing contract. Keep exact and legacy comparisons explained.

Track original planned, first authorized path target, latest approved, pending, verified actual, remaining and variance in metres. Keep final MD, TVD, current depth, physical new length and enlargement separate. Use verified interval identities, union overlaps on the same physical path, exclude inherited portions, repeated passes, trips and pure reaming from new metres, and count genuine new branches independently. Never generate physical progress from daily cost lines, plan rows or repeated surveys. Reproduce the §4.7 worked example exactly.

### 3. Synchronize configuration, planning, AFE and costing

Trace the entire dependency chain through Well Configuration, Plan Adjustments, AFE Management, AFE Estimation, AFE SOW Adjustments, Daily Cost Register, worksheets and all reporting consumers. Use stable occurrence and revision IDs, effective dates, frozen original estimates, explicit draft rebase previews and a shared commercial resolver. Preserve distinct engineering approval, commercial authority and incurred usage. Make unresolved coverage, superseded rates and stale versions visible. Never silently overwrite a submitted estimate, rate lock, original budget, closed sheet or historical report.

Support same-AFE and separate-AFE pathways. Expose original, pending and effective amounts, actuals, outside-allowance subsets and remaining balances with drill-through. Apply authorized revisions only once. Resolve updates, rejection, void, backdating and concurrency. Run the exact five-step §5.6 walkthrough across the real UI and API and reconcile the $2,000 effective, $500 actual and $1,500 remaining example.

### 4. Resolve the new-mud-chemical problem end to end

Reproduce on an eligible conventional well as well as a multi-path well. Distinguish the AFE submission/approval dates from the first Daily Cost well catalogue lock and each AFE baseline. Inspect _ensure_rate_baseline, _ensure_afe_baseline, _normalise_catalogue_line, _service_rate_or_422, refresh_service_rates, optionsForKind, hasLockedRate, DailyCostSheet bulk/set paths and import logic. Do not fix only the dropdown.

Accept eligible newly added services, chemicals, other consumables and tangibles after AFE submission, review and approval or after sheets exist. Do not require resetting the AFE, reclassifying Planned work as UPA/NPT, replacing the original catalogue snapshot, or forcing an override solely because the item is new. Preserve existing scope, permissions, provider, accounting and submission controls.

Apply §5.5 rate precedence. Use the eligible dated catalogue revision and transactional supplemental snapshot for missing locked items. A category allowance sets the budget, never the item price. Where no service tariff exists use a permitted documented rate or retain usage pending resolution. Keep pricing, budget status and activity classification independent. Handle FX, UOM, attempted future pricing, actual costs exceeding an allowance, approvals and subsequent master price edits. Never silently skip, zero-price or double-post a line.

Verify selection through single-line, advanced, bulk, paste, import, costing sets, copy, amendments and direct API. Test adding a new mud chemical while a locked sheet is open. Eight bags at $12.50 must save as $100, retain $100 after the price changes to $15, appear in the register and print, consume the correct category allowance once or be visible outside allowance, and leave the original budget unchanged.

## Protect current users and records

Use additive typed relational storage. No JSON business columns. Keep permanent identifiers separate from disposable plan projections. Preserve original well codes, statuses, approved values, snapshots, dates, documents, rates, invoices, audit trail, prior trajectories and closed reports. Never reprice or infer execution from planned sections. Completion contributes zero drilling wellbores. Unknown history stays visible and pending verification. No implicit master-data creation or changes to existing production records.

Apply tenant isolation, existing permissions, approval separation and audit to every route, background task, import, export, report and deep link. Handle stale clients, concurrent edits, retries and partial failure. Do not connect Operations and Costing directly through foreign keys, service calls, table reads or synchronized writes. Do not change unrelated features, Docker/Compose, dependencies, infrastructure or security settings.

## Prove the result

For each stage implement tests and record which scenario IDs pass before proceeding to dependent work. Use SQLite and PostgreSQL fresh and populated upgrades, concurrent sessions and browser workflows. Rehearse migration twice and interrupt/restart it. Compare original and enhanced reads by original record, well, day, scope, AFE and currency. Test old and new archive restore, feature disablement and stale clients. Never accept unexplained drift or hide failures with changed expectations.

Run the exact applicable checks in section 11 and CI. Verify the full branch diff, generated route inventory and graph. Deliver the change map, role matrix, user guide, runbook, evidence report and outstanding risks. Update durable project memory only for implemented decisions. Keep a status for every P stage and A scenario through A46. Include an application-wide unit inventory, AFE state/price decision matrix, before/after evidence for the new chemical and the §5.6 reconciliation by path, header and AFE. Include commands, actual counts, skipped/failed IDs, before/after comparison, assumptions and limitations. Separate pre-existing failures from regressions using the same base and environment.

Continue through all feasible work. If context resets, resume from the recorded checklist. Where a genuine policy conflict affects irreversible history or accounting, leave that action disabled, state the precise decision needed and continue unaffected work. Do not invent approvals, claim production readiness with missing proof or silently narrow scope. Leave a reviewable branch with coherent commits. No remote publication, direct main push, live migration, grouping, quota adjustment, deployment or production activation unless separately authorized.
