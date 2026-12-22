# OpenCode implementation prompt

You are implementing the remaining WellSenseIQ remediation in praveen-christuraj/WellSenseIQ. Work from current origin/main in a clean local branch. Carry out the fixes and verification. Return a reviewable candidate and evidence. I will handle the GitHub push unless I explicitly authorize you to push. Do not deploy.

## Read before editing

1. Read AGENTS.md, .agent/README.md and .agent/memory/project.md, plus repository interface instructions for any UI work.
2. Read docs/reviews/final-remediation/checkup-bf06f68/README.md, FIX-PLAN.md and its three CSVs. Use the workbook for prior outcomes. Read docs/reviews/final-remediation/README.md, evidence/implementation-status.md and evidence/Tracker-working.csv for the original gates and requirements. Apply the new plan to remaining gaps. Follow these delivery and infrastructure limits over earlier push instructions.
3. Record origin/main and compare it with bf06f6805400f8f6d20588ad0ebed7bfd199b9ed. Preserve later changes. Map each task to current files, tests, expected outcomes and tracker IDs. Keep original evidence unchanged. Continue with implementation after this review.

## Hard boundaries

Do not change Docker Compose, overrides, any frontend/backend/database ports, images, PostgreSQL version, volumes, environment or deployment configuration. Use disposable PostgreSQL 18.6 and SQLite data only. Report the repository 19.0 versus earlier VM 18.6 discrepancy separately. Do not touch a live database, rewrite signed history or automatically migrate existing wells. Preserve organization isolation, permissions, audit, financial coverage rules, existing report audience, draft editing and Include Drafts behavior. No broad refactoring, test weakening, timestamp truncation, disabled constraints or invented funding.

## Execute in order

1. Reproduce all five failed names from backend-results.csv. Save before evidence. Recheck any already-fixed case and avoid duplicate edits.
2. Correct the Rig & Well bulk permanent-deletion ordering using safe owned-child cleanup and transactional rollback. Keep external dependency protections. Verify mixed batches, scope and unrelated records.
3. Diagnose three Daily Cost worksheet and one Operations block updated_at mismatches. Compare persisted rows, response and fresh reload by ID. Fix the proven cause and retain exact comparisons. Run the previously unreachable assertions through amendment and reload. Repeat on both engines.
4. Run A46 as one traceable PH → late MH → incident ST → funded costs → completion → export → read-only reopen → restore journey. Follow the ledger and decision rules in FIX-PLAN.md. Demonstrate where the USD 100 discrepancy arose. Resolve the USD 30 Common draft explicitly. Keep PH-only authority intact. Separate the USD 400 MH award fixture from the original USD 2,000 case. Include late chemicals, services, tangibles, shared funding and legacy wells. If a funding decision is missing, document it and continue independent work.
5. Exercise the nine workflow comparisons, actual survey parent tie-ins, branch-filtered summaries, studies, exports, section counts, metre conversion, 24-hour allocation, recovery, control matrix, real browser checks and Keploy coverage. Fix only demonstrated gaps within the plan. Preserve direct MH, unplanned ST and completion-only behavior.
6. Run the complete backend suite and frontend checks. Reconcile every historical name, all new tests and all release gates. Separate genuine failures, environment blocks and untested cases. The baseline was 665/670. Target all retained tests plus new regressions passing. Never equate a test percentage with release approval.

## Deliver

Provide the candidate SHA, changed files, root causes, before/after results per failure, exact commands, isolated database evidence, A46 reconciliation and restore evidence, updated tracker copy, API and browser coverage, security control dispositions, unresolved blockers and rollback steps. Verify the final diff leaves deployment files and ports untouched. Exclude secrets, private data, raw recordings, database files and build artifacts. Keep sign-off pending wherever mandatory evidence is missing. Do not stop at a proposed plan or after the five tests turn green.
