# Stage 5 — PostgreSQL 18 release rehearsal

The starting revision was `e181877b7ff62da3c3686622382902055cfcecf1`. This report covers that revision plus the corrective changes committed with this file. The PostgreSQL image was `postgres:18.6-alpine3.24`. All data was synthetic. No VM access, live data, deployment, port changes or database engine changes were needed. API version 0.52.0 and Alembic head `e28a3bf7219d` are unchanged.

## Findings and fixes

| Finding | Corrective action | Evidence |
| --- | --- | --- |
| A populated workspace stopped at migration `c8d3e5a71b42`. PostgreSQL inferred conflicting text and varchar types for the repeated permission ID. | Give the ID an explicit SQL type when seeding role permissions. | Fresh restore of the pre-upgrade dump followed by upgrade to head succeeded. The seeded owner received eight role assignments. The editor received zero. |
| A range filter compared a SQL date with a varchar. | Bind native date and UTC datetime values for PostgreSQL filters and legacy key checks. Handle boolean comparisons independently. | Manual row and date-range tests, composite-key tests and both true and false filters passed. |
| A JSON number was rounded by driver decoding before conversion. The verifier compared against the same rounded float. | Read the database JSON text and parse decimal tokens directly into Decimal during conversion and verification. | The original value 123456789012345.12345678 became 123456789012345.12000000 before the fix. Afterward all eight places matched. A deliberate change to .12 triggered a discrepancy. Rollback restored parity. |
| The application archive stored Python dictionary display strings. Restore validation passed but row JSON became a scalar string. | Transfer JSON as database text, validate it on restore and bind it to the native column type. Refuse malformed legacy payloads. | PostgreSQL application dry run and committed restore returned identical records. SQLite checks cover nested types, decimal text, mapping arrays, SQL null and refusal of old Python display strings. |
| One workflow test executed SQLite PRAGMA on PostgreSQL after a successful restore. | Keep the SQLite check and assert task/event referential integrity within workspaces on PostgreSQL. | The corrected PostgreSQL test reran against an isolated database. |

## Migration and recovery evidence

- Upgraded an empty database to `b53a78f42e1d`. Seeded two organizations, owner and editor roles, one rig, block and well, completed drilling, completion under final review, two live historical rows and one deleted row. Included a legacy well link, padded codes, nullable and zero amounts, booleans and leap-day dates. Captured a PostgreSQL custom-format dump before upgrade.
- Restored the pre-upgrade dump into a fresh database and applied the corrected migrations. Verified two lifecycle observations, one historical closeout, unchanged statuses and retained source JSON. Converted the pilot with a page size of one. Three records produced eleven populated cells. Reapplying converted zero records. A separate verification detected deliberate precision drift.
- Created a workspace archive, changed live data in the disposable database, verified dry-run rollback and committed a restore. Compared the complete rows of datasets, columns, row headers, cells, wells, transitions and closeouts before and after. The second workspace survived. The application plan included all ten custom dataset tables and both closeout tables. Some tables were empty in this fixture.
- Used PostgreSQL 18 `pg_dump -Fc` and `pg_restore --exit-on-error` on the migrated database into a separate database. Checked row counts, numeric parity, lifecycle history, closeout count and editor permissions there.
- Two independent sessions submitted changes to the same loaded revision. Exactly one committed revision 2. The other received HTTP 409. This tests row edit contention, not sustained multi-user throughput.

## Load observations

Single runs on shared cloud hardware. Both registers had 60 defined numeric fields. Filtered field 1 at or above 1, sorted descending and requested 50 rows. Timings exclude browser rendering and network delivery. Export checks read and summed the first column of each generated file.

| Register | Populated cells | Result rows | Field 1 sum | Grid | CSV | XLSX |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 10,000 rows, 5 filled fields | 50,000 | 9,902 | 500100.51 | 0.541 s | 7.169 s | 16.505 s |
| 1,000 rows, 60 filled fields | 60,000 | 902 | 4965.51 | 0.104 s | 3.094 s | 5.293 s |

