# WellSenseIQ comprehensive verification · c55be980

**Assessment date:** 2026-12-21 UTC  
**Audited checkout:** `c55be980e9808d4d1bd1f6c530ad0358e01ee0fe` on `arena/26cc15e3-wellsenseiq`  
**Scope:** verification only. No application source, tracked tests, deployment settings, PostgreSQL version, production data, or historical report was changed. This fresh package is separate from `verification-c64d530`.

## Production-readiness recommendation

**DO NOT APPROVE production release / do not grant verification sign-off.** The fresh full backend suite is `FAILED` (485 passed, 130 failed, zero skipped out of 615); substantial test cases did not reach intended behavior because current fixture setup hit lifecycle/policy prerequisites. The check cannot be represented as a clean regression. The supported required runtime (Python 3.12.16) was unavailable; execution took place on Python 3.11.2. PostgreSQL 18.6, authenticated API/Keploy replay, browser workflow/build, and frontend security suite were not run. Prior high-severity functional findings about Operations path attribution, wellbore geometry/annual counts and commercial funding/pricing have not been independently resolved in this commit. Do not infer resolution from version labels, matching migration identifiers, the full suite's 485 passes, or signed-out API responses.

## Fresh evidence inventory

- Full backend suite: **485 PASS / 130 FAILED / 0 skipped / 615 total**. Per-node CSV: `backend-tests.csv`; run notes: `Backend-regression-results.md`.
- Alembic inspection: local head is `f7a8b9c0d1e2`, whose ancestry includes `d1e2f3a4b5c6`; this is metadata only and does not prove equivalence with the unavailable historical audited commit.
- Current API coverage register: 832 operations, each remains `NOT RUN` for fresh authenticated functional coverage. No Keploy binary/test artifact found.
- Browser call-site inventory: 850 sites, browser verdicts remain `NOT RUN`. Chromium/browser and dependencies unavailable; `npm ci` refused Node 22.22.3 because package requires >=22.23.4 <23. No frontend `node_modules`, thus `node tests/security.mjs` failed to resolve TypeScript. This is an environment/setup block, not a passed security test.
- Database: Docker, `psql` unavailable. **No PostgreSQL check**; specifically, no substitute database version was used.
- Security, commercial, PH/MH/ST, Operations, API, browser and PostgreSQL findings remain as preserved in the prior evidence until directly retested under suitable fixtures. Their new-package verdicts are NOT RUN/BLOCKED where evidence was unavailable, not PASS.

## Key test observation

Many of the 130 test failures report the required casing-policy configuration or enhanced-writes mode was absent in test fixtures. That explains a probable setup/precondition failure mode but does not validate the assertions the tests intended to reach. Individual test results remain FAILED as observed and are not converted to passes. Several other failures are distinct (including migration test failures, a service count assertion, helper invocation mismatch, and engineering/operations assertions); inspect `backend-tests.csv` and the full-run XML checksum noted in `Backend-regression-results.md`.

## Provenance and limits

The earlier `verification-c64d530` package is preserved unchanged. Its historic artifacts remain context only; the baseline app Git object is unavailable locally, preventing a trustworthy source diff. The current API version and migration identifier matching the historical handoff do not establish source equivalence. No fresh browser/API/Keploy/PostgreSQL or domain-specific end-to-end reproductions were completed. Initial registers were created before execution and are retained; do not mistake their `NOT RUN` values for evidence gathered afterward.

## Recommended closure gates (verification criteria, not implementation instructions)

1. Repeat the complete backend suite using the pinned Python version and valid, documented synthetic fixture preconditions; preserve both raw original and diagnostic/setup-adjusted outcomes.
2. Execute the scoped security and migration tests, including export-at-cap row identity and grant-preservation checks, without treating SQLite-only migration limitations as application passes.
3. Run Operations identity preservation/filtering, equal-depth station grouping, commercial funding/AFE pricing, and PH/MH/ST geometry / metre attribution as authenticated synthetic workflows.
4. Execute all critical authenticated API contract checks and browser role/configuration/approval workflows; separate access-control rejection evidence from successful business behavior.
5. Verify schema upgrade/rollback and workflow behavior on **PostgreSQL 18.6 only**, using a disposable database and synthetic data.
6. Reconcile all requirement/security/settings/API/frontend registers to observed evidence; leave unresolved entries FAILED, PARTIAL, BLOCKED or NOT RUN as applicable.
