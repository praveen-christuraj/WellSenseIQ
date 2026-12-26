import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/harness.dart';

void main() {
  testWidgets('a phone gets the bottom navigation bar', (WidgetTester tester) async {
    await pumpSignedIn(tester, size: const Size(360, 740));
    expect(find.byType(NavigationBar), findsOneWidget);
    expect(find.byType(NavigationRail), findsNothing);
  });

  testWidgets('a tablet gets the navigation rail', (WidgetTester tester) async {
    await pumpSignedIn(tester, size: const Size(1024, 768));
    expect(find.byType(NavigationRail), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
  });

  testWidgets('the dashboard survives a phone, a tablet and a wide tablet',
      (WidgetTester tester) async {
    for (final Size size in <Size>[
      const Size(360, 740),
      const Size(412, 915),
      const Size(1024, 768),
      const Size(1440, 900),
    ]) {
      final Harness harness = await buildHarness();
      await harness.signIn();
      await pumpPilot(tester, harness, size: size);
      final Finder dashboardDestination = size.width >= 900
          ? find.descendant(of: find.byType(NavigationRail), matching: find.text('Dashboard'))
          : find.descendant(of: find.byType(NavigationBar), matching: find.text('Dashboard'));
      await tester.tap(dashboardDestination);
      await tester.pumpAndSettle();
      expect(find.text('Cost classification'), findsOneWidget, reason: size.toString());
      expect(tester.takeException(), isNull, reason: size.toString());
      await tester.pumpWidget(const SizedBox.shrink());
    }
  });

  testWidgets('an enlarged system font collapses the KPI grid instead of clipping',
      (WidgetTester tester) async {
    await pumpSignedIn(tester, size: const Size(412, 915), textScale: 1.3);
    expect(find.text('Recorded cost'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('dark mode keeps every figure readable', (WidgetTester tester) async {
    await pumpSignedIn(
      tester,
      size: const Size(412, 915),
      themeMode: ThemeMode.dark,
    );
    expect(Theme.of(tester.element(find.text('Recorded cost'))).brightness,
        Brightness.dark);
    expect(find.text('Recorded cost'), findsOneWidget);
  });

  testWidgets('the theme button cycles light, dark and system', (WidgetTester tester) async {
    final Harness harness = await pumpSignedIn(tester, size: const Size(412, 915));
    expect(harness.dependencies.settings.themeMode, ThemeMode.light);

    await tester.tap(find.byTooltip('Light theme'));
    await tester.pumpAndSettle();
    expect(harness.dependencies.settings.themeMode, ThemeMode.dark);

    await tester.tap(find.byTooltip('Dark theme'));
    await tester.pumpAndSettle();
    expect(harness.dependencies.settings.themeMode, ThemeMode.system);
  });
}
