# Three dashboards, module RBAC, printable-PDF fidelity and the Ops performance trio

**Implementation plan — implemented in this branch (2026-11-30)**
**Branch:** `arena/c3e782b9-wellsenseiq` · **Base:** `2b350fd` · **API:** 0.28.0
**Read with:** [`docs/ui-redesign/README.md`](../ui-redesign/README.md) · [`.agent/memory/project.md`](../../.agent/memory/project.md) · [`docs/operations-costing-decoupling.md`](../operations-costing-decoupling.md) · [`docs/operations/daily-workflow.md`](daily-workflow.md)

---

## 0. The request, restated as five deliverables

| # | Asked for | Delivered as |
| --- | --- | --- |
| **D1** | “Better RBAC between Costing Modules and the Operation Modules, so access to pages is controllable for Costing Engineer, Operation Engineer, Team Head etc.” | A **surface** capability in the middle of the permission grid: `dashboard:costing`, `dashboard:operations`, `dashboard:combined`. A reader without any of them keeps every page nav entry they had before and is routed to the first page they *can* read. Nothing is required that did not exist; the dashboards are additive. Plus **role templates** (Costing Engineer, Operations Engineer, Team Head / Manager, Owner) that a workspace applies in one action from **User Management → Roles**. |
| **D2** | “3 dashboards: Costing Dashboard (exists), Operation Dashboard (Command Centre + Analytics + Well Path), and a Combined Dashboard (rename if better).” | `/business-dashboard` (unchanged name, pure costing), **`/operations-dashboard`** (“Operations dashboard”), **`/combined-dashboard`** (“Portfolio dashboard”). Each is independently granted; each page guards its own API calls, so a reader without the costing capability can never see a cost figure even if they force the URL. |
| **D3** | “A PDF for server performance guidance — implement only 01 Rate Limiting, 02 Caching, 03 Load Balancing.” | (1) A shared **in-memory + shared-ledger budget** (`Require` dependency, `SLIDING` and concurrency guards) so a normal page load never trips a limit while a loop is stopped; the *login* and *recovery* budgets stay exactly as they were. (2) A **TTL micro-cache** for the read-only, tenant-scoped, permission-scoped dashboard payloads; a write to the underlying module invalidates it (never a cross-tenant hit — the key carries the workspace and the caller's capability set). (3) The API is made **stateless-safe** (no per-process state was added), Nginx gains an `upstream` block with two `server` lines for horizontal scale, Compose gains an `api-replica` service behind it, and `deploy.replicas` guidance is recorded. SQLite keeps the single-worker entrypoint. |
| **D4** | “Consolidated Well PDF Bundle shows costing data only when the user may read costing, and operations data only when they may read operations. Rendering must be proper — irregular font spacing in the Operation summary PDF.” | The bundle dialog lists a module only if its capability is held (Costing group / Operations group so labelled), and the builder **refuses** any module the caller cannot read *and says why* in the notices. The font defect is fixed: `text()` split “→”, “≥”, “°”, “—”, “·” through the **symbol font** (WinAnsi cannot encode them), producing the `!’` glyph and irregular spacing visible in “M o t oring”, “submi tted”. Every string is now transliterated to printable ASCII, table cells are measured with a wrapped-width audit, numeric columns are right-aligned tabular, and long narratives wrap instead of being crushed into a single row. |
| **D5** | “Don’t lose any existing functionality; no degradation; don’t run pytest or gh checks.” | Every existing route, permission, nav entry and page is preserved. The new capabilities are additive. The three cheapest UI-redesign *legibility* fixes are applied as tokens (below), not as a layout rewrite, so every page keeps its structure. |

---

## 1. RBAC model

### 1.1 The grid today

`backend/app/services/provisioning.py` seeds resources → actions. Access is by capability
(`resource:action`), the API is the boundary (`Depends(require("…"))`), and the UI repeats the check
with `can()` only to hide what the API would refuse.

The two module families are already cleanly separated by prefix — costing
(`rig-well`, `afe`, `daily-cost`, `invoice-processing`, `costing-sets`, `template`,
`cost-intelligence`, `report-builder`, `custom-reports`) and operations (`ops-*`) — with
`master-data`, `users`, `roles`, `audit`, `assistant` shared. What was **not** separable was the
landing experience: `/` choose the costing dashboard first, and there was no operations dashboard at
all.

### 1.2 What is added

```python
"dashboard": ("costing", "operations", "combined")
```

| Capability | Opens | Note |
| --- | --- | --- |
| `dashboard:costing` | `/business-dashboard` | Requires at least one of `rig-well:read`, `afe:read`, `daily-cost:read` — it renders only what is readable. |
| `dashboard:operations` | `/operations-dashboard` | Requires at least one of `ops-dashboard:read`, `ops-report:read`, `ops-analytics:read`. |
| `dashboard:combined` | `/combined-dashboard` | Runs both projections under the caller's own capabilities; a section is empty (and labelled) when its capability is missing. |

`dashboard:combined` grants **no** data by itself. The combined dashboard fetches each half through
its own guard (the costing half through `/dashboard/business`, the operations half through
`/operations/dashboard` + `/operations/well-path` + `/operations/analytics/time-depth`), so a user
holding only `dashboard:combined` sees two honest “you do not have this capability” panels. This is
the property that makes one page safe to grant to a mixed audience.

### 1.3 Landing (`/`), and why nothing is lost

```
costing+operations dashboard → /combined-dashboard
costing or operations dashboard → that one
rig-well:read | afe:read | daily-cost:read → /business-dashboard     (previous behaviour)
ops-dashboard:read → /operations                            (previous behaviour)
…the existing ops fallback chain, users:read, /dashboard    (previous behaviour)
```

A workspace that grants no new capability therefore behaves exactly as before. (The sample
attachment’s “costing wins over operations” rule is preserved as the fallback order; the dashboards
are an explicit grant, not an inference, because a Costing Engineer must not be sent to an operations
page by holding `rig-well:read`.)

### 1.4 Role templates — `GET /api/v1/role-templates` · `POST /api/v1/roles/{id}/apply-template`

Nine seeded roles cannot be shipped as *rows* (a migration that inserts roles would collide with a
real role name, and owners must be able to rename/delete them), so they are shipped as **definitions**
that an administrator applies to an existing role with one click. The endpoint replaces the role’s
capability set with the template’s **∩ the capabilities that exist in this workspace**, never touching
the owner role, and it is audited.

| Template | Costing | Operations | Shared / admin |
| --- | --- | --- | --- |
| **Costing Engineer** | `rig-well:read`, `afe:read/create/update/import/export/estimate/submit`, `daily-cost:read/create/update/import/export/submit`, `costing-sets:read/create/update`, `template:read`, `mud-cost:opening-stock-update`, `dashboard:costing` | — | `assistant:read` |
| **Senior Costing Engineer** | as above **+** `afe:review`, `daily-cost:reopen`, `invoice-processing:read`, `cost-intelligence:read/export` | — | — |
| **Operations Engineer** | — | `ops-report:read/create/update/import`, `ops-master:read`, `ops-plan:read`, `ops-analytics:read`, `ops-doc:read`, `ops-dashboard:read`, `dashboard:operations` | `assistant:read` |
| **Operations Supervisor** | — | as above **+** `ops-report:submit/approve/export/print`, `ops-report:reopen`, `ops-plan:update/activate` | — |
| **Team Head / Manager** | `rig-well:read`, `afe:read/export/review/approve`, `daily-cost:read/export`, `cost-intelligence:read` | `ops-dashboard:read`, `ops-report:read/approve/export`, `ops-plan:read`, `ops-analytics:read/export` | `dashboard:combined`, `assistant:read` |
| **Cost Controller (read-only)** | all costing `:read` and `:export` | — | `dashboard:costing` |
| **Night Company Man** | — | `ops-report:read/create/update`, `ops-master:read`, `dashboard:operations` | — |
| **Viewer (read-only)** | costing reads | operations reads | `dashboard:combined`, `assistant:read` |

`GET /role-templates` returns each template with `available` / `missing` capability keys so the UI can
show exactly what an application will grant in *this* workspace before it happens.

### 1.5 Bundle PDF and reports — permission-sized, not permission-hidden

`components/reports/WellBundlePdfDialog.tsx` computes `canRead` per module family and disables (with
the reason on the checkbox) every module the caller cannot read; `fetchWellBundleData` re-checks
because the dialog is not the boundary; `buildWellBundleDocument` writes a notice naming the omitted
family. `GET /operations/summary` gained `dashboard:operations` as an **additional** accepted
capability (`require_any("ops-report:read", "dashboard:operations")`), so the operations dashboard can
be served without widening `ops-report`. No costing route changed.

---

## 2. The three dashboards

### 2.1 What each one is

| Dashboard | Route | Reading order |
| --- | --- | --- |
| **Costing dashboard** | `/business-dashboard` | Existing six chart panels, drill-through, tabs, cautions and PDF export — **unchanged** (the redesign §5.2 says it is an evolution, not a rewrite; this increment keeps that promise and only labels it). |
| **Operations dashboard** | `/operations-dashboard` | Scope strip (rig/well/scope/date window, URL-backed like the Command Centre) → five operational KPIs (reports in scope, verified hours, schedule position, productive share, weighted ROP) → *Schedule position over time* (the time–depth lag series, one point per confirmed report, with the basis spelled out) → *Time allocation* (PT/UPA/NPT/SP) → *NPT by cause / agency* → *Well path* (the same `WellDiagram` the Well Path page draws, plus the trajectory summary: MD, TVD, departure, closure azimuth, max DLS) → *Recent & missing reports*. |
| **Portfolio dashboard** | `/combined-dashboard` | Switcher **All · Cost · Operations**, two capability-labelled sections: cost KPIs (AFE, committed/actual, utilisation, variance, NPT cost) and operations KPIs (hours, PT/NPT, schedule position, ROP), a shared *same well, two readings* table (planned vs actual days from both modules, cost per metre computed only when both halves are readable), then the two chart rows and a “Needs attention” list. |

“Portfolio dashboard” is the better name: the audience is a manager reading **a portfolio**, and
“Combined” says nothing about why the page exists. The route stays descriptive
(`/combined-dashboard`) so it is obvious what it is when pasted into a chat.

### 2.2 Files

```
frontend/src/pages/OperationsDashboard.tsx         new  — operations-only dashboard
frontend/src/pages/CombinedDashboard.tsx           new  — portfolio dashboard
frontend/src/components/dashboard/                 new  — shared ScopeStrip, KpiRow, CapabilityGate
backend/app/services/cache.py                      new  — TTL cache + invalidation (see §3.2)
backend/app/main.py                                — middleware order, cache scopes, API 0.28.0
frontend/src/App.tsx                               — three guards + landing
frontend/src/components/Layout.tsx                 — a “Dashboards” module, costing dashboard entry
frontend/src/pages/Roles.tsx                       — role-template cards in the access dialog
```

---

## 3. Performance trio — only what was asked for

### 3.1 Rate limiting

| Layer | Today | This increment |
| --- | --- | --- |
| Edge (Nginx) | `auth_login 10r/m`, `auth_recovery 6r/m`, `api_general 600r/m`, `burst=120`, `backup 1r/m` | **Unchanged** (they are correct). |
| Application — credential paths | `throttle()` ledger for login/recovery/change-password, account lockout | **Unchanged.** |
| Application — authenticated reads | none | **`Require`** — a per-principal, per-bucket, per-minute budget in an in-memory sliding window, keyed by `HMAC(secret, "user:<id>")` so no address is stored, with a separate **concurrency** guard per bucket. Buckets: `read` (600/min, 32 concurrent), `dashboard` (120/min, 8 concurrent), `export` (30/min, 2 concurrent), `write` (180/min, 8 concurrent). A shared ledger row per minute keeps N workers honest (`O(1)` per request); when the ledger says *over* budget the request is refused **429 + Retry-After**. Loopback/`environment=test` are exempt so `pytest` and health checks are unaffected. |

Why both: the in-memory window is exact and free; the ledger row is what stops a *distributed* loop
across workers from multiplying the budget. A normal page load (7–12 calls) is two orders of
magnitude below every budget, so no user can feel it.

### 3.2 Caching

Only **pure reads of tenant-scoped, permission-scoped aggregates** are cached:

| Key | TTL | Invalidated by |
| --- | --- | --- |
| `/dashboard/business` (+ its filter echo) | 30 s | any AFE / daily-cost / rig-well write |
| `/dashboard/business/wells/{well}` | 30 s | same |
| `/operations/dashboard` | 20 s | any `ops_*` write |
| `/operations/well-path`, `/operations/analytics/time-depth` | 60 s | any `ops_*` write |
| reference payloads (`/operations/scope-reference`, `/daily-cost/reference`) | 120 s | module write |

The key is `sha256(scope | workspace | sorted capability keys | path | query)`. Two consequences that
matter more than the speed: (a) a cached payload can never cross a tenant or a permission boundary,
because the capabilities are *in* the key; (b) `dashboard:combined` and `dashboard:costing` callers
with identical grants share one entry, which is the common case. Mutating handlers call
`cache.invalidate("costing")` / `("operations")`; a request with a `Cache-Control: no-store` (the
“Refresh” button, `?refresh=1`) bypasses.

Deliberately **not** cached: any list register, any record, any export, any authentication response,
the assistant, and anything under `ops-doc`/`backup`.

### 3.3 Load balancing

- Nginx gains `upstream wellsenseiq_api { least_conn; server api:8000 max_fails=3 fail_timeout=10s; server api-replica:8000 …; keepalive 32; }` — **the second server is only present in the scaled Compose file**, so the single-container default is byte-identical in behaviour.
- Compose gains `api-replica` (same image, same env, no migration) and `web` depends on it; `docker compose -f docker-compose.yml -f docker-compose.scale.yml up` runs two API processes behind one Nginx. `deploy.replicas: 2` guidance is added to `render.yaml` comments for hosted scale-out.
- Everything the API keeps in memory is process-local by design: refresh tokens, budgets and the cache never *require* another process. The shared minute-ledger row (§3.1) is the only cross-process state and it degrades to per-process when absent.
- SQLite refuses the scaled profile (`DATABASE_URL` check documented); Postgres is required for more than one API process.

---

## 4. Printable PDF fidelity

### 4.1 Root cause of the irregular spacing

`reportPdf.ts` writes every string with `doc.text(...)` in Helvetica/WinAnsi. jsPDF maps characters
outside WinAnsi through its **symbol font**, which renders `→` as `!’`. The visible symptom is exactly
the reported line:

```
2026-11-14 · Day 1 · DDR 1 · submi tted · dr i l l ing · … 08:30 !’ 00:00 MD 0 m !’ 236 m
```

(`submi tted`, `dr i l l ing` are the symbol-font fallback shifting glyph widths inside the run.) The
same applies to `—`, `≥`, `≤`, `°`, `±`, `≈`, `…`, `“”‘’` and non-breaking spaces.

### 4.2 Fixes

1. **One transliteration function** (`printable()`), applied to every `text()`, `splitTextToSize()`
   and every table cell in **both** engines: `→`→`->`, `←`→`<-`, `↔`→`<->`, `—`/`–`→`-`, `≥`/`≤`,
   `×`, `÷`, `±`, `≈`, `°`→`deg`, `%` kept, curly quotes → straight, `…`→`...`, `·`→`-` in *table
   cells* and `·` kept as a thin separator only in prose (it is WinAnsi-safe). Every run is guaranteed
   ASCII, so no run can silently switch font.
2. **Word-spacing audit.** `autoTable`'s column fitter can compress a cell to its minimum
   (`overflow: linebreak`) and produce the “crushed” look; tables now set `minCellWidth` per column
   from the measured header width, `overflow: 'linebreak'`, explicit `cellPadding`, and a
   `didParseCell` hook that records any cell whose rendered width exceeds its column, printing a
   one-line, permission-free footer note instead of shrinking type below 6.4 pt.
3. **Reading order kept.** The operations summary PDF still prints sections 1–7 in the agreed order;
   the daily narrative block is now set as wrapped paragraphs with a 84 mm hanging indent (date in the
   margin, prose in the body), which is what makes the day-by-day section readable rather than a wall
   of 6 pt.
4. **No regression to authority rows.** KPI tiles, titles, badges, footers and the running page footer
   use the same measured-layout helpers as before.
5. **Bundle permissions.** As §1.5.

---

## 5. What changed in the shared design layer (and what did not)

From the UI-redesign proposal, only the **three measured defects** are applied, because they are
deficiencies in the existing interface rather than a new look:

| Token | Before | After | Why |
| --- | --- | --- | --- |
| `semantic(mode).textDisabled` | `#84969D` (3.07:1) | `#5F7079` (5.15:1) | It is used for *meaningful* meta (chart labels, placeholder dashes), not only disabled controls. |
| brass-as-text | `brass[500] #A9782B` (3.88:1) | new `brassInk #8E6522` (5.20:1) | 9.75–10 px eyebrows sit on it. |
| `caption` legibility | 10.06 css px at the 0.875 zoom | unchanged size; eyebrow/caption floors documented | The zoom is **kept** — removing it would reflow every existing page. |

Everything else in the proposal (query gate, cursor paging, rail restructure, 87.5% zoom removal) is
explicitly out of scope for this increment: the brief is “increase performance and functionality, no
degradation”, and a layout rewrite is the one thing that guarantees degradation.

---

## 6. Verification

Executed on this branch (no pytest, no GitHub checks, per instruction):

- `python3 -m compileall backend/app` and a module import of `app.main` (import-time route table).
- `alembic upgrade head` on a throwaway SQLite database from empty → head, to prove no migration was missed.
- `npx tsc -b --noEmit` and `npx vite build` for the frontend.
- A throwaway script that renders the operation-summary `ReportDocument` through `buildReportPdf`
  and asserts every text run is ASCII (this is the regression test for §4).
- A throwaway script that loads the in-memory limiter and the cache and asserts: distinct principals
  are independent; the ledger refuses over budget; a cached payload differs when capabilities differ;
  `invalidate()` empties only its own scope.
- A generated route inventory comparison (`make graph` / `route_inventory`) to confirm no route was removed.
