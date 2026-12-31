# Well cost lifecycle & typed Backdated Records — implementation report

> For current conversion and import recovery instructions, use [Stage 3](STAGE-3.md). The original steps below are historical.

Branch `arena/af8e1cbf-wellsenseiq` (base `21cfd89` on `main`, untouched).
Plan: `docs/reviews/well-cost-lifecycle-and-backdated-records-plan.md`.
Checklist: `./CHECKLIST.md` (every item checked with evidence pointers).
API version: **0.48.0**. Migration head: **`c8d3e5a71b42`** (single head).

## Completion matrix

| Package | Deliverable | Commit | State |
| --- | --- | --- | --- |
| A. Baseline | Write-path inventory, capability mapping, read-only profiler (`python -m app.custom_data_profile`) | (in `a9f3929`) | Implemented |
| B. Lifecycle | Per-scope ladder (Upcoming budget-only → Active → Final Review corrections-only → Completed frozen), dedicated transition RBAC, `expected_revision` 409, well lock, append-only history, immutable closeout revisions, legacy baselines | `a9f3929` | Implemented, verified |
| C. Forecasts | Per-scope forecast states (`final/under_review/budget_only/projected/insufficient_data/partial`), recurring-vs-tangible split, active estimate = incurred + recurring rate × remaining days + unbooked tangible allowance once; nullable everywhere downstream | `7a9a33b` | Implemented, verified |
| D. Typed foundation | Typed cell store (NUMERIC(28,8)/DATE/TIMESTAMPTZ/BOOLEAN/option_id), exact Decimal writes with visible overflow/scale rejection, composite business keys (DB partial unique + service pre-check), dataset grants, schema revisions, resumable backfill CLI with parity verification | `3948ec7` | Implemented, verified |
| E. Historical experience | Designer semantics (unit/currency/integer·quantity·percentage·money, bounds, record date, composite key), grid 20/50/100 + paste preview + stale-409 reload + history, import idempotency/stale/replace gates + retained mappings, Power BI dictionary + bounded extract (no live connection) | `d23fca2` | Implemented, verified |
| F. Rehearsal | Drilling-paths writer audit + guards, §4.2 acceptance tests, migration upgrade→downgrade→upgrade rehearsal, this report | this commit | Implemented; PostgreSQL rehearsal pending (below) |

## Modified files by package

- **B (`a9f3929`, 14 files):** migration `c8d3e5a71b42…`, `models/rig_well.py`,
  `models/custom_data.py`, `models/__init__.py`,
  `services/well_lifecycle.py` (new), `services/daily_cost.py`,
  `services/provisioning.py`, `services/database_browser.py`,
  `schemas/rig_well.py`, `api/rig_well.py`, `custom_data_profile.py` (new),
  tests, checklist.
- **C (`7a9a33b`, 13 files):** `services/daily_cost.py`,
  `services/well_lifecycle.py` (`forecast_policy`), `domain/cost_intelligence.py`,
  `services/cost_intelligence.py`, `services/assistant.py`,
  `schemas/daily_cost.py`, `schemas/cost_intelligence.py`, version files, tests.
- **D (`3948ec7`, 10 files):** `services/custom_data.py`,
  `services/custom_data_import.py`, `services/report_catalog.py`,
  `schemas/custom_data.py`, `api/custom_data.py`, `custom_data_backfill.py`
  (new), version files, tests.
- **E (`d23fca2`, 18 files):** backend import guards + reporting
  dictionary/extract + row history; frontend `lib/customData.ts`,
  `ColumnBuilder`, `DetailRail`, `PasteRows` (new), `ImportMapping`,
  `CustomDataDesigner/Grid/ImportReview/Imports`,
  `docs/backdated-records-powerbi.md` (new).
- **F (this commit):** `services/drilling_paths.py` (closed-scope guards),
  tests (`test_drilling_paths`, `test_cost_intelligence`,
  `test_well_lifecycle`), this report, `sample-extract.json`,
  `.agent/memory/project.md`, architecture graph, version 0.48.0.

## Migration instructions

One additive Alembic revision, `c8d3e5a71b42` (parent `b53a78f42e1d`):

```bash
cd backend
alembic upgrade head                      # expand + backfill (batched)
python -m app.custom_data_profile         # read-only inventory/flags, any time
python -m app.custom_data_backfill        # convert stragglers, verify parity
python -m app.custom_data_backfill --verify-only
```

- Upgrade creates lifecycle history/closeout tables, typed cell/option/
  revision/grant tables, seeds the new permissions to owner roles, synthesises
  `legacy_baseline` transitions and `legacy_observed` closeouts for wells
  already Completed, and backfills typed cells + business keys + record dates
  from legacy JSON. Existing datasets keep workspace access; duplicate
  business keys are nulled (never merged or deleted) for operator review.
- Downgrade (`alembic downgrade b53a78f42e1d`) removes only the new schema;
  legacy JSON and pre-existing columns are untouched. There is deliberately
  no destructive downgrade path. Note the pre-existing refusal inside the
  older SAST migration `d7e3a91c4f60` when downgrading *past* `b53a78f42e1d`
  (that failure predates this work; see Verification).

