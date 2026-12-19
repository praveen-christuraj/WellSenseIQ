# Command log — Revision 3.1 remediation

Every command in this file was executed in the working checkout on the date shown.
Output is kept beside this file in `logs/`.

The three long-running outputs (the two full-suite runs and the route inventory) are
stored as **reduced** transcripts — the unedited pytest summary line, every
non-passing node id and the distinct error signatures, plus the head and tail of the
inventory — because the raw streams are several megabytes each and would bury the
review. The reductions are mechanical: a script selected lines, it did not retype a
number.

Environment of record:

| Item | Value |
| --- | --- |
| Repository | `praveen-christuraj/WellSenseIQ` |
| Branch | `arena/3afe4c57-wellsenseiq` |
| Python | 3.11.2 (`/tmp/venv`) |
| SQLAlchemy | 2.1.6 |
| Alembic | 1.20.1 |
| PostgreSQL applied | **not available in this sandbox** — see `PG18.6-HARNESS.md` |

## f01-f02-f27-schema-and-migration

```bash
cd backend
DATABASE_URL="sqlite:////tmp/legacy.sqlite3" alembic upgrade f3a9c1e24b78
python -m pytest -q tests/test_schema_migration_r311.py
```

Result: `4 passed`. Log: `logs/pytest-schema-migration.txt`.

What it proves, in order: a database populated *before* the runaway drilling
revision upgrades to a single head; the second `upgrade head` changes nothing;
the forward repair records one completed batch and creates no duplicate path or
occurrence; the blocked `boolean = 0` predicate is gone from both revisions; the
two SOW scope tables (and the other affected tables) show **zero** metadata
differences and round-trip both child collections with their side, pair, unit
rate and quantity.

## f03-f06-f07-f08-f09-f13-f14

```bash
cd backend
python -m pytest -q tests/test_remediation_r311.py
```

Result: `8 passed`. Log: `logs/pytest-remediation.txt`.

Scenario coverage:

| Test | Requirement |
| --- | --- |
| `test_f03_identity_is_never_duplicated_borrowed_or_moved` | duplicate / unknown / moved occurrence refused 422, tree unchanged, reorder keeps identities |
| `test_f06_partial_correction_converts_once_and_keeps_raw_input` | 100 ft → 274.320 m, 1,100 ft → 304.800 m, raw input retained, mixed units |
| `test_f07_pending_rejected_and_withdrawn_proposals_preserve_approved_metres` | pending/rejected/withdrawn never certify; replay and superseded corrections 409; as-of reads reproduce history |
| `test_f08_range_maths_survives_empty_trips_and_nesting` | union/difference/outside arithmetic with empty, duplicate, nested and random ranges |
| `test_f08_zero_length_trip_does_not_crash_the_rollup` | 120–120 trip no longer raises |
| `test_f09_late_mh_requires_a_real_approved_revision` | missing/blank/unknown/pending/void/wrong-path references refused; one activation; MH exists once |
| `test_f13_pending_proposal_is_reported_as_a_separate_delta` | pending 1,000 / delta −2,000 from a real draft revision, void clears it |
| `test_f14_plan_revision_validates_each_path_independently` | PH 0–1,000 + MH 0–3,000 accepted, reversed pair on one path refused, duplicate occurrence refused |

## drilling-paths-suite

```bash
cd backend
python -m pytest -q tests/test_drilling_paths.py
```

Result: `9 passed`. Log: `logs/pytest-drilling-paths.txt`. Covers A05, A23,
A24, A25, A27/A28, A30/A32 and A31 alongside the path lifecycle.

## acceptance-scenarios

`tests/test_drilling_paths.py` and `tests/test_schema_migration_r311.py` carry the
named acceptance scenarios listed in `results.csv`. The per-scenario state is the
`Status` column of `results.csv`; nothing in this section is claimed beyond it.

## register-validation

```bash
python docs/reviews/drilling-paths/remediation/evidence/build_register.py
python docs/reviews/drilling-paths/remediation/evidence/validate_register.py
```

