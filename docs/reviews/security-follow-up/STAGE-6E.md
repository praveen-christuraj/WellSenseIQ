# Stage 6E integrated regression verification

Application baseline `df4c5e42718f7619ea6ba7ab711706903452f5de`. Stage 6E changes only regression checks and evidence. No production data, VM, Android app, service port, image or database revision changed during this stage.

## Results

| Check | Result |
|---|---|
| Backend inventory | 778 distinct cases in 75 modules |
| First pass, four separate SQLite databases | 766 passed, 1 failed, 9 setup errors, 2 PostgreSQL-only skips |
| PostgreSQL 18.6 | 9 passed, including both SQLite skips and 7 cross-database checks |
| Corrected group | 48 passed across the five affected modules |
| Final coverage | All 778 cases have passing evidence across runs |
| Standalone Operations | 20 passed after correcting the version check and Alembic invocation |
| Frontend | Security script, five offline workflows and production build passed |

[Case-level results](STAGE-6E-RESULTS.csv) identify the first run, PostgreSQL checks and corrected group separately. A dash means the case was outside that run. The inventory was matched by test name, including parameterized variants. The CSV replaces raw parameter values with case numbers in sorted node-ID order. The first pass and targeted reruns are separate runs. The result does not establish that every possible module ordering passes. All 52 failing or errored test names from the 741-case review of `2bbf4d6` have passing coverage, including their split variants. The current suite includes 101 security tests.

## What surfaced

- The Operations check required 0.44.0 although both ends use 0.52.0. The updated check retains 0.44.0 as the minimum, verifies the web requirement against the API and invokes Alembic with the Python interpreter running the tests. The inventory and JSON-column assertions still run.
- The late Main Hole authority test supplied only one of two Pilot Hole sections in a preceding unrelated revision and omitted occurrence identities. Approval correctly rejected the inconsistent baseline. The fixture now retains both occurrences, verifies eight signed PH days and checks the five-day MH addition produces thirteen days. Missing, pending, void, unrelated and replay checks remain in place.
- All nine Usage Reports cases passed separately. In sequence a preceding SOW fixture left a self-referencing sidetrack parent link. SQLite enforced RESTRICT during the next schema reset. The fixture now detaches only its own link during test teardown. Foreign keys remain enabled. A focused 16-case sequence also passed.

## PostgreSQL rehearsal

A disposable PostgreSQL 18.6 instance exercised the populated Alembic chain from `f3a9c1e24b78` and the SOW scope round trip. In the disposable instance we returned one revision to `a8413f2bd970`, added a synthetic Daily Cost sheet and unplanned section, then used pg_dump and pg_restore into a separate database. Two upgrades there reached `b74d2c1e905f`. Before and after comparisons matched for one well/currency subtotal pair (123.456 and 7.891), one depth pair (12.345 and 678.901 m), one path, two section instances, one AFE identifier and code, and eleven role-permission pairs. All 403 numeric column definitions matched the ORM. The independent owner grant and concurrent grid revision tests passed on PostgreSQL.

This exercised synthetic data only. Run the [Stage 6D preflight](STAGE-6D-DAILY-COST.md) against the actual deployment data before rollout. Any incompatible historical values still block the conversion.

## Reproduction and limitations

Use isolated test databases. Tests reset schemas. Run pytest collection and compare the node IDs with the CSV. For the initial run, execute the modules of each CSV group in alphabetical order in one pytest process per group with separate database and backup paths. For the corrected sequence run from backend with a fresh disposable SQLite database.

~~~sh
python -m pytest -q tests/test_remediation_r311.py tests/test_sow_adjustment.py tests/test_sow_migration_guards.py tests/test_unplanned_cost_precision.py tests/test_usage_reports.py
~~~

From the root run the Operations checks with `PYTHONPATH=backend python -m unittest discover -s backend/checks -p '*unittest.py' -v`. In frontend run `npm run test:security`, the esbuild/Node checks described in each tests/*.jsx file, and `npm run build`. The offline checks cover AFE funding, Daily Cost, Operations attribution, SOW cover and wellbore management. Vite still warns about the Node-only workbook fallback and large chunks. Dependencies were already installed. No hosted CI, live browser/API session, VM deployment or release-image clearance was performed. Stage 6F and the deployment data preflight remain open.
