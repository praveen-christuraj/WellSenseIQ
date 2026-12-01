# Dashboards, page-level RBAC and the performance trio

Status: **implemented** (API 0.28.0). This document is the reference for the four
things that changed together, because they are one change: the workspace now has
three dashboards, an administrator can grant each module separately, and the API
answers repeated reads from a short-lived cache instead of recomputing them.

The original plan, including the capability grid and the verification list, is in
[`dashboards-rbac-performance-plan.md`](dashboards-rbac-performance-plan.md).

---

## 1. The page families

Costing and Well Operations are **sibling modules**. There is no foreign key
between an `ops_*` row and a costing row, and no service reads across the
boundary (`docs/operations-costing-decoupling.md`). Every screen therefore belongs
to exactly one family, and the shared surfaces (master data, users, roles,
audit, the assistant) belong to neither.

| Family | Pages | Read capability that opens it |
| --- | --- | --- |
| **Costing** | Rig & Well, AFE & estimates, Daily cost (register, sheet, analysis, LIH, fuel, mud, NDT), Invoice processing, Costing sets, Record templates, Cost intelligence, costing reports | any of `rig-well:read`, `afe:read`, `daily-cost:read` |
| **Operations** | Command Centre, Daily reports, Programme, Operation summary, Well Path, Analytics, Documents, Code library, Settings, Engineering calculation, Guide | any of `ops-dashboard:read`, `ops-report:read`, `ops-analytics:read` |
| **Workspace** | Master data, users, roles, permissions, assignments, audit, backup, tasks, assistant | their own capability |

`frontend/src/lib/moduleAccess.ts` is the single place this table is encoded for
the browser. If a page is added to a family, it is added there once; the rail,
the landing redirect and the PDF bundle all read from it.

## 2. The three dashboards

| Dashboard | Route | Data capabilities it needs | Figures it shows |
| --- | --- | --- | --- |
| **Costing Dashboard** | `/business-dashboard` | any costing read capability | `GET /dashboard/business` — AFE, actual, balance, utilisation, well × cost matrix |
| **Operations Dashboard** | `/operations-dashboard` | `ops-dashboard:read` for the KPIs, `ops-analytics:read` for the curve, any ops read for the geometry | `GET /operations/dashboard`, `GET /operations/analytics/time-depth`, `GET /operations/well-path` |
| **Portfolio Overview** | `/combined-dashboard` | at least one family readable; both are drawn when both are readable | the two dashboards' own endpoints, side by side, plus one comparison chart |

### 2.1 Portfolio Overview is not a join

The combined page is called **Portfolio Overview** in the interface (the request
allowed a better name). It does not merge the two datasets and it does not invent
a relationship between them. It calls each service on its own terms at the same
scope and range and places the answers side by side, then draws one chart with two
independent series — daily actual cost on the left axis, NPT hours on the right —
so a reader can see whether a cost rise coincides with a downtime rise. The
caption says plainly that a shared rise is a question, not evidence.

### 2.2 A half the caller cannot read says so

Every dashboard panel is independently permitted, and a panel the caller may not
read renders a **named** state rather than an empty box:

> *Costing is not permitted for this account. It needs one of `rig-well:read`,
> `afe:read` or `daily-cost:read`.*

The alternative — omitting the panel — is indistinguishable from a bug, and the
alternative after that — showing a zero — is a false fact. A reader with only one
family sees that family plus one sentence saying the other half is not shown and
that no figure from it is implied.

### 2.3 Which dashboard links the rail shows

`dashboardLinks(can)` in the same module, kept consistent with the landing order
by construction (an invariant test walks all 4,096 combinations of the relevant
capabilities and asserts that no rail link is shown for a page the route guard
refuses, and no dashboard landing target lacks a rail link):

| Link | Shown when |
| --- | --- |
| Costing Dashboard | any costing read capability — **the exact rule that shipped before**, so no existing reader loses the link |
| Operations Dashboard | operations dashboard data readable (`ops-dashboard:read`, `ops-report:read` or `ops-analytics:read`) |
| Portfolio Overview | `dashboard:combined` over a readable family, **or** both dashboards over both readable families (the case landing rule 2 selects) |

