# Android runner (hand-authored)

This folder is the Android host for the Flutter pilot. It was **written by hand** in the
Arena cloud workspace, because that workspace had no Flutter or Android SDK and no network
route to the Google SDK hosts (`docs/mobile/pilot-toolchain.md` records the evidence). It has
therefore **not** been through Gradle yet.

## What to do before the first build

```sh
cd mobile
flutter create --platforms=android .   # regenerates only files the Flutter tool owns
flutter pub get
flutter build apk --debug --dart-define=WELLSENSEIQ_DATA_SOURCE=fixture
```

`flutter create` writes `local.properties`, the Gradle wrapper scripts and the wrapper JAR
(the Flutter tool injects `gradle/wrapper/gradle-wrapper.jar` from its own cache when it is
missing). **Review the diff**: keep this folder's manifest, `network_security_config.xml`,
`data_extraction_rules.xml`, `MainActivity.java` and `SecureStoreChannel.java`, which carry
pilot-specific decisions the template does not produce. Discard any template file that would
replace them.

If the wrapper JAR is still missing, run once:

```sh
gradle wrapper --gradle-version 8.9
```

## Deliberate choices in this runner

| Choice | Reason |
| --- | --- |
| `applicationId = com.wellsenseiq.pilot.wellsenseiq_mobile` | Matches `flutter create --org com.wellsenseiq.pilot --project-name wellsenseiq_mobile`. The permanent package name is still pending organisation confirmation. |
| `minSdk = 24` | Android 7.0: the floor for reliable Keystore AES-GCM on a managed enterprise fleet. `compileSdk`/`targetSdk` follow the installed Flutter SDK. |
| `INTERNET` + `ACCESS_NETWORK_STATE` only | The pilot needs no storage, camera, location or notification permission, and it declares no content provider. |
| `allowBackup="false"` and `data_extraction_rules.xml` | The encrypted refresh cookie must never leave the device through cloud backup or device transfer. |
| `usesCleartextTraffic="false"` and a network security config that trusts only system CAs | A session token can never travel over http, and a user-installed CA cannot silently read it. |
| Java, not Kotlin | One less Gradle plugin and version to guess in a hand-authored runner. |
| `SecureStoreChannel.java` | The only native code: AES-256-GCM encryption of the refresh cookie with a non-exportable Android Keystore key, written with `commit()` so the Dart write really reached disk. |
| No `<queries>` block, no WebView, no file picker | The pilot opens no other application, has no write-enabled WebView and downloads nothing in stages A–C. |

## Signing

No keystore, `key.properties`, `.jks` or `.p12` file is committed, and none should be. The
release build type intentionally falls back to the debug signing config so an **internal test
APK** can be produced. A signed internal release needs a handover from IT:

```properties
# android/key.properties — never committed, excluded by .gitignore
storePassword=…
keyPassword=…
keyAlias=…
storeFile=/absolute/path/to/upload-keystore.jks
```

Then wire `signingConfigs.release` in `app/build.gradle`. `docs/mobile/README.md` section 08
requires IT to confirm the signing owner and the install/update behaviour on the chosen
distribution channel before a pilot build is handed out.

## What is still unverified

* `flutter build apk --debug` has not run (no SDK in the workspace).
* Gradle version alignment (`AGP 8.7.0`, `Gradle 8.9`) has not been resolved against a real
  Flutter SDK; take the versions the installed Flutter tool expects.
* The manifest has not been through `aapt2` linking, so a typo would surface only at build
  time.
