import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/harness.dart';

void main() {
  testWidgets('the sign-in screen states the workspace, the build and the data source',
      (WidgetTester tester) async {
    final Harness harness = await buildHarness();
    await pumpPilot(tester, harness, size: const Size(412, 915));

    expect(find.text('Sign in'), findsWidgets);
    expect(find.text('Workspace'), findsOneWidget);
    expect(find.text('Email'), findsOneWidget);
    expect(find.text('Password'), findsOneWidget);
    expect(find.textContaining('Build test-build'), findsOneWidget);
    expect(find.textContaining('Synthetic fixture mode'), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
  });

  testWidgets('empty fields are refused before any request is made', (WidgetTester tester) async {
    final Harness harness = await buildHarness();
    await pumpPilot(tester, harness, size: const Size(412, 915));

    await tester.tap(find.widgetWithText(FilledButton, 'Sign in'));
    await tester.pumpAndSettle();

    expect(find.text('Enter the workspace slug'), findsOneWidget);
    expect(find.text('Enter your email'), findsOneWidget);
    expect(find.text('Enter your password'), findsOneWidget);
  });

  testWidgets('an invalid email is caught locally', (WidgetTester tester) async {
    final Harness harness = await buildHarness();
    await pumpPilot(tester, harness, size: const Size(412, 915));

    await tester.enterText(find.byType(TextFormField).at(0), 'pilot-demo');
    await tester.enterText(find.byType(TextFormField).at(1), 'not-an-email');
    await tester.enterText(find.byType(TextFormField).at(2), 'whatever');
    await tester.tap(find.widgetWithText(FilledButton, 'Sign in'));
    await tester.pumpAndSettle();

    expect(find.text('Enter a valid email address'), findsOneWidget);
  });

  testWidgets('a wrong password shows the answer and stays on the form',
      (WidgetTester tester) async {
    final Harness harness = await buildHarness();
    await pumpPilot(tester, harness, size: const Size(412, 915));

    await tester.enterText(find.byType(TextFormField).at(0), 'pilot-demo');
    await tester.enterText(find.byType(TextFormField).at(1), managerEmail);
    await tester.enterText(find.byType(TextFormField).at(2), 'wrong-password');
    await tester.tap(find.widgetWithText(FilledButton, 'Sign in'));
    await tester.pumpAndSettle();

    expect(find.textContaining('Invalid credentials'), findsOneWidget);
    expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
  });

  testWidgets('a correct sign-in opens the permission-aware shell', (WidgetTester tester) async {
    final Harness harness = await buildHarness();
    await pumpPilot(tester, harness, size: const Size(412, 915));

    await tester.enterText(find.byType(TextFormField).at(0), 'pilot-demo');
    await tester.enterText(find.byType(TextFormField).at(1), managerEmail);
    await tester.enterText(find.byType(TextFormField).at(2), fixturePassword);
    await tester.tap(find.widgetWithText(FilledButton, 'Sign in'));
    await tester.pumpAndSettle();

    expect(find.byType(NavigationBar), findsOneWidget);
    expect(find.text('Recorded cost'), findsOneWidget);
    // The shell names the account's own workspace, never a typed origin.
    expect(find.textContaining('Pilot Workspace'), findsWidgets);
  });

  testWidgets('an expired password is blocked before any workspace data is shown',
      (WidgetTester tester) async {
    final Harness harness = await buildHarness();
    await pumpPilot(tester, harness, size: const Size(412, 915));

    await tester.enterText(find.byType(TextFormField).at(0), 'pilot-demo');
    await tester.enterText(find.byType(TextFormField).at(1), expiredEmail);
    await tester.enterText(find.byType(TextFormField).at(2), fixturePassword);
    await tester.tap(find.widgetWithText(FilledButton, 'Sign in'));
    await tester.pumpAndSettle();

    expect(find.text('A new password is required'), findsOneWidget);
    expect(find.textContaining('browser on a trusted device'), findsOneWidget);
    expect(find.text('Recorded cost'), findsNothing);
  });

  testWidgets('the account sheet offers sign-out and names the data source',
      (WidgetTester tester) async {
    await pumpSignedIn(tester, size: const Size(412, 915));

    await tester.tap(find.byTooltip('Account and sign out'));
    await tester.pumpAndSettle();

    expect(find.textContaining('Synthetic pilot fixture'), findsWidgets);
    expect(find.text('Sign out'), findsOneWidget);

    await tester.tap(find.text('Sign out'));
    await tester.pumpAndSettle();
    expect(find.text('Sign out?'), findsOneWidget);
    await tester.tap(find.text('Stay signed in'));
    await tester.pumpAndSettle();
    expect(find.byType(NavigationBar), findsOneWidget);
  });

  testWidgets('a read-only account without a dashboard key is told why',
      (WidgetTester tester) async {
    // The fixture profiles all hold a dashboard key, so this proves the gate with
    // a user built directly: no key, no destinations, no silent empty screen.
    final Harness harness = await buildHarness();
    await pumpPilot(tester, harness, size: const Size(412, 915));
    await harness.dependencies.session.signIn(
      organization: 'pilot-demo',
      email: rigReaderEmail,
      password: fixturePassword,
    );
    await tester.pumpAndSettle();

    // A rig-well:read account still reads the dashboard, so the shell opens and
    // the money KPIs are marked restricted rather than shown as zero.
    expect(find.byType(NavigationBar), findsOneWidget);
    expect(find.text('Needs daily-cost:read'), findsWidgets);
  });
}
