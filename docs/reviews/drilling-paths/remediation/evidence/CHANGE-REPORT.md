# Change report — Revision 3.1 drilling paths, wellbore identity, meterage and commercial remediation

| Item | Value |
| --- | --- |
| Repository | `praveen-christuraj/WellSenseIQ` |
| Branch | `arena/3afe4c57-wellsenseiq` |
| Base commit reviewed | `0c7a5d8d695d7f476be284d1ea4babab0b7315fb` (`main` at the time of the review) |
| Change contract | `docs/reviews/drilling-paths/remediation/FIX-PLAN.md` (Rev 3.1), `AGENT-PROMPT.md` |
| Register | `evidence/results.csv` — 84 rows, validated by `evidence/validate_register.py` |
| Tested SHA | `b937d914e6b3` — the commit that holds the application code and the tests; the evidence commit that follows only adds `docs/reviews/drilling-paths/remediation/evidence/`. Every `Pass` row records it and the validator requires it to be HEAD or an ancestor of HEAD. |
| Release decision | **HOLD** — see §7 |

## 1. What was delivered

This wave delivers the **schema foundation, the identity and measurement
guarantees, and their executable evidence**. Commercial rework (F04, F05, F15–F19),
operations rework (F20–F25) and the PostgreSQL-only certifications remain
undelivered and are marked accordingly in the register. Nothing in this report
claims otherwise.

### Delivered and proven (8 register rows, 21 executable scenarios)

| Register | What changed | Proof |
| --- | --- | --- |
| **F01** | The blocked drilling revision no longer compares a Boolean column to `0`; the same typed predicate (`drilling_is_deleted IS NOT TRUE AND drilling_purged IS NOT TRUE`) is used in the historical revision and in the forward repair. | `test_schema_migration_r311.py` (4 tests): a populated pre-drilling database upgrades to **one** head, a second upgrade is a no-op, the repair batch records what it examined, and the source guard rejects any reintroduced `= 0`. |
| **F02** | `d7e3a91c4f60::_child_header_columns()` now emits `plan_side`/`pair_key` for `afe_sow_service_scope_rates` and `…_days`; the repair backfills them from the parent line and stops hard if a parent cannot be read. Models re-declare the migration's index names so metadata and schema agree. | Parity test: `compare_metadata` reports **zero** differences across all affected tables; an ORM insert/reload round-trips side, pair, unit rate and quantity. |
| **F03** | Occurrence identity is validated before anything is written: a duplicate supplied identity, an unknown identity and a silent cross-path move are refused with 422 row errors; the save is atomic. | `test_f03_identity_is_never_duplicated_borrowed_or_moved`. |
| **F06** | Raw input is preserved per endpoint (`from_input_unit`/`to_input_unit`) and converted **once**; the canonical metres are never re-derived from an edited endpoint. | `test_f06_partial_correction_converts_once_and_keeps_raw_input`: 100 ft → 274.320 m, 1,100 ft → 304.800 m, mixed units correct. |
| **F07** | `superseded_at`/`withdrawn_at` provenance; effective metreage = verified **and** not superseded; a correction is a proposal (409 while one is open, 409 on replay, 409 on a superseded predecessor); `meterage?as_of=` reconstructs history. | `test_f07_pending_rejected_and_withdrawn_proposals_preserve_approved_metres`, `test_a31_…`. |
| **F08** | Range arithmetic is total: empty, degenerate, duplicate, adjoining and nested ranges; a zero-length trip no longer raises. | `test_f08_range_maths_survives_empty_trips_and_nesting` (incl. 50 randomized invariants), `test_f08_zero_length_trip_does_not_crash_the_rollup`. |
| **F09** | A late Main Hole needs a real approved, non-superseded revision whose `adds_path_type` is `MH`; missing, blank, unknown, pending, void and wrong-path references are refused with a precise reason; MH exists once. | `test_f09_late_mh_requires_a_real_approved_revision`, `test_a24_…`. |
| **F13** | The hardcoded `pending = 0` is replaced by a figure derived from real draft revisions; delta, remaining and outside figures follow the §8 fixtures. | `test_f13_pending_proposal_is_reported_as_a_separate_delta`, `test_a30_a32_…`. |
| **F14** | Revision rows carry path, occurrence and work kind; validation runs **per path** and names the path in the error; duplicate occurrences are refused. | `test_f14_plan_revision_validates_each_path_independently`. |