Result: `register OK — 84 rows`. Log: `logs/validate-register.txt`.

The validator enforces the reviewed 84-row ID set and order, the five allowed
statuses, an unmodified requirement text per row, a tested SHA that equals this
checkout, an existing evidence file and named tests for every `Pass`, and a
blocker note on every other row.

## alembic-head

```bash
cd backend
alembic heads
alembic current
DATABASE_URL="sqlite:////tmp/mig_test.sqlite3" alembic upgrade head
DATABASE_URL="sqlite:////tmp/mig_test.sqlite3" alembic upgrade head
```

Result: one head (`b41f7c9d2e63`), second upgrade a no-op. Log: `logs/alembic.txt`.

## domain-checks

```bash
cd backend
PYTHONPATH=/home/user/WellSenseIQ/backend python -m unittest discover -s checks -p '*unittest.py' -v
```

Result: `Ran 20 tests ... OK`. Log: `logs/checks.txt`.

Include: `backend/checks/operations_accounting_unittest.py::test_alembic_round_trip_and_clamp`
now runs `alembic upgrade head`, `downgrade -1` and `upgrade head` against a
disposable SQLite database and passes. Two defects were found and fixed to get
there: the runaway drilling revision (F01) and a downgrade that rebuilt the plan
revision table while an index still named a dropped column.

The check shells out to `.venv/bin/alembic` relative to the repository root; in
this sandbox the throwaway environment lives in `/tmp/venv`, so a two-line shim at
`.venv/bin/alembic` was used (untracked, `.venv` is ignored). The same command
passes unchanged in a normal checkout.

## related-suites

```bash
cd backend
python -m pytest -q tests/test_supplemental_rates.py tests/test_depth_and_usd_standardization.py
python -m pytest -q tests/test_sow_adjustment.py
python -m pytest -q tests/test_well_lifecycle.py tests/test_well_progress.py
```

Results, compared with the same commands on a pristine worktree of the base
commit:

| Suite | Base | Candidate |
| --- | --- | --- |
| `test_supplemental_rates.py` + `test_depth_and_usd_standardization.py` | 1 failed, 4 passed | **5 passed** |
| `test_sow_adjustment.py` | 2 failed, 6 passed | 2 failed, 6 passed (same two, pre-existing casing-policy 409s) |
| `test_well_lifecycle.py` + `test_well_progress.py` | 15 failed, 6 passed | 15 failed, 6 passed (identical set) |

The supplemental suites previously passed a placeholder `plan_adjustment_id`
(`pa-sup-mh`), which F09 now refuses; the test was rebased to record and approve a
real revision through a second, distinct approver user, which is the correct
workflow. Logs: `logs/pytest-related-suites.txt`.

## route-inventory

```bash
cd backend
PYTHONPATH=. python -m app.core.route_inventory
```

Result: exit 0, `"violations": []`. Log: `logs/route-inventory.txt`.

## static-checks

```bash
make graph          # python3 .agent/tools/graphify.py -> 599 files, 2590 imports
git diff --check    # no whitespace errors
```

Logs: `logs/make-graph.txt`, `logs/diff-check.txt`.

## full-suite

```bash
cd backend && python -m pytest -q
```

Candidate and baseline logs: `logs/pytest-full-candidate.txt`,
`logs/pytest-full-baseline.txt`. The baseline was taken on a pristine worktree of
the base commit so the comparison is like for like.

## frontend

```bash
cd frontend && npm ci --no-audit --no-fund
```

**Blocked**: this sandbox runs `node v22.22.3` and `frontend/package.json` requires
`>=22.23.4 <23`, and Node 22.23.4 cannot be fetched from the permitted hosts. Log:
`logs/frontend.txt`. No frontend source was modified by this wave, so
`npm run test:security` and `npm run build` were not exercised here; they must be
run in CI before the release decision.

## pg186

**Blocked** — no PostgreSQL server is available in this sandbox. The isolated,
disposable procedure and the exact evidence to capture are in `PG18.6-HARNESS.md`.
