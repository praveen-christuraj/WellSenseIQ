# WellSenseIQ read-only Android pilot — stages A, B and C

**Branch** `arena/c7e3e6f9-wellsenseiq` · **base** `157f9eaaeac10459663c6830837180aa5256ca30` (`main`)
**Deliverable** `mobile/` (Flutter app) + `docs/mobile/` (this report, the API matrix, the toolchain evidence)
**Status** Stage C complete as authored; **nothing has been compiled or executed** — see §7.

---

## 1. What this is

A read-only Android client for WellSenseIQ that reuses the existing FastAPI endpoints and
displays the backend's own figures. It adds no financial logic: it parses the decimal strings the
API returns, formats them with the same rules as the web client, and renders them. There is no
create, update or delete path, no approval, no AFE preparation, no daily cost entry, no
reconciliation edit, no administrative screen, no Master Data write, no AI action and no offline
transaction queue — by design and by construction (`ReadOnlyGuard` refuses anything that is not
one of six read/session calls).

The pilot's three destinations are **Home**, **Business Dashboard** and **Wells**. Operations and
Reports (stages E/F) are deliberately not offered rather than shown as dead ends.

## 2. Branch and commits

| Item | Value |
|---|---|
| Branch | `arena/c7e3e6f9-wellsenseiq` (never merged, never force-pushed) |
| Base | `main` @ `157f9ea` |
| Commits | `5e02c3c` implementation (app, tests, runner, docs) + a docs follow-up recording it |
| Files touched outside `mobile/` and `docs/mobile/` | **none** |
| Backend, database, Docker, ports, workflows | **untouched** |

## 3. Feature ledger against the stage B and C acceptance criteria

### Stage B — foundation

| Requirement (docs/mobile/README.md §03) | Where | State |
|---|---|---|
| Standalone Flutter project at `mobile/`, no second repository | `mobile/pubspec.yaml` (`wellsenseiq_mobile`), zero third-party dependencies | done |
| Modular architecture: core / app / features / shared | `mobile/lib/*` | done |
| Secure authentication and session | `core/auth/session_manager.dart`, `core/http/{http_api_client,cookie_jar,credential_store}.dart`, `android/.../SecureStoreChannel.java` | done |
| Permission-aware navigation | `app/nav_destinations.dart`, `app/session_gate.dart` (`canReadDashboard` gate, "no capability" explanation) | done |
| Application shell, responsive | `app/app_shell.dart` (NavigationBar < 900 dp, NavigationRail ≥ 900 dp, hidden when fewer than two destinations) | done |
| Loading / empty / error / offline / restricted states | `shared/widgets/state_views.dart`, `shared/state/pilot_loader.dart` (keeps last data, marks stale, generation guard) | done |
| Light and dark themes | `app/theme/{design_tokens,app_theme}.dart` — Slate & Indigo tokens from `.agent/memory/design-system.md` | done |
| Phone and tablet layouts | `shared/layout/responsive.dart` (`AdaptiveGrid`, `PilotPage`, KPI column rule, ≥ 1.3 text scale → one column) | done |

### Stage C — first useful pilot