### Delivered but not fully proven (In progress / Blocked)

| Register | State |
| --- | --- |
| **F10** | Mapping preview (`GET /api/v1/drilling-paths/mapping/preview`) and idempotent apply (`POST …/mapping/apply`, permission `rig-well:import`, enhanced writes required) exist, are audited into `wellbore_mapping_batches`, and never remap a deleted/purged scope or invent sections. **Missing:** the four write/report flag combinations, two-workspace run, legacy-reader flattening check. |
| **F12** | Kick-off coverage now interrogates verified new-hole evidence at the decision instant; nested sidetracks and the unplanned origin are exercised. **Missing:** incident/tie-in separation and the ambiguous boundary. |
| **F26/F30** | Register validator, subtest manifest and 12 new/rebased scenarios exist. **Missing:** the full 46-scenario manifest and the historical financial/operational reconciliation. |
| **F27/F28/F29** | Expected to hold, and rehearsed on SQLite for F27 only. **Blocked** on the PostgreSQL 18.6 fixture (`PG18.6-HARNESS.md`). |

### Not delivered (Open, 46 rows)

F04, F05, F11, F15–F25 and the acceptance scenarios that depend on them. The
register lists each one with its blocker rather than leaving it blank.

## 2. Files changed

Backend (13 modified, 3 added):

* `backend/alembic/versions/d1e2f3a4b5c6_…py` — typed Boolean predicate (F01).
* `backend/alembic/versions/d7e3a91c4f60_…py` — inherited scope columns (F02).
* `backend/alembic/versions/b41f7c9d2e63_remediation_r311_schema_and_evidence.py` *(new)* — evidence provenance, revision occurrence columns, mapping ledger, forward repair, and a downgrade that drops indexes/constraints before rebuilding the table.
* `backend/app/models/drilling_path.py`, `backend/app/models/sow_adjustment.py` — provenance columns, `adds_path_type`, occurrence-aware revision rows, mapping ledger, migration-named indexes.
* `backend/app/services/drilling_meterage.py` — one-way unit conversion, effective/superseded semantics, total range arithmetic, pending delta, as-of reconstruction.
* `backend/app/services/drilling_paths.py` — identity pre-flight validation, MH revision authority, kick-off coverage at the decision instant, mapping preview/apply.
* `backend/app/services/sow_adjustment.py` — per-path grid validation, `adds_path_type` authority, occurrence rows in the read model.
* `backend/app/api/{drilling_paths,rig_well}.py`, `backend/app/schemas/{drilling_paths,sow_adjustment}.py` — request/response contract.
* `backend/tests/test_drilling_paths.py` (rebased), `backend/tests/test_remediation_r311.py` *(new, 8 tests)*, `backend/tests/test_schema_migration_r311.py` *(new, 4 tests)*.

Documentation and evidence (all new, under
`docs/reviews/drilling-paths/remediation/evidence/`):
`results.csv`, `build_register.py`, `validate_register.py`, `subtest-manifest.csv`,
`COMMANDS.md`, `PG18.6-HARNESS.md`, `OPERATOR-RUNBOOK.md`, `BEFORE-AFTER.md`,
`CHANGE-REPORT.md` and `logs/`.

No change to: compose, Dockerfiles, Dependabot, deployment settings, volumes,
PostgreSQL version (`postgres:18.6-alpine3.24`), frontend sources, or any live
system.

## 3. Before and after

