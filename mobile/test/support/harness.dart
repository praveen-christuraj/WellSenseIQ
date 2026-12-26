/// Shared test harness: a real dependency graph, a synthetic data source and a
/// fixed clock, so every test runs against the same payloads.
library;

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:wellsenseiq_mobile/app/app_scope.dart';
import 'package:wellsenseiq_mobile/app/bootstrap.dart';
import 'package:wellsenseiq_mobile/app/pilot_settings.dart';
import 'package:wellsenseiq_mobile/app/wellsense_app.dart';
import 'package:wellsenseiq_mobile/core/config/app_config.dart';
import 'package:wellsenseiq_mobile/core/http/api_client.dart';
import 'package:wellsenseiq_mobile/core/http/credential_store.dart';
import 'package:wellsenseiq_mobile/core/http/fixture_api.dart';

/// The fixture period is fixed, so every expectation in the suite is stable.
final DateTime fixedNow = DateTime.utc(2026, 3, 31, 12);

const String fixturePassword = 'Pilot-readonly-2026';
const String managerEmail = 'manager@wellsenseiq.example';
const String rigReaderEmail = 'rigreader@wellsenseiq.example';
const String expiredEmail = 'expired@wellsenseiq.example';

/// Reads a fixture from the repository instead of the asset bundle, so the test
/// does not depend on how `flutter test` resolves assets.
Future<String> readFixtureFile(String path) async => File(path).readAsStringSync();

FixtureApi fixtureApi({Duration latency = Duration.zero}) => FixtureApi(
      assetReader: readFixtureFile,
      latency: latency,
      clock: () => fixedNow,
    );

class Harness {
  Harness(this.dependencies);

  final AppDependencies dependencies;

  Future<void> signIn({String email = managerEmail, String organization = 'pilot-demo'}) =>
      dependencies.session.signIn(
        organization: organization,
        email: email,
        password: fixturePassword,
      );
}

Future<Harness> buildHarness({
  WellSenseApi? api,
  ThemeMode themeMode = ThemeMode.light,
}) async {
  final dependencies = await PilotBootstrap.boot(
    config: AppConfig.resolve(
      dataSourceValue: 'fixture',
      originValue: '',
      buildLabel: 'test-build',
    ),
    apiOverride: api ?? fixtureApi(),
    credentialStore: MemoryCredentialStore(),
    settings: PilotSettings(themeMode: themeMode),
    clock: () => fixedNow,
  );
  return Harness(dependencies);
}

/// Pumps the real application widget.
Future<void> pumpPilot(
  WidgetTester tester,
  Harness harness, {
  Size? size,
  double textScale = 1.0,
  bool settle = true,
}) async {
  if (size != null) {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
  }
  if (textScale != 1.0) {
    tester.platformDispatcher.textScaleFactorTestValue = textScale;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
  }
  await tester.pumpWidget(WellSenseIQApp(dependencies: harness.dependencies));
  if (settle) {
    await tester.pumpAndSettle();
  } else {
    await tester.pump();
  }
}

/// The signed-in shell, which is where most screen tests start.
Future<Harness> pumpSignedIn(
  WidgetTester tester, {
  String email = managerEmail,
  Size? size,
  double textScale = 1.0,
  ThemeMode themeMode = ThemeMode.light,
  WellSenseApi? api,
}) async {
  final harness = await buildHarness(api: api, themeMode: themeMode);
  await harness.signIn(email: email);
  await pumpPilot(tester, harness, size: size, textScale: textScale);
  return harness;
}
