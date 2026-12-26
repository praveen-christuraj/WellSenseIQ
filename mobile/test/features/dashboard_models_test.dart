import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:wellsenseiq_mobile/features/dashboard/data/dashboard_models.dart';

Map<String, dynamic> loadFixture(String path) =>
    jsonDecode(File(path).readAsStringSync()) as Map<String, dynamic>;

Map<String, dynamic> scopePayload({bool includeDrafts = false, String rig = ''}) {
  final Map<String, dynamic> file = loadFixture('assets/fixtures/dashboard_scopes.json');
  for (final Object? entry in file['scopes'] as List<Object?>) {
    final Map<String, dynamic> map = entry! as Map<String, dynamic>;
    final Map<String, dynamic> match = map['match'] as Map<String, dynamic>;
    if (match['include_draft'] == includeDrafts && match['rig_id'] == rig && match['well_id'] == '') {
      return Map<String, dynamic>.from(map['payload'] as Map<String, dynamic>);
    }
  }
  throw StateError('fixture scope not found');
}

void main() {
  group('the dashboard payload parses without recomputing anything', () {
    late BusinessDashboard dashboard;
    setUpAll(() {
      dashboard = BusinessDashboard.fromJson(scopePayload());
    });

    test('money stays exactly as the API serialised it', () {
      // The server owns every figure. A parse that reformatted 10632915.000 into
      // "10.63M" or a double would break parity with the web dashboard.
      expect(dashboard.kpis.actualAmount, '10632915.000');
      expect(dashboard.kpis.effectiveAfeAmount, '12970000.000');
      expect(dashboard.kpis.afeBalance, '2337085.000');
      expect(dashboard.kpis.utilisationPercent, '82.0');
    });

    test('capabilities, counts and basis strings survive the parse', () {
      expect(dashboard.capabilities.actuals, isTrue);
      expect(dashboard.capabilities.budget, isTrue);
      expect(dashboard.capabilities.plan, isTrue);
      expect(dashboard.kpis.wells, 3);
      expect(dashboard.kpis.overBudgetAfes, 1);
      expect(dashboard.synthetic, isFalse);
      expect(dashboard.includeDraft, isFalse);
      expect(dashboard.effectiveCurrency, 'USD');
    });

    test('every list a screen renders is present and typed', () {
      expect(dashboard.wells, hasLength(3));
      expect(dashboard.afes.map((DashboardAfeRow row) => row.afeCode),
          containsAll(<String>['AFE-A1-DRL', 'AFE-A1-CMP', 'AFE-B2-DRL', 'AFE-B2-EXT', 'AFE-C3-DRL']));
      expect(dashboard.daily, isNotEmpty);
      expect(dashboard.alerts, isNotEmpty);
      expect(dashboard.filters.currencies, contains('USD'));
      expect(dashboard.filters.rigs.map((RigOption rig) => rig.id), contains('rig-11'));
    });

    test('the daily trend keeps the running total the server computed', () {
      final DashboardDailyPoint first = dashboard.daily.first;
      final DashboardDailyPoint last = dashboard.daily.last;
      expect(first.cumulative, first.actual);
      expect(last.cumulative, dashboard.kpis.actualAmount);
      // Points are ordered: a chart must not need to sort.
      for (int index = 1; index < dashboard.daily.length; index += 1) {
        expect(
          dashboard.daily[index].costDate.compareTo(dashboard.daily[index - 1].costDate) > 0,
          isTrue,
        );
      }
    });

    test('the draft scope differs from the submitted scope', () {
      final BusinessDashboard withDrafts =
          BusinessDashboard.fromJson(scopePayload(includeDrafts: true));
      expect(withDrafts.includeDraft, isTrue);
      expect(withDrafts.kpis.actualAmount, isNot(dashboard.kpis.actualAmount));
    });

    test('a rig scope is narrower than the portfolio', () {
      final BusinessDashboard rig = BusinessDashboard.fromJson(scopePayload(rig: 'rig-07'));
      expect(rig.kpis.wells, 1);
      expect(rig.wells.single.rigId, 'rig-07');
    });
  });

  test('the well detail payload parses with its AFE positions and daily trend', () {
    final Map<String, dynamic> file = loadFixture('assets/fixtures/well_details.json');
    final List<Object?> wells = file['wells'] as List<Object?>;
    final Map<String, dynamic> entry = wells.first! as Map<String, dynamic>;
    final DashboardWellDetail detail =
        DashboardWellDetail.fromJson(entry['payload'] as Map<String, dynamic>);

    expect(detail.well.wellId, 'well-alpha-1');
    expect(detail.well.status, 'active');
    expect(detail.afes, hasLength(2));
    expect(detail.afes.first.afeCode, 'AFE-A1-DRL');
    expect(detail.afes.first.overBudget, isTrue);
    expect(detail.afes.first.utilisationPercent, isNotNull);
    expect(detail.daily, isNotEmpty);
    expect(detail.sections, isNotEmpty);
    expect(detail.activities, isNotEmpty);
    expect(detail.sheets, isNotEmpty);
    expect(detail.notes, isNotEmpty);
    expect(detail.synthetic, isTrue);
  });

  test('a well with no cost yet reads as absent data, not as zero', () {
    final Map<String, dynamic> file = loadFixture('assets/fixtures/well_details.json');
    Map<String, dynamic>? charlie;
    for (final Object? entry in file['wells'] as List<Object?>) {
      final Map<String, dynamic> map = entry! as Map<String, dynamic>;
      final Map<String, dynamic> match = map['match'] as Map<String, dynamic>;
      if (match['well_id'] == 'well-charlie-3' && match['include_draft'] == false) {
        charlie = map['payload'] as Map<String, dynamic>;
      }
    }
    final DashboardWellDetail detail = DashboardWellDetail.fromJson(charlie!);
    expect(detail.well.status, 'upcoming');
    expect(detail.well.actualAmount, isNull);
    expect(detail.well.utilisationPercent, isNull);
    expect(detail.daily, isEmpty);
    expect(detail.afes.single.actualAmount, isNull);
  });
}