See `BEFORE-AFTER.md` for the full comparison, measured against a pristine worktree
of the base commit on the same day and the same interpreter.

| | Before (`0c7a5d8`) | After (`b937d91`) |
| --- | --- | --- |
| Focused suites (the three files the brief names) | 1 failed, 2 passed, 11 errors | **12 passed**, 2 errors¹ |
| `test_drilling_paths.py` alone | 1 failed, 2 passed, 54 errors | **9 passed** |
| Alembic round trip (`backend/checks`) | blocked by the FK cycle on teardown | **20/20 OK** |
| Full suite — passed | 211 | **512** |
| Full suite — failed / errored | 44 / **348** | 103 / **0** |
| `alembic heads` | `d1e2f3a4b5c6` (downgrade broken) | `b41f7c9d2e63`, round-trips |
| SOW scope tables vs metadata | missing `plan_side`, `pair_key` | **zero differences** |

¹ The two residual errors are a pre-existing module-scoped `DATABASE_URL` artifact
that also errors at base; both tests pass in their own module.

## 4. Safety properties added

* A failed configuration save leaves paths, occurrence identities and the previous
  tree untouched (validated before the delete pass and inside one transaction).
* Approved metreage never changes because someone proposed a correction.
* A correction can only become effective once; replays and superseded predecessors
  are refused.
* A wellbore occurrence is created once and never renumbered, moved between paths
  or borrowed across wells.
* A late Main Hole requires a real approved revision, not a free-text reference.
* Purged/deleted scopes are excluded from the forward repair and from mapping.

## 5. Known limitations and residual risk

1. **PostgreSQL 18.6 was never executed.** Every `create_foreign_key`,
   `drop_constraint` and Boolean branch of the new revision is unproven on the
   target engine. This is the single largest release risk and the reason for the
   hold.
2. **Concurrency** (`F29`, `A43`) is guarded in code but has no PostgreSQL trace.
3. **Restore** (`F28`, `A45`) has not been rehearsed against either archive
   generation.
4. **Frontend verification did not run** (Node version gate); no frontend source
   changed, but `npm run build` and `test:security` must run in CI.
5. **Commercial and operations rework is not done**; consolidated lifecycle
   figures (A10/A18/A45) remain unreconciled.
6. Nine pre-existing `well_plan_adjustments` metadata differences (extra
   `updated_by`/`approval_remarks`/`rig_id`, type widths, FK `ondelete` CASCADE
   vs RESTRICT) are still untriaged; they pre-date this branch and are listed as a
   follow-up rather than silently "fixed".

## 6. Commands that produced this evidence

`evidence/COMMANDS.md` lists every command with its result, and `logs/` holds the
raw output. The register validator is part of the delivery:

```bash
python docs/reviews/drilling-paths/remediation/evidence/build_register.py
python docs/reviews/drilling-paths/remediation/evidence/validate_register.py
# register OK — 84 rows; status: Blocked=11, In progress=19, Open=46, Pass=8
```

## 7. Release decision

**HOLD. Do not deploy.**

The 84-row register is complete and mechanically validated, but completeness is not
readiness. 11 rows are Blocked on PostgreSQL 18.6 evidence, 46 are Open, 19 are In progress
and 8 are Pass. Applying `b41f7c9d2e63` to the deployment stack now would ship an
unproven schema change and would not close the reported drilling-path, metreage or
commercial defects.

Readiness requires, in order:

1. `PG18.6-HARNESS.md` executed end to end, closing F01/F02/F10/F27 and A01/A21,
   with `server_version_num = 180006` on the record;
2. the concurrency traces (F29/A43) and the restore rehearsal (F28/A45);
3. the commercial and operations waves (F04, F05, F15–F25) with their acceptance
   scenarios;
4. the frontend build and security tests in CI;
5. `evidence/results.csv` showing **Pass for all 84 rows** with a tested SHA that
   matches the release commit.
