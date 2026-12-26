import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:wellsenseiq_mobile/core/http/fixture_api.dart';

import '../support/harness.dart';

void main() {
  testWidgets('an expiry mid-review returns to sign-in with an explanation',
      (WidgetTester tester) async {
    final FixtureApi api = fixtureApi();
    final Harness harness = await buildHarness(api: api);
    await harness.signIn();
    await pumpPilot(tester, harness, size: const Size(412, 915));
    expect(find.byType(NavigationBar), findsOneWidget);

    api.simulateSessionExpiry();
    await tester.pumpAndSettle();

    expect(find.byType(NavigationBar), findsNothing);
    expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
    expect(find.text('Session note'), findsOneWidget);
    expect(harness.dependencies.session.status.name, 'signedOut');
  });

  testWidgets('a signed-out start never shows a workspace figure', (WidgetTester tester) async {
    final Harness harness = await buildHarness();
    await pumpPilot(tester, harness, size: const Size(412, 915));

    expect(find.text('Recorded cost'), findsNothing);
    expect(find.textContaining(r'$'), findsNothing);
    expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
  });

  testWidgets('signing out returns to the form and clears the previous filters',
      (WidgetTester tester) async {
    final Harness harness = await pumpSignedIn(tester, size: const Size(412, 915));
    harness.dependencies.filters.setRig('rig-07');
    await tester.pumpAndSettle();
    expect(harness.dependencies.filters.value.rigId, 'rig-07');

    await harness.dependencies.session.signOut();
    await tester.pumpAndSettle();

    // A different account must never inherit the previous account's filters.
    expect(harness.dependencies.filters.value.rigId, isEmpty);
    expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
  });
}
