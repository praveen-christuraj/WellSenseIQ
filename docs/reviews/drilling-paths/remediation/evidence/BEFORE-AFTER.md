# Before and after — measured comparison

Both sides were measured in this sandbox with the same interpreter
(`/tmp/venv`, Python 3.11.2, SQLAlchemy 2.1.6, Alembic 1.20.1) and SQLite. The
"before" side is a **pristine worktree of the base commit**
(`git worktree add /tmp/base 0c7a5d8`), not a stash and not a re-run on a dirty
tree.

## 1. Focused suites

The three files the remediation brief names, run as one command in the same order:

| | Before (`0c7a5d8`) | After |
| --- | --- | --- |
| `tests/test_drilling_paths.py` + `tests/test_supplemental_rates.py` + `tests/test_depth_and_usd_standardization.py` | **1 failed, 2 passed, 11 errors** | **12 passed, 2 errors** |

Logs: `logs/pytest-focused-baseline.txt`, `logs/pytest-focused-candidate.txt`.

The residual 2 errors are a pre-existing test-architecture artifact: every module
sets `DATABASE_URL` at import time, so when several modules run in one process only
the first module's database is used and the later modules' seeded organizations are
missing. The same 2 tests pass when their module runs alone
(`2 passed`, `logs/pytest-related-suites.txt`). This pattern predates the branch and
is recorded as a follow-up rather than papered over.

Per module:

| Suite | Before | After |
| --- | --- | --- |
| `test_drilling_paths.py` | 1 failed, 2 passed, 11 errors (in-process) | **9 passed** |
| `test_remediation_r311.py` (new) | — | **8 passed** |
| `test_schema_migration_r311.py` (new) | — | **4 passed** |
| `test_supplemental_rates.py` + `test_depth_and_usd_standardization.py` | 1 failed, 4 passed | **5 passed** |
| `test_sow_adjustment.py` | 2 failed, 6 passed | 2 failed, 6 passed (identical, pre-existing) |
| `test_well_lifecycle.py` + `test_well_progress.py` | 15 failed, 6 passed | 15 failed, 6 passed (identical set) |

## 2. Domain checks (`backend/checks`)

```bash
PYTHONPATH=backend python -m unittest discover -s checks -p '*unittest.py' -v
```

| | Before | After |
| --- | --- | --- |
| 20 checks | 1 error (`alembic` binary not found in this sandbox; with a shim the round trip is **OK**) | **20 OK**, including `test_alembic_round_trip_and_clamp` |

Log: `logs/checks.txt`.

Two real defects were found and fixed to reach green: the runaway drilling revision
(F01) and a downgrade that rebuilt `well_plan_adjustment_sections` while an index
still referenced a dropped column.

## 3. Schema

| | Before | After |
| --- | --- | --- |
| `alembic heads` | `d1e2f3a4b5c6` | `b41f7c9d2e63` (single head) |
| `alembic upgrade head` on a populated pre-drilling database | reaches head | reaches head, records one forward-repair batch, creates no duplicate |
| `alembic downgrade -1` then `upgrade head` | fails when the plan-revision columns are present | **round-trips** |
| `afe_sow_service_scope_rates/days` vs metadata | **missing `plan_side`, `pair_key`** | **zero differences** |

## 4. Behavioural deltas that a reviewer should expect

| Before | After |
| --- | --- |
| A plan revision referencing a non-existent `plan_adjustment_id` silently created a Main Hole | 422 naming the missing revision; a real approved revision is required (F09) |
| Saving the same `instance_id` on two rows was accepted | 422 "supplied for more than one row" (F03) |
| An unknown `instance_id` surfaced as a generic 409 from a foreign-key violation | 422 "unknown section identity" before anything is written (F03) |
| Editing one endpoint of a ft interval re-converted both, producing 325.989696 m | 304.800 m, raw input preserved (F06) |
| A pending correction changed the reported metres | approved metres frozen until a decision (F07) |
| `pending` metreage was hardcoded to 0 | derived from real draft revisions (F13) |
| A zero-length trip raised | contributes 0 m (F08) |
| Revision grid ordering was validated globally | validated per path, error names the path (F14) |

## 5. Full suite (candidate vs a pristine base worktree)

Same command (`python -m pytest -q`), same interpreter, same day, one after the
other: `logs/pytest-full-baseline.txt`, `logs/pytest-full-candidate.txt`.

| | Before (`0c7a5d8`) | After |
| --- | --- | --- |
| Tests collected | 603 | 615 (+12 new) |
| **Passed** | **211** | **512** |
| Failed | 44 | 103 |
| Errors | 348 | **0** |
| Wall clock | 24m 13s | 33m 39s |

The failure count rising from 44 to 103 is not 59 new defects. Every one of the
348 base errors is the same SQLite teardown fault:

```
sqlite3.IntegrityError: FOREIGN KEY constraint failed
[SQL: DROP TABLE well_drilling_paths]
```

a foreign-key cycle in the schema-reset fixture that aborts the test *after* its
body ran. Set comparison of the two runs:

* 59 of the 103 candidate failures were **errors** at base — tests whose bodies
  were never judged. With the cycle broken they now execute and are counted as
  ordinary failures against pre-existing application behaviour.
* 43 were already failing at base, and 1 base failure
  (`test_a25_sidetrack_gates…`) is fixed.
* 1 (`test_audit_grant_migration…`) failed because the migration files were edited
  while that run was in progress; it passes standalone on both sides
  (`1 passed`), which was re-verified after the fix.

In other words: non-passing results fall from **392 to 103**, and the honesty of
the count improves at the same time.

## 6. What the numbers do not show

The full-suite figure covers a codebase whose commercial and operations suites are
still failing at the base commit; the remediation waves that own them (F15–F25) are
Open. The count is therefore a regression indicator, not a quality verdict: the
requirement-level state is the `Status` column of `results.csv`.
