# Pilot API contract and permission matrix

**Stage A deliverable.** Everything here was read from the repository at
`arena/c7e3e6f9-wellsenseiq` (base `157f9ea`); nothing was inferred from the mobile code. The
pilot consumes exactly these routes and no others. `API_VERSION = "0.44.0"` in
`backend/app/core/version.py`, and every router is mounted under `/api/v1`
(`backend/app/main.py`).

## 1. Routes the pilot uses

| # | Purpose | Method | Path | Sent by | Parameters | Permission |
|---|---|---|---|---|---|---|
| 1 | Establish a session | `POST` | `/api/v1/auth/login` | `sign_in_screen` | body `LoginInput{organization (slug, 1–80), email, password (1–128)}` | none (public) |
| 2 | Renew an expired access token | `POST` | `/api/v1/auth/refresh` | `HttpApiClient._refreshOnce` | HttpOnly `refresh_token` cookie, scoped to `/api/v1/auth` | the cookie |
| 3 | End this device's session | `POST` | `/api/v1/auth/logout` | account sheet | `refresh_token` cookie | the cookie |
| 4 | Identity, roles and permission keys | `GET` | `/api/v1/auth/me` | `SessionGate`, `SessionManager.revalidate` | — | authenticated |
| 5 | Business dashboard | `GET` | `/api/v1/dashboard/business` | Home, Dashboard | `from`, `to`, `rig_id`, `well_id`, `afe_id`, `afe_type`, `well_status`, `currency`, `include_draft` | any of `rig-well:read`, `afe:read`, `daily-cost:read` |
| 6 | Well drill-through | `GET` | `/api/v1/dashboard/business/wells/{well_id}` | Well detail | `from`, `to`, `currency`, `include_draft`, `scope=drilling\|completion` | same as #5 |

Everything else is refused by `mobile/lib/core/http/read_only_guard.dart` before a socket is
opened, including these writes that exist in the same router:

| Not used | Why |
|---|---|
| `POST /api/v1/dashboard/business/export-audit` | A write (it records an export audit row). Stages A–C never export. |
| `POST /api/v1/auth/change-password`, `/auth/logout-all` | Account administration; the pilot sends the user to the web application instead. |
| `POST /api/v1/daily-cost/*`, `/api/v1/afe/*`, `/api/v1/ops-report/*`, `/api/v1/reconciliation/*`, `/api/v1/report-builder/*`, `/api/v1/assistant/*` | Business writes, approvals, AI actions — out of scope for stages A–C. |

## 2. Authentication and session semantics

* **Access token** — `Authorization: Bearer <access_token>`, short-lived (`expires_in` seconds).
  The pilot keeps it in memory only; it is never written to storage.
* **Refresh token** — an HttpOnly, `Secure`, `SameSite` cookie named `refresh_token`, path-scoped
  to `/api/v1/auth`, rotated on every refresh. Replaying a spent token revokes the whole chain
  (`backend/app/api/auth.py`), which is why the pilot abandons the session instead of guessing
  when a refresh is ambiguous (timeout/offline) — see `pilot-report.md` §7.
* **Tenant isolation** — the token carries `sub`, `org` and `ver`; `deps.py` rejects a token whose
  organisation or `token_version` no longer matches the user. The app therefore never sends an
  organisation parameter on a data read: the workspace lives in the token, not the query string.
* **Password gate** — while `must_change_password` or `password_expired` is set, every route
  except `/api/v1/auth/*` answers **403** with "Your account requires a new password…". The pilot
  shows `password_blocked_screen` and never retries; changing a password is a write, so it stays
  in the web application.
* **Logout** — `POST /auth/logout` is cookie-based and returns `204`; the pilot reports
  `serverRevoked=false` with explicit offline wording when it cannot reach the API, rather than
  claiming a revocation that did not happen.

## 3. Response shapes the screens depend on

`BusinessDashboardOut` (`backend/app/schemas/business_dashboard.py`):

| Field | Use in the pilot |
|---|---|
| `generated_at` | shown as "API timestamp" so a reviewer can see the server's clock |
| `include_draft`, `currency`, `default_currency` | scope bar |
| `capabilities{plan, budget, actuals}` | section gating: a `false` capability means the section is absent/null and the UI says *why* — it never renders `0` |
| `kpis.*` | the KPI grid; money arrives as a **plain decimal string** with three decimals |
| `alerts[]` | server-authored notes, reproduced verbatim |
| `well_statuses[]`, `afe_statuses[]`, `cost_groups[]`, `classification[]` | slice charts with server-computed `share` |
| `daily[]` | the trend (`cost_date`, `actual`, `cumulative`, `npt`, `upa`, `sheets`) |
| `rigs[]`, `wells[]`, `afes[]` | tables and the AFE positions list |
| `excluded_afe_count`, `excluded_entry_count` | the "not included, different currency" note |
| `filters.rigs/wells/afes/currencies/afe_types` | the filter sheet's options, always server-authored |

`DashboardWellDetail` adds `well` (one `DashboardWellRow`), `afes[]`, `daily[]`, `sheets[]`,
`classification[]`, `cost_groups[]`, `activities[]`, `sections[]`, `notes[]`.

`MeOut` provides `id`, `email`, `full_name`, `organization{name, slug}`, `is_owner`,
`permission_keys[]`, `must_change_password`, `password_expired`, `roles[]`. Navigation is derived
from `permission_keys`/`is_owner` — never from the presence of a button.

