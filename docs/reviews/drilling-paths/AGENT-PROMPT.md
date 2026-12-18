# Implementation prompt for WellSenseIQ

Copy the instructions below into the implementation agent. The [implementation plan](IMPLEMENTATION-PLAN.md) contains the authoritative scope and expected results.

---

Implement the WellSenseIQ physical well, drilling path and wellbore management enhancement end to end. Read `docs/reviews/drilling-paths/IMPLEMENTATION-PLAN.md` in full before editing. Treat its sections 1–11, delivery stages P0–P9 and acceptance scenarios A01–A22 as the implementation contract. This is an implementation request. Deliver working backend, migrations, client, reports, tests, operator tools and evidence. Do not stop after design or scaffolding.

## Establish the baseline

1. Read AGENTS.md, .agent/README.md, .agent/memory/project.md, design-system guidance, relevant repository skills, graph and the linked decision records. Preserve docs/operations-costing-decoupling.md.
2. Start on a dedicated implementation branch from the latest main or use the assigned implementation branch. Preserve unrelated work. Record the base SHA and compare against the plan's reviewed source. Verify current paths, permissions, schema head, API/client versions and existing changes. Keep this plan and prompt intact.
3. Before migrations or tests, ensure all database, file and backup targets are isolated and disposable. Capture pre-change tests and normalized fixture results. Inventory every section-size lookup, unique key, frozen baseline, adjustment pair, approval path, worksheet line, time aggregation, report join, backup dependency and client that could collapse paths or duplicate a total. Produce a traceability checklist against P0–P9 and A01–A22.

## Implement in dependency order

- P1–P3. Preserve existing Well IDs and drilling/completion lifecycles. Add stable PH, MH, ST and section identities, evidence events, dated rig assignments, policy history, the expandable well register, occurrence-aware configuration and revision approvals. Preserve conventional single-path behavior. Implement nested sidetracks with explicit parent section, incident and kick-off depths, provisional field evidence and independent approvals. No auto-merging by code.
- P4–P5. Support all AFE mappings, original/supplementary/replacement funding, SOW and immutable rates. Keep the daily header key. Add separately editable path worksheets and common cost distribution. Include Mud, LIH, rig fuel, invoices, reconciliation, analytics, exports and printing. Prove no repeated budgets, planned days, stock, billed time or charges. Keep currencies separate without approved conversion.
- P6–P7. Preserve one daily Operations report per current key and one chronological history. Attribute individual activities, programme items, revisions, survey runs, geometry and documents to the correct branch. Preserve classification, allocation and Slow Progress rules. Calculate fractions from exact time. Reject 25 hours on one physical drilling date. Retain emergency field history without bypassing finance approval.
- P8–P9. Deliver auditable registers, yearly activity and completion-cohort reports, separate permissions for financial panels, reversible historical group views, dry-run tools, migration reconciliation, backup/restore testing and rollback instructions. Keep all enhanced production writes off.

## Protect current users and records

Use additive typed relational storage. No JSON business columns. Keep permanent identifiers separate from disposable plan projections. Preserve original well codes, statuses, approved values, snapshots, dates, documents, rates, invoices, audit trail, prior trajectories and closed reports. Never reprice or infer execution from planned sections. Completion contributes zero drilling wellbores. Unknown history stays visible and pending verification. No implicit master-data creation or changes to existing production records.

Apply tenant isolation, existing permissions, approval separation and audit to every route, background task, import, export, report and deep link. Handle stale clients, concurrent edits, retries and partial failure. Do not connect Operations and Costing directly through foreign keys, service calls, table reads or synchronized writes. Do not change unrelated features, Docker/Compose, dependencies, infrastructure or security settings.

## Prove the result

For each stage implement tests and record which scenario IDs pass before proceeding to dependent work. Use SQLite and PostgreSQL fresh and populated upgrades, concurrent sessions and browser workflows. Rehearse migration twice and interrupt/restart it. Compare original and enhanced reads by original record, well, day, scope, AFE and currency. Test old and new archive restore, feature disablement and stale clients. Never accept unexplained drift or hide failures with changed expectations.

Run the exact applicable checks in section 11 and CI. Verify the full branch diff, generated route inventory and graph. Deliver the change map, role matrix, user guide, runbook, evidence report and outstanding risks. Update durable project memory only for implemented decisions. Keep a status for every P stage and A scenario. Include commands, actual counts, skipped/failed IDs, before/after comparison, assumptions and limitations. Separate pre-existing failures from regressions using the same base and environment.

Continue through all feasible work. If context resets, resume from the recorded checklist. Where a genuine policy conflict affects irreversible history or accounting, leave that action disabled, state the precise decision needed and continue unaffected work. Do not invent approvals, claim production readiness with missing proof or silently narrow scope. Leave a reviewable branch with coherent commits. No remote publication, direct main push, live migration, grouping, quota adjustment, deployment or production activation unless separately authorized.
