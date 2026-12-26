/// End-to-end journey for the read-only pilot, run on a device or emulator:
///
/// ```sh
/// flutter test integration_test/pilot_flow_test.dart \
///   --dart-define=WELLSENSEIQ_DATA_SOURCE=fixture
/// ```
///
/// It exercises the same widgets a reviewer will use: sign-in, the permission
/// gate, Home, the Business Dashboard with a rig filter, the well list, a well's
/// AFE positions and Back preserving the list.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:wellsenseiq_mobile/app/app_scope.dart';
import 'package:wellsenseiq_mobile/app/bootstrap.dart';
import 'package:wellsenseiq_mobile/app/wellsense_app.dart';
import 'package:wellsenseiq_mobile/core/config/app_config.dart';
import 'package:wellsenseiq_mobile/features/wells/presentation/well_detail_screen.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('sign in, read the dashboard, open a well and sign out', (WidgetTester tester) async {
    final AppConfig config = AppConfig.fromEnvironment();
    expect(config.isFixture, isTrue,
        reason: 'Run with --dart-define=WELLSENSEIQ_DATA_SOURCE=fixture');

    final AppDependencies dependencies = await PilotBootstrap.boot(config: config);
    await tester.pumpWidget(WellSenseIQApp(dependencies: dependencies));
    await tester.pumpAndSettle();

    expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
    await tester.enterText(find.byType(TextFormField).at(0), 'pilot-demo');
    await tester.enterText(find.byType(TextFormField).at(1), 'manager@wellsenseiq.example');
    await tester.enterText(find.byType(TextFormField).at(2), 'Pilot-readonly-2026');
    await tester.tap(find.widgetWithText(FilledButton, 'Sign in'));
    await tester.pumpAndSettle();

    // Home
    expect(find.text('Recorded cost'), findsOneWidget);
    expect(find.textContaining('Synthetic pilot fixture'), findsWidgets);

    // Dashboard, then narrow to one rig.
    await tester.tap(find.descendant(
      of: find.byType(NavigationBar),
      matching: find.text('Dashboard'),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Cost classification'), findsOneWidget);
    await tester.tap(find.text('RIG-11 \u00b7 Rig 11 Land'));
    await tester.pumpAndSettle();
    expect(dependencies.filters.value.rigId, 'rig-11');

    // Wells, a well detail, then Back.
    await tester.tap(find.descendant(
      of: find.byType(NavigationBar),
      matching: find.text('Wells'),
    ));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, 'alpha');
    await tester.pumpAndSettle();
    await tester.tap(find.textContaining('ALPHA-1').first);
    await tester.pumpAndSettle();
    expect(find.byType(WellDetailScreen), findsOneWidget);
    expect(find.text('AFE positions'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.text('alpha'), findsOneWidget);
    expect(dependencies.filters.value.rigId, 'rig-11');

    // Sign out from the account sheet.
    await tester.tap(find.byTooltip('Account and sign out'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sign out'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Sign out'));
    await tester.pumpAndSettle();
    expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
  });
}
