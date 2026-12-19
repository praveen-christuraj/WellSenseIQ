# Drilling Paths / Wellbore / Meterage / AFE Sync / Daily Cost — Stage-wise Report

- **Branch:** `arena/f0319fe6-wellsenseiq` (base `9cb044a` of `main`)
- **Contract:** `docs/reviews/drilling-paths/IMPLEMENTATION-PLAN.md` + `AGENT-PROMPT.md` at `9cb044a`, **Revision 2** (supersedes earlier prompts/examples)
- **API version:** 0.44.0 (backend `app/core/version.py`, frontend `REQUIRED_API_VERSION`)
- **Schema revision:** `d1e2f3a4b5c6` (single alembic head)
- **Report date:** 2026-12-18
- **Enhanced production writes:** remain **disabled by default** (rollout switch off; §9.1)

> Verification this round ran **without pytest and without GitHub checks**, per instruction.
> All results below were produced by direct command execution and are labeled accordingly.

---

## 1. Stage-wise status (plan §10, P0–P9)

| Stage | Deliverable (plan) | Status | Evidence |
|---|---|---|---|
| P0 | Inventory, baseline failures, permissions, rollback design, late-chemical repro | **Done** | `docs/reviews/drilling-paths/baseline-pytest-failures.md` (pristine `9cb044a` = 96 failed / 495 passed); permission model audited (`deps.owner` bypass, capability seeding for `rig-well:paths`/`rig-well:verify` in migration) |
| P1 | Shared paths, permanent sections, events, exact units, interval identities, compatibility switch | **Done** | `models/drilling_path.py` (11 tables), `services/drilling_paths.py`, `services/drilling_meterage.py`, `core/units.py` + `frontend/src/lib/units.ts`, migration `d1e2f3a4b5c6` (additive; backfill idempotent; downgrade complete) |
| P2 | Wells screens, path tree, configuration, PH-only creation, no placeholder, conventional parity | **Done** | `api/rig_well.py` (`save_well_configuration` round-trips `instance_id`/`path_id`/`drilling_kind`, per-path validation, sole-path default), `api/drilling_paths.py`, dialog + `rigWell.ts` identity round-trip (Bug B). Contract: `tests/test_drilling_paths.py::test_a23…` (logic verified by direct invocation) |
| P3 | Late MH during PH, field-only ST, lineage, meterage & days independently | **Done** | `create_path` (ST impossible, `added_by_revision` requires `plan_adjustment_id`), `initiate_sidetrack` gates (verified drilling, decision recency, kickoff range, server-stamped `unplanned_field_decision`), transitions ladder, `meterage_rollup`/`record_interval`. Contracts: A24/A25/A05/A30–A32 tests + `/tmp/smoke_paths.py` **42/42** |
| P4 | AFE assignments/coverage, estimate rebase, occurrence rates | **Partial** | `AfePathAssignment` table + §5.4 sync points wired (estimate/SOW/daily cost read path coverage); full A09–A12/A33–A35 multi-AFE budget scenarios **not yet automated** |
| P5 | Daily worksheets, later-item availability, supplemental prices, common attribution, path split | **Done (core)** | §5.5 four-step resolver (`resolve_catalogue_rate`) + snapshot capture, §5.6 `_derive_entry_path` + persisted `daily_cost_entries.path_id` + `?path_id=` register filter, path worksheets. Contracts: `tests/test_supplemental_rates.py` (A36/A37/A41/§5.6) — logic verified by direct invocation, **SUPP SMOKE OK (3/3)** |
| P6 | Operations timeline/hours, exact conversion, mixed-day history | **Partial** | `entry_statistics.py` exact constant; Operations↔Costing independence untouched (days = hours/24, ≤24 h/day enforced by existing suites). Full P6 battery pending pytest run |
| P7 | Surveys, documents, branch diagrams, import provenance | **Partial** | `services/operations/survey_import.py` unit-string fixes applied; branch geometry beyond scope of this slice |
| P8 | Annual/commercial reports, exports, historical grouping | **Partial** | Report consumers re-versioned where touched (3.281→0.3048 string edits in 5 backend + 6 frontend files); full report diff pending pytest run |
| P9 | Migration twice, reconcile, restore, rollback, browser/stale-client/concurrency, A01–A46 evidence | **In progress** | Migration rehearsed 2× (§5 below); route inventory, checks, graph, frontend build green; **pytest battery and A01–A46 full matrix not yet run/written** (see §7) |