| Requirement | Where | State |
|---|---|---|
| Home with workspace, period, currency, draft basis, KPIs, alerts | `features/home/presentation/home_screen.dart` | done |
| Business Dashboard with interactive KPI cards | `features/dashboard/presentation/dashboard_screen.dart` (12 KPIs, tap → charts / AFE positions / well list) | done |
| Charts | `shared/charts/*` — daily cost trend (per day / running total) drawn with `CustomPainter`, slice bars, **every chart paired with a data table** for accessibility | done |
| Rig filter | dashboard `ChoiceChip` row (`scope.setRig`) + filter sheet | done |
| Well list | `features/wells/presentation/well_list_screen.dart` (code/name search, rig, four statuses, "N of M wells", reset) | done |
| Well detail with AFE positions and daily expenditure trend | `features/wells/presentation/well_detail_screen.dart` (8 KPI cards, AFE table with `OVER AFE` / `CONVERSION PENDING` / `RECONCILED` tags, per-AFE currency note, sections, sheets, activities, API notes) | done |
| Date and currency filters | filter sheet (`PeriodPreset`: current year / last 90 / last 30 / all cost dates / custom), currency from `filters.currencies` | done |
| Authorised Include Drafts | `features/dashboard/presentation/widgets/filter_actions.dart` — enabled only when `capabilities.actuals && user.canReadActuals`, otherwise disabled with the `daily-cost:read` explanation | done |
| Filter and scroll preservation on Back | one `FilterScope` above the tabs and pushed routes; `IndexedStack` keeps screens alive; the well detail route joins the same scope | done |
| No hardcoded production values | every figure comes from the payload; the only constant numbers in the UI are labels and the plan/actual basis explanations | done |
| Synthetic fixtures clearly identified | `assets/fixtures/*` + `SYNTHETIC` pill, banner, alert row and footer on every screen | done |

## 4. Architecture

```text
mobile/lib/                           10,841 lines of Dart, 0 pub.dev dependencies
├── main.dart
├── app/             bootstrap (fixture | staging | blocked), AppScope, SessionGate,
│                    AppShell, navigation gating, PilotSettings, theme + design tokens
├── core/
│   ├── decimal/     exact Decimal (parse, add, compare, divideRounded, format)
│   ├── format/      money/scalar formatting identical to the web client
│   ├── time/        IsoDate, API timestamp formatting
│   ├── json/        tolerant readers for the response contract
│   ├── errors/      AppFailure (kind, server detail, requiresSignIn, isRestriction)
│   ├── config/      AppConfig (origin validation, data-source choice, never falls back)
│   ├── auth/        SessionUser (permission helpers), SessionManager (state machine)
│   ├── http/        ApiRequest, ReadOnlyGuard, CookieJar, CredentialStore, Transport,
│   │                HttpApiClient (single-flight refresh), FixtureApi (synthetic source)
│   └── filters/     FilterContext (query mapping) + FilterScope (single source of truth)
├── features/        auth (sign-in, password blocked, access explanation),
│                    home, dashboard (models, presenter, screen, filter sheet),
│                    wells (list, detail)
└── shared/          layout, state (PilotLoader), charts, widgets (KPI card, surfaces)
```

`mobile/android/` is a hand-authored runner (203 lines of Java): manifest, network security
config, backup exclusion, launcher assets and the Keystore-backed secure-store channel.

Data flow, one direction only:

```text
screen → PilotLoader → WellSenseApi (FixtureApi | HttpApiClient)
       → ReadOnlyGuard → Transport (dart:io) → FastAPI
       ← DashboardModels (exact strings) ← presenter (formatting only) ← widgets
```

## 5. APIs used

Six calls, listed with their permissions and semantics in
[`pilot-api.md`](pilot-api.md): login, refresh, logout, `/auth/me`, `/dashboard/business`, and
`/dashboard/business/wells/{well_id}`. The parity rules (three decimals, KPI compaction threshold,
currency symbols, U+2212, `—` for absent values, draft basis, well/AFE vocabulary) are copied from
`frontend/src/lib/{precision,currency,businessDashboard,rigWell,afe}.ts`, not re-invented.

## 6. Security controls

