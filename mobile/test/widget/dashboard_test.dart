import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:wellsenseiq_mobile/shared/widgets/kpi_card.dart';

import '../support/harness.dart';

Future<void> openDashboard(WidgetTester tester) async {
  await tester.tap(find.descendant(
    of: find.byType(NavigationBar),
    matching: find.text('Dashboard'),
  ));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('the dashboard shows the server figures for the portfolio',
      (WidgetTester tester) async {
    await pumpSignedIn(tester, size: const Size(412, 915));
    await openDashboard(tester);

    expect(find.text('Cost classification'), findsOneWidget);
    expect(find.text('Cost groups'), findsOneWidget);
    expect(find.text('AFE positions'), findsWidgets);
    // 10,632,915.000 compacts to $10.63M at KPI size, as the web does.
    expect(find.text(r'$10.63M'), findsWidgets);
    expect(find.text('82.0%'), findsWidgets);
    expect(find.textContaining('SUBMITTED'), findsWidgets);
  });

  testWidgets('choosing a rig reloads the dashboard for that rig', (WidgetTester tester) async {
    final Harness harness = await pumpSignedIn(tester, size: const Size(412, 915));
    await openDashboard(tester);
    expect(find.text('82.0%'), findsWidgets);
    final int before = harness.dependencies.filters.revision;

    await tester.tap(find.text('RIG-11 \u00b7 Rig 11 Land'));
    await tester.pumpAndSettle();

    expect(harness.dependencies.filters.revision, greaterThan(before));
    expect(harness.dependencies.filters.value.rigId, 'rig-11');
    // RIG-11 is over its effective AFE: 100.6% against 82.0% for the portfolio.
    expect(find.text('100.6%'), findsWidgets);
    expect(find.text('82.0%'), findsNothing);
  });

  testWidgets('the trend can switch between per day and running total',
      (WidgetTester tester) async {
    await pumpSignedIn(tester, size: const Size(412, 915));
    await openDashboard(tester);

    expect(find.text('Per day'), findsOneWidget);
    await tester.tap(find.text('Running total'));
    await tester.pumpAndSettle();
    expect(find.text('Running total'), findsOneWidget);
  });

  testWidgets('a plan-only account sees restricted money, never a zero',
      (WidgetTester tester) async {
    await pumpSignedIn(tester, email: rigReaderEmail, size: const Size(412, 915));
    await openDashboard(tester);

    expect(find.textContaining('Needs afe:read'), findsWidgets);
    expect(find.textContaining('Needs daily-cost:read'), findsWidgets);
    // Plan figures remain readable, money does not become zero.
    expect(find.text('Rigs / wells'), findsOneWidget);
    expect(find.text(r'$10.63M'), findsNothing);
    expect(find.text(r'$0.000'), findsNothing);
  });

  testWidgets('Include Drafts is offered only to an account that may read actuals',
      (WidgetTester tester) async {
    final Harness harness = await pumpSignedIn(tester, size: const Size(412, 915));
    expect(harness.dependencies.session.user!.canReadActuals, isTrue);
    await openDashboard(tester);

    await tester.tap(find.byType(ScopeSummaryBar).first);
    await tester.pumpAndSettle();

    expect(find.text('Draft sheets'), findsOneWidget);
    final Finder draftsSwitch = find.byType(SwitchListTile);
    expect(draftsSwitch, findsOneWidget);
    expect(tester.widget<SwitchListTile>(draftsSwitch).value, isFalse);
    expect(tester.widget<SwitchListTile>(draftsSwitch).onChanged, isNotNull);
    expect(find.text('Submitted sheets only'), findsOneWidget);

    // Turning it on changes the figures for this scope only.
    await tester.tap(draftsSwitch);
    await tester.pumpAndSettle();
    expect(harness.dependencies.filters.value.includeDrafts, isTrue);
  });

  testWidgets('the AFE rows carry the web status vocabulary', (WidgetTester tester) async {
    await pumpSignedIn(tester, size: const Size(412, 915));
    await openDashboard(tester);

    expect(find.text('AFE-A1-DRL'), findsWidgets);
    // An AFE over its effective estimate is tagged in the same words as the web.
    expect(find.text('OVER AFE'), findsWidgets);
  });
}