The third row matters: without it a Team Head holding both dashboards lands on the
Portfolio Overview but has no rail entry back to it.

### 2.4 Landing order

`landingRoute(can)` in `moduleAccess.ts`, in order:

1. `dashboard:combined` **and** at least one family readable → `/combined-dashboard`
2. `dashboard:costing` **and** `dashboard:operations` (both readable) → `/combined-dashboard`
3. `dashboard:costing` (readable) → `/business-dashboard`
4. `dashboard:operations` (readable) → `/operations-dashboard`
5. otherwise the **previous rule, unchanged**: costing reader → `/business-dashboard`,
   then the operations fallback chain (`/operations`, `/operations/plans`,
   `/operations/reports`, `/operations/analytics`, `/operations/library`,
   `/operations/settings`, `/operations/documents`), then `/users` or `/dashboard`

Rule 5 is the upgrade guarantee: a workspace that grants no dashboard capability
sees exactly the home page it saw before 0.28.0.

The rail does not show a group for the generic `/dashboard`; it keeps a **Home
overview** entry only for an account that may open none of the three dashboards,
so rule 5's landing page is never unreachable from the rail. Everyone else reaches
`/dashboard` from `⌘K`.

### 2.5 The Costing Dashboard's scope is in the URL

`BusinessDashboard.tsx` reads and writes the applied scope as
`?from&to&rig&well&afe&afe_type&status&currency&draft` (`draft=0` means submitted
only). With no parameters it opens on the current year; `?all=1` is the all-time
view the *Reset* action produces. Applying a filter is a history entry, so Back
undoes it, and a pasted link restores the same dashboard for a colleague. The
exported file name and the audit entry are unchanged.

## 3. Page-level RBAC

### 3.1 The capability model did not tighten

`dashboard:costing`, `dashboard:operations` and `dashboard:combined` are
**additive**. They grant no data on their own: every figure still requires the
underlying read capability, and the route guards require both. Granting
`dashboard:operations` to an account with no `ops-*` capability opens a page whose
panels all say "not permitted" — it does not open the data. This means an existing
workspace's effective access is unchanged by the upgrade, which was the
requirement.

### 3.2 Role templates

Nine seeded starting points, in `backend/app/services/role_templates.py`. A
template is a *set of capabilities for a job*, not a role; applying one writes an
ordinary grant set that can then be edited capability by capability.

| Template | Capabilities | Intended holder |
| --- | ---: | --- |
| Costing Engineer | 28 | enters daily cost, keeps AFE estimates |
| Senior Costing Engineer | 34 | the above plus invoice processing and cost intelligence |
| Cost Controller | 15 | reads every costing figure, writes nothing but approvals |
| Operations Engineer | 15 | writes daily operations reports |
| Operations Supervisor | 24 | reports plus programme and library maintenance |
| Night Company Man | 6 | the smallest set that lets a night shift file a report |
| Team Head | 18 | both families, read-only dashboards, approves |
| Operations Reader | 11 | reads operations, writes nothing |
| Viewer | 26 | read-only across both families |

Endpoints:

```
GET  /api/v1/role-templates                  roles:read
     -> [{ key, name, summary, groups, capabilities, available, missing }]

POST /api/v1/roles/{role_id}/apply-template   assignments:write
     { "template": "costing-engineer", "mode": "replace" | "add" }
```

`available` is what this workspace provisions; `missing` is what the build
expects but the workspace lacks. The card in **Roles → Access** prints `missing`
in warning ink so a partial application is never a surprise.

Rules enforced by the route, not the dialog:

* the owner role is immutable — `apply-template` refuses it;
* a caller who is not the owner may only grant capabilities they themselves
  hold, so the template cannot be used to escalate;
* the application is audited (`role.template.applied` with the template key and
  mode).

The dialog (`frontend/src/pages/Roles.tsx`) fetches the list once on first open,
offers **Add** (append) and **Replace** (overwrite), and re-reads the role after
each application so the checkboxes below show what the server actually holds.