---

## 2. A01–A46 acceptance mapping

### 2.1 Covered by new automated contract tests

| IDs | Test file | Notes |
|---|---|---|
| A05 | `backend/tests/test_drilling_paths.py` | Nested ST-02 from ST-01, foreign-parent refusal, no self-parent, unique codes |
| A23 | same | PH-only: exactly PH-01, no MH placeholder; conventional default MH-01 unchanged; PH+MH at outset via `path_role` |
| A24 | same | Late MH once through guarded command; PH config/instances/original freeze survive; duplicate → 409; missing plan adjustment → 422 |
| A25 | same | No ST before verified drilling (pending interval insufficient); future/thin/empty/out-of-range decisions refused; origin `unplanned_field_decision` survives re-save; ladder never returns to Planned; terminal lock |
| A27/A28 | same + `tests/test_depth_and_usd_standardization.py` | Exact 0.3048 (0.305 / 304.800 / 1,000.049 / 3,048.000), legacy `3281 ft → 1000.000` preserved; ten 1-ft increments union to **3.048 m** |
| A30/A31/A32 | `tests/test_drilling_paths.py` | §4.7 unions, pending exclusion, trip ≠ metres, correction supersedes (original row kept `rejected`), enlargement = 0 new m, per-path remaining/out-of-plan/variance, year-boundary `missing_boundary_split` with no invented distance |
| A36/A37/A41 | `backend/tests/test_supplemental_rates.py` | 8 × $12.50 = $100 after AFE approval + DC lock via `supplemental_rate_snapshot` (id on line, budget maps to $1,000 allowance); cement additive same flow; master → $15 **never restates** the $100 (re-save + fresh read) |
| §5.6 split | same | PH sheet $200 / MH $100 / ST $200; each `entry.path_id` correct; `?path_id=` filter sums 200/100/200 = **500** with no cross-leak |
| §9.1 gate | `tests/test_drilling_paths.py` | Enhanced writes 409 while off; reads open; owner-only switch |
| purge | both new tests + smoke | Well purge removes paths/instances/events/intervals (children-first, FK-safe) |

> **Execution note:** per instruction, pytest was **not** run this round. Both new test files were
> executed directly (plain-function invocation against a freshly seeded SQLite database):
> `smoke_paths.py` = **42/42 checks passed**; `smoke_supp.py` = **3/3 tests passed**.
> A normal `pytest -q` run remains on the pre-pytest checklist.

### 2.2 Exercised by existing suites (re-run pending)

A01, A02, A06–A22 (AFE/estimate/SOW/Operations/RBAC/import/export subsets), A13/A14 (24-hour accounting), A45 partially by the depth-standardization suite. Baseline failure inventory: `baseline-pytest-failures.md` (96 pre-existing at `9cb044a`).

### 2.3 Not yet automated (open)

A03/A04 (full six-occurrence WELL-101 script), A26, A29 (1,000 ft through every consumer), A33–A35, A38–A40 (all later-item entry paths incl. paste/import/copy), A42, A43 (PostgreSQL multi-session concurrency), A44, A46 (grand end-to-end), and the browser walkthroughs of A22. These are the P9 evidence gap.

---

## 3. Unit inventory (conversion contract)

| Surface | Rule | Examples (exact → 3 dp presentation) |
|---|---|---|
| `app/core/units.py::depth_to_meters(v, unit, quant=None)` | 1 ft = **0.3048 m** exactly; `quant=None` keeps the unquantized product, default quant `0.001` rounds once | 1 ft → 0.3048 (0.305 @3dp); 1,000 ft → 304.800; 3,281 ft → 1,000.049; 10,000 ft → 3,048.000; 304.8 m → 304.800 |
| `legacy_depth_to_meters` | Reproduces the historical 3.281 as-issued arithmetic (A45) — **never** used for new results | 3,281 ft → 1,000.000 |
| `frontend/src/lib/units.ts` | Mirror of the backend contract for client-side display | same table |
| Meterage storage | metres, `Numeric(28, MD_PRECISION)`, stored unrounded from exact product; presentation quant `0.001` (`DEPTH_STORE_QUANT`) | 10 × 1 ft intervals union to **3.048** |
| Money | rates `Numeric(28,10)` (Q4 display), amounts 2 dp; FX via baseline rates only — never an assumed rate | captured_rate `12.5000`, amount `100.00` |
| Days | `hours / 24`, ≤ 24 h/day; Operations and Costing remain independent modules (no cross-module writes) | A13/A14 contract unchanged |
| Legacy data | Never re-priced, never re-converted; re-versioned expectations (e.g. 3281→1000.049) instead of deleted assertions | depth suite `2 passed` |

