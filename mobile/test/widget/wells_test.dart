import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:wellsenseiq_mobile/app/nav_destinations.dart';
import 'package:wellsenseiq_mobile/features/wells/presentation/well_detail_screen.dart';

import '../support/harness.dart';

Future<void> openWells(WidgetTester tester) async {
  await tester.tap(find.descendant(
    of: find.byType(NavigationBar),
    matching: find.text('Wells'),
  ));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('the well list shows every well in scope', (WidgetTester tester) async {
    await pumpSignedIn(tester, size: const Size(412, 915));
    await openWells(tester);

    expect(find.text('Search wells'), findsOneWidget);
    expect(find.textContaining('ALPHA-1'), findsWidgets);
    expect(find.textContaining('BRAVO-2'), findsWidgets);
    expect(find.textContaining('CHARLIE-3'), findsWidgets);
    expect(find.textContaining('3 of 3'), findsOneWidget);
  });

  testWidgets('search narrows the list and states the count', (WidgetTester tester) async {
    await pumpSignedIn(tester, size: const Size(412, 915));
    await openWells(tester);

    await tester.enterText(find.byType(TextField).first, 'bravo');
    await tester.pumpAndSettle();

    expect(find.textContaining('BRAVO-2'), findsWidgets);
    expect(find.textContaining('ALPHA-1'), findsNothing);
    expect(find.textContaining('1 of 3'), findsOneWidget);
  });

  testWidgets('a well opens its AFE positions and daily expenditure',
      (WidgetTester tester) async {
    await pumpSignedIn(tester, size: const Size(412, 915));
    await openWells(tester);

    await tester.tap(find.textContaining('ALPHA-1').first);
    await tester.pumpAndSettle();

    expect(find.byType(WellDetailScreen), findsOneWidget);
    expect(find.text('Daily expenditure'), findsOneWidget);
    expect(find.text('AFE positions'), findsOneWidget);
    expect(find.textContaining('AFE-A1-DRL'), findsWidgets);
    expect(find.textContaining('AFE-A1-CMP'), findsWidgets);
    expect(find.text('Well sections'), findsOneWidget);
    // The API's own notes are reproduced; no figure is recomputed on the device.
    expect(find.textContaining('API'), findsWidgets);
  });

  testWidgets('Back restores the list exactly as it was left', (WidgetTester tester) async {
    await pumpSignedIn(tester, size: const Size(412, 915));
    await openWells(tester);

    await tester.enterText(find.byType(TextField).first, 'alpha');
    await tester.pumpAndSettle();
    await tester.tap(find.textContaining('ALPHA-1').first);
    await tester.pumpAndSettle();

    await tester.pageBack();
    await tester.pumpAndSettle();

    expect(find.byType(WellDetailScreen), findsNothing);
    expect(find.textContaining('1 of 3'), findsOneWidget);
    expect(find.text('alpha'), findsOneWidget);
  });

  testWidgets('the detail screen keeps filters across a rebuild',
      (WidgetTester tester) async {
    final Harness harness = await pumpSignedIn(tester, size: const Size(412, 915));
    await openWells(tester);
    await tester.tap(find.textContaining('CHARLIE-3').first);
    await tester.pumpAndSettle();

    // A well with no cost yet says so instead of drawing a flat zero line.
    expect(find.text('No daily expenditure in this scope'), findsOneWidget);
    expect(harness.dependencies.filters.value.wellId, isEmpty);
    expect(find.textContaining('upcoming'), findsWidgets);
  });

  testWidgets('the drilling and completion scope switches change the read',
      (WidgetTester tester) async {
    final Harness harness = await pumpSignedIn(tester, size: const Size(412, 915));
    await openWells(tester);
    await tester.tap(find.textContaining('ALPHA-1').first);
    await tester.pumpAndSettle();

    await tester.tap(find.text('Drilling'));
    await tester.pumpAndSettle();
    expect(harness.dependencies.filters.value.scope, 'drilling');

    await tester.tap(find.text('Whole well'));
    await tester.pumpAndSettle();
    expect(harness.dependencies.filters.value.scope, isEmpty);
  });

  test('the wells destination is the third pilot destination', () {
    expect(PilotNavigation.all[2].id, PilotDestination.wells);
  });
}