Both formats matched the expected counts and decimal sums. The printable source accepted 1,000 records and refused a larger result. PostgreSQL EXPLAIN ANALYZE showed indexed row/column cell lookups with a top-N sort. The page statements took 381.163 ms and 20.880 ms respectively. The sparse query scanned row headers and performed repeated cell lookups. Measure again with production-like distributions before enabling large workloads. The 250,000-row, 15-million-cell limit, peak memory, concurrent large exports and gateway timeouts remain unverified.

## Before the VM rollout

1. Record the installed revision. Take a native PostgreSQL backup and restore it to an isolated database. Retain the pre-upgrade backup. Older application archives containing Python display strings can fail validation. Obtain a fresh backup from intact source data if needed. Never rely solely on an old archive or use an older application reader for new archives.
2. Run a single migrator with other writers paused. Parallel test fixtures rebuilding entire schemas exhausted the shared lock pool on a default PostgreSQL cluster. Isolated reruns resolved that contention. No production tuning change is prescribed.
3. Follow [Stage 3](STAGE-3.md) and run the read-only verifier first. Already applied migrations do not rerun. The new verifier reports existing drift and does not automatically overwrite previously migrated values. Investigate mismatches against original workbooks and verified backups before any approved repair.
4. Deploy matching frontend and backend versions. Pilot an authorized dataset, verify restricted access and [reporting publication](../../backdated-records-powerbi.md), reconcile AFE and cost totals by currency, and check exports, printing and the recovery screens on the target environment.
5. Stop rollout on any parity failure, denied-write bypass, unexpected grant or restore discrepancy. Preserve the additive schema and investigate on a disposable copy. Never downgrade through signed closeouts or typed records. VM-specific approval and the final production switch remain separate.

## Repeating the focused checks

These fixtures **drop and rebuild database tables**. Use only a newly created disposable PostgreSQL database. Run from `backend` with `DATABASE_URL` and `TEST_DATABASE_URL` both pointing to the disposable database. Run each command separately and in sequence. Never reuse the migration rehearsal database as the test database.

```sh
python -m pytest -q tests/test_custom_data.py -k 'starter_templates or manual_rows or backfill or paste or reporting or replacement_is or composite_business or report_sum or import_preview or exact_decimals or parallel_grid'
python -m pytest -q tests/test_well_lifecycle.py -k 'stale_transition or transitions_stay or closed_scope or step_forward or moves_cannot'
python -m pytest -q tests/test_daily_cost.py -k 'forecast_states_follow or closeout_separates'
python -m pytest -q tests/test_backup.py -k 'round_trip or writes_a_readable or another_workspace or two_people or uncompressed_backup'
python -m pytest -q tests/test_cost_intelligence.py -k 'not (section_4_2 or synthetic or completed_scope or final_review or recurring_classification)'
```

For the SQLite and calculation checks use a clean shell with both database variables unset.

```sh
python -m pytest -q tests/test_cost_intelligence.py -k 'section_4_2 or synthetic or completed_scope or final_review or recurring_classification'
python -m pytest -q tests/test_closeout_funding.py tests/test_restore_preservation.py
```

The selections consolidate separate runs and retries. No full-repository suite, production load test, browser acceptance pass or external BI connection was performed in this stage. The Stage 4 frontend build was unchanged. Stage 5 changed backend code, tests and documentation only.

## Results across focused runs

| Area | Passed |
| --- | ---: |
| PostgreSQL 18 Backdated Records, including a parallel edit race | 11 |
| PostgreSQL 18 well lifecycle | 5 |
| PostgreSQL 18 daily cost forecast and closeout | 2 |
| PostgreSQL 18 backup and workflow recovery | 6 |
| Cost Intelligence with PostgreSQL fixtures | 12 |
| Cost Intelligence with SQLite fixtures | 8 |
| Closeout funding calculations | 4 |
| SQLite archive preservation | 5 |
| **Distinct tests passed** | **53** |

No selected test remained failed or blocked after corrections and isolated retries. These totals count each test once. The migration rehearsal, dump restore, application record comparisons, deliberate corruption probe and export benchmarks are additional checks. The evidence supports a controlled pilot, subject to backup rehearsal and verification against the installed data.