| Control | Where | Effect | Residual risk |
|---|---|---|---|
| Server-side authorisation | FastAPI (`_dashboard_user`, `Current`) | the only real boundary | none added by this change |
| Read-only request allowlist | `core/http/read_only_guard.dart` | a write route cannot be reached even if a screen is wired wrong; unknown routes and non-GET methods are denied | second line only — a copied token still needs server enforcement (§7 of `pilot-api.md`) |
| Access token in memory only | `http_api_client.dart` | never persisted, never logged | process memory is readable on a rooted device |
| Refresh cookie encrypted at rest | `SecureStoreChannel.java` (AES-256-GCM, non-exportable Keystore key, `commit()`) + `CookieJar` scoping | a stolen file system copy is useless; a spent cookie is never replayed | a compromised OS can still call the Keystore |
| Path/host/secure scoping of the cookie | `cookie_jar.dart` | the refresh token is never sent to `/dashboard/**`, to http, or to another host | — |
| Single-flight refresh, no replay | `http_api_client.dart` | one renewal for parallel 401s; a timeout ends the session instead of replaying a rotated cookie | a killed process mid-refresh needs one re-login |
| Redirect refusal, JSON-only parsing | `transport.dart`, `http_api_client.dart` | a session cannot be bounced to another origin; an HTML error page is never parsed as data | — |
| Transport security | `network_security_config.xml`: https only, system CAs only; `usesCleartextTraffic="false"` | no cleartext, no user-installed CA interception | rooted device |
| Backup exclusion | `allowBackup="false"` + `data_extraction_rules.xml` | the encrypted credential never leaves the device by backup or transfer | — |
| No logging of payloads | no `print`, no logging dependency (`structure_check.py` enforces) | figures and tokens are not written to logcat | — |
| Permission-shaped rendering | `capabilities.*` from the server | an unauthorised section shows *why*, never `0`; the API also nulls it | the API remains the source of truth |

## 7. Verification — what was actually executed

| Check | Result |
|---|---|
| Fixture generation and reconciliation | **PASS** — `python3 tool/generate_fixtures.py`: 12 dashboard scopes (portfolio / 2 rigs / 3 wells × submitted / drafts), 6 well details, totals reconciled against per-AFE subtotals |
| Structural review of 69 Dart files | **PASS** — `python3 tool/structure_check.py` → `Checked 69 Dart files. No structural problems found.` (balanced braces/brackets/strings outside literals, every relative import resolves, no non-SDK package, no `print`, no trailing whitespace) |
| Symbol/import cross-check | **PASS** — the same script fails a file that uses a project symbol whose file it does not import (this caught two real defects during authoring) |
| Android XML well-formedness | **PASS** — 9 files parsed with `xml.dom.minidom` |
| Java brace/package/class consistency | **PASS** — both files balance and match their path |
| Launcher icon | **PASS** — PNGs rendered with `zlib`; the 192 px asset was visually inspected |
| `dart format` | **NOT EXECUTED** — no Dart SDK |
| `flutter pub get` | **NOT EXECUTED** — no SDK, `pub.dev` unreachable |
| `flutter analyze` | **NOT EXECUTED** |
| `flutter test` (87 unit + 29 widget cases written, 0 executed) | **NOT EXECUTED** |
| `flutter test integration_test` (2 journeys written) | **NOT EXECUTED** — no emulator |
| `flutter build apk` | **NOT EXECUTED** — no Flutter SDK, JDK or Android SDK |
| Screenshots | **NOT AVAILABLE** — nothing can render the app here |

Evidence for the toolchain verdict, and the exact commands for a machine that has it:
[`pilot-toolchain.md`](pilot-toolchain.md).

**No claim of a passing build or passing tests is made anywhere in this change.** Hand-authored
Dart without a compiler will need analyzer-driven corrections on the first real run; that is
expected and is cheaper than shipping an unverified claim.

## 8. Limitations and known risks

1. **Never compiled.** Expect `flutter analyze` to surface unused imports, a lint or two, and
   possibly a type mismatch around a Flutter version-specific API. None of that is a design
   problem, but none of it can be pre-empted here.
2. **`android/` is hand-authored.** Gradle/AGP versions must be reconciled with the installed
   Flutter SDK (`mobile/android/README.md` explains exactly which files to keep).
3. **Fixture mode only, for now.** There is no staging origin in this assignment, so the demo path
   is synthetic. The fixture ignores the date range by design (explained on screen) and covers
   only the portfolio, the two rigs and the three wells; any other combination fails loudly
   (`notFound` with the fixture explanation) rather than inventing a payload.
