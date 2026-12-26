# Toolchain availability and what was not executed

**Stage A deliverable, updated during stages B and C.** The cloud workspace for this assignment
has no Flutter, Dart, Android SDK or JDK, and no network route to the hosts that serve them. That
decision is documented here with evidence, so nobody has to guess which parts of the pilot are
verified and which are not.

## 1. Evidence (re-run in the workspace that produced this branch)

```text
--- binaries ---
flutter    not found
dart       not found
java       not found
javac      not found
gradle     not found
adb        not found
sdkmanager not found
ANDROID_HOME=''
JAVA_HOME=''
--- python ---
Python 3.11.2
zlib ok
ModuleNotFoundError: No module named 'PIL'
--- network ---
https://pub.dev                          000
https://storage.googleapis.com           000
https://dl.google.com                    000
https://api.adoptium.net                 000
https://github.com                       200
https://registry.npmjs.org               200
https://pypi.org                         200
```

Interpretation:

* `000` means the connection never completed (blocked at the egress proxy), not a slow host.
  `pub.dev` is the Dart package registry and `storage.googleapis.com` / `dl.google.com` serve the
  Flutter SDK and the Android SDK command-line tools; `api.adoptium.net` serves the Temurin JDK.
* GitHub, npm and PyPI are reachable, but the reachable GitHub mirrors were checked and none
  publishes a Flutter SDK archive (`flutter/flutter-sdk-mirror`, `nisanthch/flutter-sdk`,
  `flutter-mirror/flutter-sdk` all answer 404), and the Dart SDK alone would not be enough because
  the Flutter SDK ships `package:flutter`.
* There is therefore no way, inside this workspace, to run `flutter create`, `flutter pub get`,
  `flutter analyze`, `flutter test` or `flutter build apk`.

## 2. Design decisions taken because of it

| Decision | Reason |
|---|---|
| **Zero third-party dependencies.** `pubspec.yaml` depends only on the Flutter SDK (`flutter_test` and `integration_test` are SDK packages). | `pub.dev` is unreachable, so a dependency-based project could not resolve. Every capability a dependency would normally provide is written here: decimal arithmetic, money formatting, cookie jar, transport, charts, state loading. |
| HTTP on `dart:io HttpClient` | No `http`/`dio` package. Implemented in `lib/core/http/transport.dart` with an explicit redirect refusal, timeouts and cookie extraction. |
| Charts drawn with `CustomPainter` | No `fl_chart`. Also keeps every figure paired with a data table, so a chart is never the only way to read a value. |
| Credential storage through a platform channel | No `flutter_secure_storage`. `android/app/src/main/java/.../SecureStoreChannel.java` implements AES-256-GCM with an Android Keystore key, and the Dart side falls back to in-memory storage on a host without the channel (tests, desktop). |
| `android/` hand-authored | `flutter create --platforms=android` could not run. The runner, manifest, network security config, backup exclusion rules and launcher assets were written by hand and must be reconciled once, as described in `mobile/android/README.md`. |
| No `pubspec.lock`, no `.dart_tool/` | They are generated artifacts; fabricating them would be a false signal that `pub get` had run. |

## 3. What is executed versus not executed

| Check | Status | Evidence |
|---|---|---|
| Dart/Flutter source authored | **done** | 69 files under `mobile/` |
| Fixture generation and reconciliation | **executed** | `python3 tool/generate_fixtures.py`, 12 dashboard scopes + 6 well details, totals reconciled in the generator |
| Structural review of the Dart sources | **executed** | `python3 tool/structure_check.py` → "Checked 69 Dart files. No structural problems found." (balance, strings, imports resolve, no non-SDK packages, no `print`) |
| Manifest/resource XML well-formedness | **executed** | `python3 -c "import xml.dom.minidom, ..."` over `mobile/android/**/*.xml` |
| Launcher icon rendered | **executed** | PNGs generated with `zlib`; the 192 px asset was opened and inspected |
| `dart format` | **NOT EXECUTED** | no SDK |
| `flutter pub get` | **NOT EXECUTED** | no SDK, no `pub.dev` |
| `flutter analyze` | **NOT EXECUTED** | no SDK |
| `flutter test` (unit + widget) | **NOT EXECUTED** | no SDK |
| `flutter test integration_test` | **NOT EXECUTED** | no SDK, no emulator |
| `flutter build apk --debug` | **NOT EXECUTED** | no SDK, no JDK, no Android SDK |
| Screenshots of the running app | **NOT AVAILABLE** | no emulator and no renderer; see `pilot-report.md` §10 |

