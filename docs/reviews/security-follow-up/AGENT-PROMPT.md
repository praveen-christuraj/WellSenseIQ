# Implementation prompt

Implement the WellSenseIQ security follow-up in [docs/reviews/security-follow-up/SECURITY-FIX-PLAN.md](./SECURITY-FIX-PLAN.md) in full. Read the entire plan before editing. Use current main as your baseline and follow the repository working agreement. Treat the original IT workbook and December remediation plan as historical references. My latest product decision below overrides their WSIQ-14/D6 recommendation.

Preserve the existing Report Builder draft workflow exactly. Saving an already published report may immediately update its live values and audience. Keep Include Drafts, its default, submission, validation, version history, sharing and existing save/publish behavior. Add regression tests. Do not introduce draft isolation or publication revision tables. Separately enforce WSIQ-03 using each viewer's own source permissions.

Finish the seven partial findings and D8 reset reviewer separation. Verify the five evidence-dependent findings and regression-test the remaining controls. Implement only outstanding work confirmed against current code. Do not change unrelated modules, well accounting, approval rules, tenant boundaries or existing data. Do not rewrite the historical audit documents.

Execute the plan in order, including migrations, focused tests, full backend tests, frontend security checks and build, PostgreSQL and image verification where available. Use isolated synthetic data. Do not deploy or modify live systems. Record unavailable evidence honestly and continue independent work.

Deliver one integrated change set ready for my single push. Do not push unless I explicitly authorize publication to a named branch. Provide the evidence report required by section 12, changed files, actual test results, migration and rollback instructions, permission impacts, storage and lease settings, and outstanding IT verification. Do not stop after producing another plan.