4. **Drafts default to excluded.** Deliberate, documented in §5 of `pilot-api.md`; a reviewer
   comparing against a web dashboard with drafts on will see different totals until they enable
   them.
5. **No offline cache.** Data lives in memory; a cold start needs the API. This is a read-only
   pilot, and caching financial figures on the device would need an explicit decision.
6. **No pagination.** The well list shows everything the dashboard returns (three wells in the
   fixture). The web's 20/50/100 convention belongs with stage D if the list grows.
7. **Package name provisional.** `com.wellsenseiq.pilot.wellsenseiq_mobile` needs the
   organisation's confirmation before a signed build.
8. **Screenshots cannot be produced here** (§10).
9. **Charts are drawn, not interactive beyond the trend toggle.** No tooltips; every chart has a
   data table, so no value is chart-only.
10. **CSRF posture is untested** because the pilot never posts business data; if a later stage
    writes, the API's origin expectations must be reviewed first.

## 9. Backend enhancements proposed (for your review, not implemented)

1. **A read-only pilot principal** (dedicated role or a `pilot:read` token scope) enforced
   server-side on every mutating route, so hiding buttons is not the only barrier.
2. **A deny-by-default method policy** for that principal: `GET /auth/me`,
   `GET /dashboard/business*`, and the three `/auth/*` session posts only.
3. **Split `export-audit` from the dashboard router** or mark it explicitly non-pilot: it is a
   `POST` that writes an audit row, which a read-only client must never call.
4. **A stable machine-readable error code** alongside `detail` (e.g. `{"code": "permission_denied",
   "detail": "…"}`) so the app can localise and route reliably instead of matching prose.
5. **`User-Agent`-based audit and a per-token rate limit** for the mobile client.
6. **A `/dashboard/business/meta`-style health route** (optional) that returns `API_VERSION` and the
   caller's capability set in one call, for a fast, honest "is this build compatible?" check.
7. **Cache-key review** for the mobile draft basis: confirm that a payload cached with
   `include_draft=false` can never be served to a request with `include_draft=true` (the existing
   key already includes the query string, which is why the pilot always sends the flag explicitly).

## 10. Screenshots

**Not available.** Screenshots require a running renderer (emulator, device or desktop build) and
this workspace has no Flutter SDK, no JDK and no Android SDK. Producing a mock-up and presenting it
as a screenshot would be a false verification claim, so none is included.

Capture these eight on the review machine once `flutter run -d <device>` works, at 412 × 915
(phone) and 1024 × 768 (tablet), light and dark:

1. Sign-in with the synthetic-account expander and build footer.
2. Home: scope bar, KPI grid, alerts, "where these numbers come from".
3. Business Dashboard: 12 KPIs, cost trend in *Per day* mode.
4. Same dashboard in *Running total* mode with the data table expanded.
5. Dashboard narrowed to `RIG-11` (100.6% utilisation, `OVER AFE` tag).
6. Filter sheet with Include Drafts enabled for the manager and disabled for `rigreader`.
7. Well list with a search term, then the same list after Back from a well.
8. Well detail: AFE positions, daily expenditure, sections table.

Command block for the whole set is in §4 of `pilot-toolchain.md`.

## 11. Recommended next stage

**Stage D — wells and cost register module**, once this review signs off:

1. Run the toolchain commands, fix what the analyzer says, and record the first real test run in
   this file.
2. Agree the read-only principal (§9.1–9.3) before any staging credential is placed on a device.
3. Capture the screenshots in §10 and walk the web/mobile parity ledger with the finance owner for
   one month of real data, drafts both on and off.
4. Then stage D can add the deeper well/cost register surfaces — still read-only, still
   server-calculated, with pagination at the web's 20/50/100 convention.

Do not proceed past stage C until you have reviewed this build: the assignment asks for a stop
here, and the honest verification gaps above are the reason to keep the next stage behind a review.
