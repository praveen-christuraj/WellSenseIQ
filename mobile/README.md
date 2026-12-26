# WellSenseIQ Mobile (Android pilot)

Read-only Flutter client for WellSenseIQ, stages **A–C** of
[`docs/mobile/README.md`](../docs/mobile/README.md). The execution instructions for this
assignment are in [`docs/mobile/ARENA-PILOT-PROMPT.md`](../docs/mobile/ARENA-PILOT-PROMPT.md).

**The app never calculates a business total.** Every figure on screen is a value the
FastAPI backend already authorised and calculated; the client parses it into an exact
decimal, formats it with the same rules as the web (`frontend/src/lib/currency.ts` and
`frontend/src/lib/precision.ts`) and displays it. There are no write paths, no approvals,
no configuration screens and no offline transaction queue.

## What is implemented

| Area | Status |
| --- | --- |
| Flutter project foundation, themes, routing, session gate | Implemented |
| Sign-in, rotating refresh-cookie session, expiry, secure logout | Implemented |
| Permission-aware navigation and capability-restricted panels | Implemented |
| Home screen (workspace, period, currency, draft state, KPIs, alerts) | Implemented |
| Business Dashboard with KPI cards, two charts and accessible data tables | Implemented |
| Rig, well, status, date-range, currency and Include Drafts filters | Implemented |
| Well list, well detail, AFE positions, daily expenditure trend | Implemented |
| Loading, empty, restricted, error, stale and offline states | Implemented |
| Light and dark themes, phone and tablet layouts, large text | Implemented |
| Operations, Reports, downloads, exports (stages E–F) | **Not in this build** |

## Requirements

* Flutter **3.22 or newer** (Dart 3.4 or newer). The project has **no pub.dev dependencies**,
  so `flutter pub get` resolves only the Flutter SDK.
* Android SDK with API 34 (compile) and a device or emulator with API 24 or newer.
* Nothing else. No backend, database or Docker change is part of this pilot.

> The Arena cloud workspace used for this assignment had **no Flutter, Dart, JDK or Android
> SDK** and no network route to `pub.dev` or the Google SDK hosts, so the code was authored
> by hand and the Flutter commands below could **not** be executed there. See
> [`docs/mobile/pilot-toolchain.md`](../docs/mobile/pilot-toolchain.md) for the exact
> evidence, and run the commands yourself before treating the build as verified.

## Run the synthetic pilot (default, no backend needed)

```sh
cd mobile
flutter pub get
flutter analyze
flutter test
flutter run --dart-define=WELLSENSEIQ_DATA_SOURCE=fixture
```

Synthetic sign-in profiles (fixture mode only, never valid against a real API):

| Organization | Email | Password | Profile |
| --- | --- | --- | --- |
| `pilot-demo` | `manager@wellsenseiq.example` | `Pilot-readonly-2026` | Finance manager: plan + budget + actuals |
| `pilot-demo` | `rigreader@wellsenseiq.example` | `Pilot-readonly-2026` | Rig-only reader: plan only, money restricted |
| `pilot-demo` | `expired@wellsenseiq.example` | `Pilot-readonly-2026` | Password must be changed: blocked screen |

Fixture payloads live in `assets/fixtures/` and every screen that renders them shows a
**SYNTHETIC PILOT DATA** banner. Fixture mode is selected only by the
`WELLSENSEIQ_DATA_SOURCE=fixture` define; the app never falls back to fixtures when a live
request fails.

## Point the app at an approved staging origin

```sh
flutter run \
  --dart-define=WELLSENSEIQ_DATA_SOURCE=staging \
  --dart-define=WELLSENSEIQ_API_ORIGIN=https://staging.example.com
```

Rules enforced in `lib/core/config/app_config.dart`:

* Only `https` origins are accepted; `http`, `localhost`, raw IP addresses and paths are refused.
* An invalid or missing staging origin produces a blocking configuration screen. The app never
  substitutes fixtures for a failed live configuration.
* No production origin is offered in this pilot build.

## Build an APK

```sh
flutter build apk --debug --dart-define=WELLSENSEIQ_DATA_SOURCE=fixture
```

`android/` is a hand-authored runner (see `android/README.md`): the Gradle wrapper JAR is not
committed, so the first build must let the Flutter tool inject it or run `gradle wrapper`
once. Release signing keys are never committed.

## Verification commands

```sh
cd mobile
dart format --output=none --set-exit-if-changed lib test integration_test
flutter analyze
flutter test
flutter build apk --debug
flutter test integration_test            # needs a device or emulator
python3 tool/structure_check.py          # offline sanity check, no Dart toolchain needed
```

## Test suite

| Suite | Files | What it proves |
| --- | --- | --- |
| `test/core` | `decimal_test`, `money_format_test` | exact decimal arithmetic and the web's formatting rules (`$10.63M`, `−$…`, `—` for an absent value) |
| `test/core` | `filter_context_test` | the query the app sends: `include_draft` always explicit, well route never carries a rig filter, parent changes clear descendants |
| `test/core` | `cookie_jar_test` | the refresh cookie is path- and host-scoped, never sent over http or to `/dashboard`, deleted by logout |
| `test/core` | `read_only_guard_test` | every business write is refused client-side before a socket opens |
| `test/core` | `http_api_client_test` | login, one refresh for parallel 401s, ambiguous refresh ends the session, 403/404/HTML/redirect mapping, offline logout wording |
| `test/features` | `dashboard_models_test` | the fixture payload renders unchanged figures; server-computed values are not recomputed |
| `test/features` | `fixture_api_test` | scope matching, restricted capabilities, expiry simulation, no invented data |
| `test/features` | `session_manager_test` | sign-in, password-blocked, expiry, resume revalidation, sign-out |
| `test/features` | `navigation_permissions_test` | destination gating by permission key |
| `test/widget` | `sign_in_test`, `dashboard_test`, `wells_test`, `responsive_test`, `session_expiry_test` | the real screens: validation, KPI figures, rig filter reload, Include Drafts gating, back preservation, phone/tablet/text-scale/dark-mode, expiry return to sign-in |
| `integration_test` | `pilot_flow_test` | the reviewer journey end to end on a device (fixture data source) |
| `integration_test` | `api_contract_test` | live contract check; skips itself unless staging credentials are supplied |

None of these has been executed in this workspace (no Dart toolchain); see
`docs/mobile/pilot-toolchain.md` §3.

## Layout

```text
mobile/lib/
├── app/          bootstrap, session gate, navigation, themes, design tokens
├── core/         config, exact decimals, formatting, errors, HTTP, cookies, auth, filters
├── features/     auth, home, dashboard, wells
└── shared/       responsive layout, async states, charts with data tables, common widgets
```

Full endpoint matrix, permission boundaries and contract notes:
[`docs/mobile/pilot-api.md`](../docs/mobile/pilot-api.md).
Implementation report and parity ledger: [`docs/mobile/pilot-report.md`](../docs/mobile/pilot-report.md).