## 4. Money, rounding and parity rules (copied from the web client, not re-invented)

| Rule | Source of truth | Pilot behaviour |
|---|---|---|
| Amounts are decimal **strings** | `PlainDecimal` in `backend/app/schemas/invoice_management.py` | parsed into an exact `Decimal`, never `double` |
| Three business decimals | `frontend/src/lib/precision.ts` | `formatMoneyFull` → `$1,234,567.891` |
| KPI compaction at ≥ 10,000,000 | `frontend/src/lib/precision.ts` | `$10.63M`, `$1.23B`; below the threshold the full value is shown |
| U+2212 minus sign | web formatter | `−$10.00M` |
| Currency symbols | `frontend/src/lib/currency.ts` | `USD/US$ → $`, `EUR → €`, `GBP → £`, `NGN → ₦`, `CAD → C$`, `AUD → A$`, `ZAR → R`, `INR → ₹`, `AED → "AED "`; unknown codes keep the ISO code with a trailing space |
| Sums only across one currency | `services/business_dashboard.py` | the app never adds rows; it displays the server totals and repeats `excluded_*` counts |
| Missing/unauthorised | web `—` convention | `unavailableFigure` = `—`; no fabricated zero anywhere |
| Default period | `frontend/src/lib/businessDashboard.ts` | 01 Jan of the current year → today |
| Well statuses | `frontend/src/lib/rigWell.ts` | `upcoming / active / final_review / completed` with the web labels |
| AFE vocabulary | `frontend/src/lib/afe.ts` | AFE status tag, plus `OVER AFE`, `CONVERSION PENDING`, `RECONCILED` from `over_budget`, `conversion_pending`, `has_any_reconciliation` |

The app performs **no financial arithmetic**. It sums nothing, recomputes no percentage, and
derives no balance: `effective_afe_amount`, `afe_balance`, `utilisation_percent`, `day_variance`,
`share`, `cumulative` and `actual_days` are all read from the response. `Decimal` exists only to
format those strings without binary floating-point drift.

## 5. Deliberate deviations from the web client

| Deviation | Reason | Risk |
|---|---|---|
| `include_draft` is always sent explicitly, defaulting to **false** | The API defaults to `true`; a management figure must be reproducible, so the pilot states its basis and the scope bar repeats "Submitted sheets only". | A reviewer comparing with a web dashboard that has drafts on will see different totals until they include drafts. The scope bar and the filter sheet both say so. |
| No `Origin`/`Referer` header is sent | A native client is not a browser and the API's CSRF defence is aimed at browsers. | None for reads; if a future stage adds writes, the API's CSRF expectations must be reviewed first. |
| Redirects are refused (`302` → failure) | A session must not be able to leave the approved origin. | A misconfigured proxy that redirects will show an explicit error instead of silently working. |
| No production origin is compiled in | The build is a pilot; the origin comes from `--dart-define` and is validated. | A release must set `WELLSENSEIQ_API_ORIGIN`. |
| The fixture mode exists | There is no staging origin in this assignment. | Synthetic data is labelled on every screen and can never be used if a real call fails. |

## 6. Error contract

| Status | Pilot mapping | Shown as |
|---|---|---|
| 401 | `FailureKind.unauthorized` → one refresh, then sign-in | "Session note" + form |
| 403 | `FailureKind.forbidden` | the server's own `detail`, e.g. "The business dashboard requires read access to rigs and wells, AFEs or daily costs" |
| 404 | `FailureKind.notFound` | the server's `detail` |
| 422 | `FailureKind.malformed` (validation) | request rejected message; the client never retries a 4xx other than 401 |
| 5xx | `FailureKind.server` | retry offered, previous data kept and marked stale |
| Timeout / no connection | `FailureKind.timeout` / `offline` | previous data kept, stale banner, retry |
| Non-JSON body | `FailureKind.malformed` | "the API did not return JSON …" |

## 7. Server-side read-only enforcement (required, not implemented here)

Hiding buttons is not a security control, and the pilot's `ReadOnlyGuard` is only a second line of
defence inside one binary. A bearer token minted for a mobile install carries whatever authority
the account has, so **the boundary must be enforced by the server**. Recommended, for review and
out of scope for this stage:

1. **A dedicated pilot principal.** Either a read-only role for pilot accounts or a token scope
   (e.g. `scope=pilot:read`) that the API checks on every mutating route, so a token copied out of
   the app still cannot write.
2. **Route-level method policy.** A deny-by-default middleware for tokens carrying that scope:
   only `GET /auth/me`, `GET /dashboard/business*` and the three `/auth/*` session posts pass;
   everything else answers `403` with a stable code the app can show.
3. **Stop treating `export-audit` as a read.** It is a `POST` that writes an audit row; if exports
   must stay available to read-only accounts, split the audit write into its own route.
4. **Audit and rate-limit the pilot user agent.** Record `User-Agent: WellSenseIQ-Pilot/…` in the
   audit log and cap request rates per token, so a runaway client is visible.
5. **Do not widen the dashboard's gate.** `_dashboard_user` deliberately allows any source-module
   reader; the capability flags in the payload are what keep AFE amounts away from a
   `rig-well:read`-only account. Any change there must keep that property, and the mobile client
   must keep rendering from the flags rather than from what happens to be present.
6. **Confirm CSRF posture before any future write.** If a later stage ever posts from the app, the
   API's origin/CSRF expectations need an explicit, reviewed exception. Stages A–C never do.