**The unit tests, widget tests and integration tests in `mobile/test` and
`mobile/integration_test` have never run.** They are written to be the first thing a reviewer runs,
and they are expected to need small corrections from the analyzer and the first test run — that is
normal for hand-authored Dart and is stated rather than hidden.

## 4. Exact commands for the reviewing machine

Prerequisites: Flutter 3.22 or newer (stable) with Dart 3.4+, the Android SDK with platform 34+ and
build-tools, and JDK 17. Then, from the repository root:

```sh
cd mobile

# 1. Resolve and reconcile the hand-authored runner.
flutter pub get
flutter create --platforms=android .     # keep the pilot's manifest/Java/resources; see android/README.md
git diff --stat android/                 # review before committing anything it adds

# 2. Formatting and static analysis.
dart format --output=none --set-exit-if-changed lib test integration_test tool
flutter analyze                          # expect zero issues; fix, do not suppress

# 3. Tests.
flutter test                             # unit + widget, fixture-backed, no network
flutter test integration_test/pilot_flow_test.dart \
  --dart-define=WELLSENSEIQ_DATA_SOURCE=fixture

# 4. Optional live contract check against an approved, non-production origin.
flutter test integration_test/api_contract_test.dart \
  --dart-define=WELLSENSEIQ_DATA_SOURCE=staging \
  --dart-define=WELLSENSEIQ_API_ORIGIN=https://staging.example.com \
  --dart-define=WELLSENSEIQ_ORG=pilot-demo \
  --dart-define=WELLSENSEIQ_EMAIL=reviewer@example.com \
  --dart-define=WELLSENSEIQ_PASSWORD='***'

# 5. Debug APK for the review device (never a release artefact).
flutter build apk --debug --dart-define=WELLSENSEIQ_DATA_SOURCE=fixture
# → build/app/outputs/flutter-apk/app-debug.apk (do not commit: mobile/.gitignore excludes build/)
```

For a tablet/desktop sanity pass of the same code: `flutter run -d chrome` is not supported (the
transport uses `dart:io`), so use `flutter run -d linux`/`macos` or an emulator.

## 5. Environment variables the build understands

| `--dart-define` | Effect |
|---|---|
| `WELLSENSEIQ_DATA_SOURCE=fixture` | synthetic fixtures only, no network, labelled on screen |
| `WELLSENSEIQ_DATA_SOURCE=staging` | real API; requires the next two |
| `WELLSENSEIQ_API_ORIGIN=https://…` | must be https, no path, no query, not a loopback/private address, not a bare IP; anything else yields a blocking configuration screen |
| `WELLSENSEIQ_BUILD_LABEL=…` | shown in the footer so a reviewer can name the exact build |
| `WELLSENSEIQ_FORCE_DARK` (optional) | not used; the theme is a user choice in the app |

A missing or unusable configuration never falls back to fixtures: the app shows what is wrong and
refuses to call anything (`BlockedApi`).

## 6. Continuous integration (proposal, not added)

`.github/workflows/security.yml` must not be modified in this change, so no mobile job was added.
When the pilot is accepted, a separate `mobile.yml` should run `dart format --set-exit-if-changed`,
`flutter analyze`, `flutter test` and `flutter build apk --debug`, upload the APK as an artifact
with a short retention, and fail on any analyzer warning.
