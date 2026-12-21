# IT security control verification at c64d530

The original WellSenseIQ_review.xlsx Findings sheet contains 27 entries. Its SHA-256 is cc5b050cf4aca6ed2f9cfb174042eecdf72efdd7fdbaa65300b78d0c79e25d86. The accompanying security.csv tracks every original ID, severity and title to the numbered lines of docs/reviews/wellsenseiq-security-review-remediation-plan-2026-12-05.md, the sections in docs/reviews/security-follow-up/SECURITY-FIX-PLAN.md, prior IMPLEMENTATION-REPORT.md dispositions and current evidence. Source paths start at backend/app unless a repository prefix is shown. The historical column is not a fresh sign-off.

## Confirmed data quality defect · WSIQ-15

The audit export counts matching events, writes and commits its own matching export event, then selects the newest matching records up to the cap. With an isolated test_audit.py fixture and a single recorded login, a default unfiltered export produced two data rows in order, export and login. A second export using a simulated two-row limit returned export and export. The original login was dropped despite being in the two-row selection before the export. Both responses were HTTP 200. The first observation used the original code. Only the boundary simulation changed AUDIT_EXPORT_CAP in test process memory from 250,000 to 2. A subsequent independent SQLite run at the real 250,000-row cap returned HTTP 200 with 249,994 filler events, two exports, one login and only three of the four midnight markers. Marker 0 was missing. The next over-cap export returned 422. The separate WAT-filtered request correctly returned markers 2 and 1. The audit grant regression failed at an unsupported SQLite constraint downgrade, before grant verification.

Use a consistent read snapshot for count and data, keeping the export event persisted separately. Preserve explicit over-limit handling. Verify row identity at the exact cap, cap plus one, filtered exports, WAT day boundaries and concurrent event creation.

## Test scope

Used an isolated git archive of c64d530, disposable SQLite test fixtures and synthetic accounts. npm run test:security passed the TypeScript CSV, XLSX, import-limit, delayed refresh and offline sign-out assertions in Node. Backend test results below cover only completed suites listed in security-tests.csv. Report Builder, backup, audit, assistant, security and recovery are the target suites. Repeated tests across audit sections must be deduplicated before computing totals.

Backend named cases completed in this section — 144 total, 143 passed, 1 failed, 0 errors, 0 skipped.

These regression cases do not independently certify production. WSIQ-01 and WSIQ-02 remain the highest-priority IT acceptance items. Match runtime role grants and restored workspace relationships against the isolated PostgreSQL results and the actual deployment runbook. Require external evidence where indicated. WSIQ-14 remains the owner's explicit product choice. Neither live user accounts nor customer archives were used.