## RBAC matrix (new capabilities)

Seeded in the migration and provisioned for new workspaces
(`services/provisioning.py`). Owners always hold every capability.

| Capability | Grants | Gates |
| --- | --- | --- |
| `rig-well:start` | holders of the base well rights as provisioned | Upcoming → Active |
| `rig-well:final-review` | separate grant | Active → Final Review |
| `rig-well:complete` | separate grant | Final Review → Completed (writes immutable closeout) |
| `rig-well:reactivate` | separate grant | Final Review → Active |
| `rig-well:reopen` | separate grant | Completed → Final Review |
| `custom-data:schema` | separate grant | Dataset schema saves and grant-list replacement |
| `custom-data:replace` | separate grant | Import `replace` mode (plus confirmation + exact count) |
| `custom-data:publish-reporting` | separate grant (reserved) | Reporting-contract publication (field reserved; publication flow deferred) |

Existing `custom-data:read/create/update/delete/import/export/restore/
permanent-delete` checks are unchanged. Dataset grants are per-dataset
(user or role, read/write) on top of those; new datasets default to
**restricted** (creator + administrators) until shared.

## Historical data dictionary

Full contract: `docs/backdated-records-powerbi.md`; machine-readable
dictionary at runtime: `GET /custom-data/datasets/{id}/reporting/dictionary`;
synthetic example: `./sample-extract.json` (generated from the rehearsal
database through the real reporting service — 4 rows incl. a float-suspect
legacy quantity and a duplicate business key).

## Verification results (this sandbox)

Environment: Python 3.11.2 venv (repo pin 3.12.16 unavailable), Node
22.22.3 (`npm ci --engine-strict=false`), SQLite. PostgreSQL binaries are
absent from the sandbox, so **PostgreSQL 18 locking/query-plan rehearsal is
pending and not claimed** — optimistic-revision races are covered by tests;
row-lock behaviour is not proven here.

| Suite | Result |
| --- | --- |
| `test_custom_data.py` + `test_custom_data_spreadsheet_safety.py` | 22 passed |
| `test_report_builder.py` | 30 passed |
| `test_well_lifecycle.py` + `test_drilling_paths.py` | 29 passed, **1 failed (pre-existing)** |
| `test_daily_cost.py` + `test_cost_intelligence.py` + `test_business_dashboard.py` | 76 passed |
| `test_backup.py` | 26 passed |
| Frontend `tsc -b` + production build | green |
| `design-lint` (346 files) | clean |
| Migration rehearsal (disposable SQLite) | upgrade → downgrade → upgrade verified: typed cells/backfilled keys/closeout baselines rebuilt; legacy JSON byte-identical after downgrade |

The one failure, `test_migration_moves_final_review_to_the_well_ladder_and_
grants_rollback`, fails inside the pre-existing SAST migration
`d7e3a91c4f60` (“Reverting independent approval would discard identity
evidence”) during a *full* downgrade past `b53a78f42e1d`. It fails
identically on the base commit and is unrelated to this work; do not force
that downgrade.

New Package F evidence: stale-`expected_revision` race test, §4.2 synthetic
acceptance examples (780 estimate, completed-early final, tangible
postings vs recurring scoring, services spike beside tangibles), and
closed-scope drilling-path writer tests (path transition, rig assignments,
mapping apply).

## Rollback

1. **Code:** roll back to the pre-deploy build. The additive schema is
   ignored by older code (new tables/columns are nullable or defaulted);
   completed scopes were already locked by legacy status, so no completed
   well reopens silently.
2. **Schema:** `alembic downgrade b53a78f42e1d` drops only this package's
   tables/columns and seeded permissions. Lifecycle history/closeout rows
   are removed with their tables — export `GET /wells/{id}/lifecycle-export`
   first if they must be retained.
3. **Data:** legacy JSON was never rewritten by the typed store (dual-write
   mirror + read fallback), so a code rollback keeps full data. Typed-cell
   backfill is resumable and idempotent; re-running after a rollback is safe.

## Limitations and pending decisions

- **PostgreSQL 18 rehearsal pending** (locks, query plans, NUMERIC storage,
  partial-index behaviour) on a disposable instance before production cutover.
- Duplicate legacy business keys are nulled in the backfill (both copies) —
  operators resolve them via the profiler flags; nothing is merged.
- Float-suspect legacy numbers are quantized at conversion and flagged by
  the profiler/backfill; precision already lost in the JSON float store is
  reported, not claimed recovered.
- `custom-data:publish-reporting` is seeded/reserved; the publication
  workflow (approving a reporting contract version) is deferred — datasets
  expose `reporting_status`/`published_schema_version` fields today.
- PDF export for the grid remains the bounded client-side view export
  (existing behaviour); server-side PDF was out of Package E scope.
- Live Power BI connectivity remains deliberately deferred (API + docs only).