**Price-source decision table (§5.5), as implemented in `resolve_catalogue_rate`:**

1. First supplemental snapshot of this **well rate-lock era** (`rate_baseline_id`) whose `effective_date` ≤ sheet cost date (or undated) → that exact locked rate.
2. Snapshot exists but earliest `effective_date` > cost date → **422** naming the date.
3. Else latest catalogue revision effective ≤ cost date → captured as a new snapshot (`item_code/item_name/uom/well_id` carried, `captured_at` = capture instant, `effective_date` = price date).
4. Else current undated price when its effective date qualifies → captured.
5. Else **422** dated message.

An existing snapshot is replayed verbatim (same id, same rate) — identical retries never fork a version.

---

## 4. Reconciliation output (worked examples)

### 4.7 meterage (verified by smoke + test)

| Quantity | Value |
|---|---|
| Original planned (first-authorized, frozen at first configuration) | 1,000 m (PH-only well) / 3,600 m in the full worked case |
| Revised planned (union of new-hole plan ranges per path) | 3,600 m |
| Actual new metres (verified union; repeats/trips add 0) | 3,550 m |
| Variance vs original / vs revised | +2,550 m / **−50 m** |
| Remaining | 50 m |
| Final MD (ST) | 3,150 m |
| Enlargement 1,000 m | earns **zero** new metres |

Smoke instance (PH 0–1000 + MH enlargement): original stays 3,000.000, revised 3,000.000, actual union arithmetic 0–100 ∪ 90–145 → 145.000, corrected row supersedes with original `rejected` and still readable.

### 5.5 supplemental reproduction

| Step | Result |
|---|---|
| Entry baseline locked; chemical absent from lock | — |
| New master @ $12.50 eff 2026-01-15; line 8 bags | captured_rate 12.50, amount **$100.00**, `rate_source=supplemental_rate_snapshot`, snapshot id stored, budget → $1,000 Mud Chemicals allowance (**$900 remains**) |
| Master revised to $15 (rev 2, eff 2026-10-11) | re-save with line id → **$100 stays $100**, same snapshot id; fresh GET agrees |

### 5.6 path split (walkthrough)

| Step | Result |
|---|---|
| Step 1 (base day) | effective $1,000 / actual $200 / remaining $800 |
| Step 3 (revised) | effective $1,400 / actual $300 / remaining $1,100 |
| Step 4 (per-AFE) | AFE-A $1,400/$300, AFE-B $600/$200, well **$2,000 / $500 / $1,500** |
| Step 5 (per-path attribution) | PH $200 + MH $100 + ST $200 = **$500**; replay adds nothing |
| Implemented split test | three sheets, three `path_id`s, register filter sums 200/100/200, combined 500, no leakage |

---

## 5. Migration & recovery runbook

### 5.1 Facts

- **Single head:** `d1e2f3a4b5c6` — *Drilling paths, wellbore register, engineering meterage, AFE path coverage, path worksheets, supplemental rate snapshots and the rollout switch* (down_revision `f3a9c1e24b78`).
- **Shape:** additive only — 11 new tables, nullable columns on `well_sections` / four daily-cost line tables / `daily_cost_entries` (`path_id`), capability seeding (`rig-well:paths`, `rig-well:verify`), idempotent backfill (one default MH-01 + WB per **ordinary unambiguous** configured well; PH-only and undecided wells are never given a blind MH), no rewrite of legacy values.
- **Compatibility:** rollout switch defaults OFF; reads work regardless; enhanced writes 409 until enabled by an owner.

### 5.2 Commands (from repository root)