### 3.3 Per-page grants in practice

To give an accountant the costing register but not the dashboard:

1. Roles → the role → **Access**
2. untick `dashboard:costing`
3. tick `rig-well:read`, `afe:read`, `daily-cost:read`

They keep every costing page and lose the dashboard link from the rail, because
the rail asks `dashboardLinks(can)` and the route guard asks for the same
capability. To give a night shift the smallest useful set: apply the **Night
Company Man** template — six capabilities, no dashboards, no registers.

## 4. The performance trio

Only these three items were implemented, as instructed: **rate limiting**,
**caching**, **load balancing**. Nothing else in the guidance PDF was attempted
because the PDF was not available.

### 4.1 Rate limiting — two layers, different jobs

**Edge (nginx).** `limit_req` zones keyed on the client address, unchanged from
before this work:

| Zone | Rate | Where |
| --- | --- | --- |
| `auth_login` | 10 r/m, burst 5 | `POST /api/v1/auth/login` |
| `auth_recovery` | 6 r/m, burst 5 | refresh, forgot, reset, change password |
| `api_general` | 600 r/m, burst 120 | every other `/api/` route |
| `api_backup_import` | 1 r/m, burst 2 | archive import |

These are shared by every replica, so they remain authoritative whatever the
replica count.

**API (`RequestBudgetMiddleware`).** Keyed on the *principal* rather than the
address, so three people behind one office NAT do not share a budget and one
person with three tabs cannot exceed their own:

| Bucket | Per minute | Concurrent | Applies to |
| --- | ---: | ---: | --- |
| `read` | 600 | 32 | GET on ordinary routes |
| `dashboard` | 120 | 8 | `/dashboard/*`, `/operations/dashboard`, analytics, well-path, summary |
| `export` | 30 | 2 | `/export-audit`, `/print-audit`, `/export`, `.csv`, `.xlsx` |
| `write` | 180 | 8 | POST/PUT/PATCH/DELETE |

A refusal is `429` with the project's usual `{"detail": …}` shape and a
`Retry-After` header, so the existing error pop-up explains it:

```json
{ "detail": "This account is making too many dashboard requests. Wait 1 second and try again. If a page is polling by itself, close the extra tabs." }
```

Every successful response carries `X-RateLimit-Bucket`, `X-RateLimit-Limit` and
`X-RateLimit-Concurrency`, so a support engineer can see which budget applies
without reading the source.

**Exempt, deliberately:** `/api/health`, `/docs`, `/redoc`, `/openapi.json`, and
every `/api/v1/auth/*` route (those keep their existing database ledger, account
lockout and nginx zone). Loopback peers — the container health probe, the test
client — never spend a person's budget.

**Per process.** The window lives in the process, so N replicas allow roughly
N × the budget. This is why the scale file documents 2–4 replicas rather than
"as many as you like"; nginx remains the shared ceiling.

### 4.2 Caching — inside the route, never in front of it

The cache is spent **after** authentication and the capability check, inside the
route, via `cached_read(...)`. It is not an ASGI middleware. The reason is
decisive: a response cached in front of the route cannot know the caller's
capability set, and this API strips figures a caller may not read — so a
middleware cache would serve one account's figures to another. Keying after the
check makes that impossible by construction.

Key material:

```
scope : organization : sorted(capabilities) : path : query
```

Two callers in one workspace with different grants therefore get *different*
entries, which is correct; two callers with the same grants share one, which is
the common case in a team.

| Scope | TTL | Endpoints |
| --- | ---: | --- |
| `costing` | 30 s | `/dashboard/business`, `/dashboard/business/wells/{id}` |
| `operations` | 30 s | `/operations/dashboard` |
| `operations` | 60 s | `/operations/analytics/time-depth`, `/operations/well-path` |
| `shared` | 120 s | reference lists |

