# PostgreSQL 18.6 verification

Tested commit c64d530fffbf308f0201765d08ff391c876d472c. Local Docker image postgres:18.6-alpine3.24, isolated ephemeral container with memory-backed storage and random loopback port. Server version was checked before running the suite, using both SHOW server_version_num (180006) and SHOW server_version (18.6). No application container, deployment volume or production data was used.

| Check | Result and evidence |
|---|---|
| Fresh schema | Passed. Alembic upgraded the empty pristine database through f7a8b9c0d1e2 (head). |
| F01 / F02 populated rehearsal | Passed for the regression fixture. On sample, the unmodified backend/tests/test_schema_migration_r311.py upgraded to f3a9c1e24b78, inserted one well with two existing sections, and upgraded to head twice. All four tests passed. |
| A01 / A21 mapping subset | One completed repair batch examined one well with no extra paths or instances created by the forward repair. Historical mapping left one MH-01, two distinct linked occurrence IDs and codes WB-001, WB-002. |
| SOW and model alignment | The scoped metadata check passed for the five tables selected by the suite. The ORM round-tripped SOW rate 1,250 and quantity 8 days. No whole-schema identity claim. |
| F28 / A45 restore subset | Native pg_dump custom format from sample followed by pg_restore --exit-on-error to an empty restored database. Compared row_to_json text multisets by table, including duplicate counts. All 25 rows matched across 212 public tables. Head remained f7a8b9c0d1e2. WB-001 remained 0–1,000, WB-002 remained 1,000–3,000. SOW rate and days unchanged. |
| W12 concurrent first save | Direct call to backend/app/api/drilling_paths.py update_rollout, two independent database sessions synchronized with a barrier, same synthetic user. Unassigned fixture user received two 403 responses and no settings row. After linking the fixture's owner role on the restored copy, two submissions with explicit null expected_updated_at and competing read-only/management modes yielded one success and one 409 ROLLOUT_STALE. One settings row and one wellbore_rollout audit remained. This confirms one same-owner two-session race. |

## Limits and actions

The old remediation evidence harness at docs/reviews/drilling-paths/remediation/evidence/PG18.6-HARNESS.md expects b41f7c9d2e63 on restore. Two later revisions now follow that revision. Derive the expected single head from the pinned checkout. The migration fixture relies on test order, so run the entire module in its current order or move the two upgrades into shared setup before independent test selection.

A native restore does not establish application backup, retention, scheduling or restore UI behavior. No frozen plan targets, production-scale records, verified advance history or consolidated costs were present in this fixture. Repeat recovery with those before closing F28/A45. The W12 case does not establish simultaneous correction approval, duplicate occurrence creation or ST lineage serialization under F29/A43. Run those separately. The suite reported one Alembic path separator deprecation and four SQLAlchemy noload deprecation warnings.

## PostgreSQL workflow baseline

In another disposable database named workflow, the unmodified drilling and remediation suites were started together with --maxfail=4 and the TEST_DATABASE_URL override. The run stopped on the first four drilling tests. These four failures are an additional database run of the same tests, not four distinct product bugs.

- A23 returned 409 during PH configuration at tests/test_drilling_paths.py:299 because the workspace had no enhanced writes enabled.
- A24, A25 and A05 returned 422 in _enable_enhanced at tests/test_drilling_paths.py:239. The helper requested enhanced_writes alone without enabling enhanced_reporting.
- The remaining cases did not execute in this PostgreSQL run. Correct the fixture preconditions before interpreting those cases as engineering results. Keep explicit disabled and read-only mode tests.

The disposable container was stopped following the audit. No changes were made to repository files, deployment configuration or production databases.