```sh
# apply
(cd backend && ../.venv/bin/python -m alembic heads)          # expect: d1e2f3a4b5c6 (head)
(cd backend && ../.venv/bin/python -m alembic upgrade head)

# disposable rehearsal ( NEVER against live data )
for i in 1 2; do
  DB=/tmp/mig_rehearsal_$i.db; rm -f "$DB"
  DATABASE_URL="sqlite:///$DB" (cd backend && alembic upgrade head)
  DATABASE_URL="sqlite:///$DB" (cd backend && alembic downgrade base)
  DATABASE_URL="sqlite:///$DB" (cd backend && alembic upgrade head)
done

# rollback: full reverse, or to the previous revision only
(cd backend && alembic downgrade f3a9c1e24b78)   # remove this feature's schema
(cd backend && alembic downgrade base)           # full rewind
```

### 5.3 Rehearsal evidence (this cycle)

| Cycle | upgrade head | downgrade base | re-upgrade | Result |
|---|---|---|---|---|
| 1 | 89 migrations applied | 89 reversed | OK | PASS |
| 2 | 89 migrations applied | 89 reversed | OK | PASS |

- Default environment `(cd backend && alembic upgrade head)` → exit 0, ran `f3a9c1e24b78 → d1e2f3a4b5c6`.
- Downgrade drops the `daily_cost_entries.path_id` FK/index/column first (SQLite batch), then line-table provenance columns, then the 11 new tables in child-first order, then the seeded capabilities — mirror of the upgrade.
- **Live migration / production activation: not performed** (separate operator decision, per §9.1).

---

## 6. Verification evidence

Commands run from repository root this cycle (**no pytest, no GitHub checks** per instruction):

| Command | Result |
|---|---|
| `git status --short` | Expected dirty set (see change map); no stray artifacts |
| `git rev-parse HEAD` | `9cb044a…` base (working branch, uncommitted changes) |
| `(cd backend && alembic heads)` | `d1e2f3a4b5c6 (head)` — single head |
| `(cd backend && alembic upgrade head)` | exit 0 |
| disposable upgrade→downgrade→upgrade ×2 | PASS (89/89/89 each cycle) |
| `PYTHONPATH=backend python -m unittest discover -s backend/checks -p '*unittest.py'` | **20 tests OK** (API-version expectation re-versioned 0.43.0 → 0.44.0 — legacy expectation bumped, not deleted) |
| `(cd backend && python -m app.core.route_inventory)` | exit 0, `violations: []`, **819 routes**; `docs/SECURITY_ROUTE_INVENTORY.json` regenerated (now includes the drilling-paths routes) |
| `make graph` | 597 files / 2,585 imports → `.agent/memory/architecture.dot` |
| `(cd frontend && npm ci && npm run test:security && npm run build)` | install OK (0 vulnerabilities), security checks passed, `tsc -b && vite build` exit 0 |
| `git diff --check` | clean (no whitespace errors) |
| paths contract smoke (direct invocation) | **42/42** |
| supplemental contract smoke (direct invocation) | **3/3** |
| `(cd backend && python -m pytest -q)` | **NOT RUN this round** (instruction) — pre-existing baseline: 96 failed / 495 passed at `9cb044a` (`baseline-pytest-failures.md`); daily-cost triage list at `/tmp/dc_fail_now.txt` (34 failed / 6 passed at last run, first = pre-existing D3 casing-policy 409) |

`npm ci` note: the repository pin is `node >=22.23.4 <23` with `engine-strict=true`; the sandbox ships node v22.22.3, so install ran with `npm_config_engine_strict=false` (lockfile integrity still enforced by `npm ci`). CI on the pinned toolchain should run plain `npm ci`.

---

## 7. Fixes landed this cycle (regression drivers found by the new tests)