Invalidation is coarse and explicit (`invalidate_for` in
`backend/app/core/performance.py`): any successful non-safe write to a costing
prefix clears `costing` and `shared`; any write under `/operations` clears
`operations` and `shared`; a write that moves nothing clears nothing. Guessing
which projection a write affects would be worse than clearing two.

A read can bypass the cache with `?refresh=1`. The cache is bounded (512 entries,
LRU, oldest-first eviction). Counters (`entries`, `hits`, `misses`, per-scope
counts) are exposed on `app.services.cache.stats()` for a developer console or a
future admin panel; **no HTTP route exposes them today**, because a cache
hit-ratio endpoint is an operational metric, not a product feature, and adding one
would be a new surface rather than part of this change.

**`Cache-Control: no-store` is unchanged** on API responses: this cache is a
server-side computation cache, not a licence for browsers to keep figures.

### 4.3 Load balancing — one image, a swap of one include

The API is addressed through a named upstream (`frontend/wcp-upstream.conf`),
never by `proxy_pass http://api:8000`. Default:

```nginx
upstream wellsenseiq_api {
    least_conn;
    server api:8000 max_fails=3 fail_timeout=10s;
    keepalive 32;
    keepalive_requests 1000;
    keepalive_timeout 60s;
}
```

Two replicas, installed by `docker-compose.scale.yml`
(`frontend/wcp-upstream.scale.conf`): identical except for a second `server`.

```bash
make up-scale      # docker compose -f docker-compose.yml -f docker-compose.scale.yml up -d --build
make nginx-check   # asserts the two files differ only in the server list
```

Why an include rather than a second vhost: `nginx.conf` contains build-time
substitutions (`__NGINX_SERVER_NAMES__`, `__CSP_UPGRADE__`) and the security
headers. A second copy of the vhost would need those repeated, and a forgotten
substitution is a silent security downgrade. `make nginx-check` fails if the
vhost starts naming `api:8000` directly, if the default upstream names
`api-replica` (nginx resolves upstream names at startup and would not start), or
if the two upstream files drift apart.

**What the replica does not do:** run migrations. Two containers racing
`alembic upgrade head` is how a schema ends up half applied, so the one-shot
`migrate` service owns it and `api-replica` waits for `service_completed_successfully`
like `api` does. It also sets `BOOTSTRAP_ADMIN_ON_STARTUP=false` so a second
administrator is never created.

**What is not shared:** the read cache and the budget windows. Both are
per-process by design; the scale file states the consequence (N × budget, cache
stale for at most one TTL on the other replica) instead of hiding it.

**SQLite is not supported by the scale file.** One SQLite file cannot be written
by two processes safely.

## 5. Verification performed

Everything below was exercised against a throwaway SQLite database, without
running the project's pytest suite or any GitHub checks, as instructed.

* `from app.main import app` imports; OpenAPI reports 565 paths and
  `/api/v1/role-templates` is present; `/api/health` reports `0.28.0`.
* `provision(...)` creates 171 capabilities; all nine templates resolve with
  `missing == []`.
* Login, `GET /role-templates` (9 rows), and both dashboards return 200.
* Budget: the `dashboard` bucket refuses at request 124 (limit 120 + refill) with
  429, `Retry-After: 1` and the `{"detail"}` body; loopback and `/api/health` are
  never refused.
* Cache: a second identical read is a hit; a costing write clears `costing` and
  leaves `operations`; an operations write clears `operations` and leaves
  `costing`; a GET clears nothing.
* `invalidate_for` returns the exact counts for six path/method pairs.
* `make nginx-check` passes, and fails when the replica is named in the default
  upstream or when a `proxy_pass` bypasses the upstream.
* `npx tsc -b --noEmit` and `npx vite build` are green.

## 6. What a workspace administrator should do after upgrading

1. Nothing — the upgrade preserves existing access. Every route keeps its old
   capability and the landing rule falls back to the old order.
2. Optionally grant `dashboard:costing` / `dashboard:operations` /
   `dashboard:combined` to name each dashboard explicitly.
3. Optionally apply a template to a new role instead of ticking 28 boxes.
4. If running more than one replica, read §4.3 first and keep N ≤ 4.