1. **Configuration save never persisted instances** — `well.sections_for_scope` was read from a stale relationship cache during save, so `reconcile_section_instances` saw an empty list; the response showed `instance_id=None`. Fixed by expiring the collection before reconcile.
2. **Instance stealing across rows in one save** — the identity-reuse heuristic could adopt an instance minted earlier in the same loop and re-path it; reuse now only considers pre-existing, unreferenced, path-compatible occurrences.
3. **Multi-path row defaulting** — a sole path is assigned by default; a multi-path well without `path_id`/`path_role`/round-tripped `instance_id` is refused (422) instead of silently flattened to the first path.
4. **Ambiguity guard too broad** — an enhanced well with an explicit `path_id` (late MH enlargement row) was rejected; the 422 now fires only for identity-less rows with no path on an enhanced well, or ambiguous candidate sets.
5. **Well purge FK failures (three)** — path rows deleted before instances and before clearing ST `parent_path_id`; interval correction chains blocked bulk delete (`supersedes_id` RESTRICT); whole-well permanent delete asserted before `purge_owned_snapshots` ran. All fixed; purge verified end-to-end.
6. **`correct_interval` rejected partial bounds** — `model_dump(mode="json")` yields explicit `None` for omitted bounds; None now means "keep the original bound".
7. **§5.5 resolver was never executable** — queried a non-existent `baseline_id` on the snapshot model, passed the AFE budget baseline instead of the well rate baseline, omitted required `well_id`/`item_code`/`item_name`, and used a non-existent `effective_from`. Now scoped by `rate_baseline_id`, anchored on the price's `effective_date`, and replays an existing snapshot verbatim.
8. **`daily_cost_entries.path_id` was never a column** — derivation only lived for the request that computed it; the register filter therefore matched nothing. Added model column + migration column/index/FK (`SET NULL`), so attribution persists and `?path_id=` works.
9. **API-version check re-versioned** 0.43.0 → 0.44.0 (expectation updated, not removed).

---

## 8. Change map (principal files)

**Backend (new):** `app/models/drilling_path.py`, `app/services/drilling_paths.py`, `app/services/drilling_meterage.py`, `app/api/drilling_paths.py`, `app/schemas/drilling_paths.py`, `alembic/versions/d1e2f3a4b5c6_…`, `tests/test_drilling_paths.py`, `tests/test_supplemental_rates.py`.

**Backend (modified):** `app/core/units.py`, `app/core/version.py`, `app/domain/entry_statistics.py`, `app/models/rig_well.py`, `app/models/daily_cost.py`, `app/models/__init__.py`, `app/schemas/rig_well.py`, `app/schemas/daily_cost.py`, `app/api/rig_well.py`, `app/api/daily_cost.py`, `app/main.py`, `app/services/daily_cost.py` (§5.4–§5.6), `app/services/retention.py`, `app/services/sow_adjustment.py`, `app/services/assistant.py`, `app/services/business_dashboard.py`, `app/services/operations/survey_import.py`, `checks/operations_accounting_unittest.py`.

**Frontend:** `lib/units.ts`, `lib/api.ts` (0.44.0), `lib/rigWell.ts`, `lib/dailyCost.ts`, `components/WellConfigurationDialog.tsx`, `components/daily-cost/*` (line dialog, bulk/consumable scope), `pages/DailyCostManagement.tsx`, `pages/DailyCostSheet.tsx`, `pages/BusinessDashboard.tsx`.

**Docs:** this report; `docs/reviews/drilling-paths/baseline-pytest-failures.md`; regenerated `docs/SECURITY_ROUTE_INVENTORY.json`; `.agent/memory/architecture.dot`.

---

## 9. Risks and open items (honest ledger)

| # | Item | Severity | Status |
|---|---|---|---|
| 1 | Full `pytest -q` battery not run this cycle (instruction) — new suites and the 34 daily-cost failures need one clean run against this exact tree | **High for release gate** | Pending next verification pass; baseline separately recorded |
| 2 | A01–A46 matrix incomplete (see §2.3): multi-AFE budgets, all later-item entry paths, concurrency (A43, PostgreSQL), grand E2E (A46) | **High for release gate** | Open — tests to be written |
| 3 | Frontend dialog identity round-trip (Bug B) verified only through backend contracts + typecheck/build; no browser run | Medium | Open — browser walkthrough pending |
| 4 | `npm ci` engine pin vs sandbox node patch level (§6 note) | Low | Documented workaround; CI unaffected |
| 5 | Scope P6/P7/P8 partially verified (Operations/surveys/report consumers touched only for unit strings) | Medium | Needs the pytest battery + report diff |
| 6 | PostgreSQL multi-session behaviors (path numbering, snapshot first-use races) untested — SQLite only in this environment | Medium | Requires PG CI leg (`TEST_DATABASE_URL`) |
| 7 | Baseline failure head list not yet captured into `baseline-pytest-failures.md` (tail only; full list pending pristine re-run) | Low | Pending |
| 8 | Enhanced writes remain OFF; live activation, actual data conversion and deployment are separate operator decisions (§9.1) | By design | Unchanged |

**Release gate position:** no production-ready claim is made. Compatibility mode (rollout OFF) is retained; items 1–3 must close before the release gate in plan §11 can pass.
