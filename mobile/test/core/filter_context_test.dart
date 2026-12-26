import 'package:flutter_test/flutter_test.dart';
import 'package:wellsenseiq_mobile/core/filters/filter_context.dart';
import 'package:wellsenseiq_mobile/core/time/iso_date.dart';

void main() {
  final DateTime now = DateTime.utc(2026, 3, 31);

  group('opening state', () {
    test('is the current year and submitted figures only', () {
      final FilterContext filters = FilterContext.initial(now);
      expect(filters.preset, PeriodPreset.currentYear);
      expect(filters.from, const IsoDate(2026, 1, 1));
      expect(filters.to, const IsoDate(2026, 3, 31));
      expect(filters.includeDrafts, isFalse);
      expect(filters.currency, isEmpty);
    });

    test('states the draft basis explicitly in the query', () {
      // The API defaults include_draft to true, so the pilot must always send it.
      expect(FilterContext.initial(now).toDashboardQuery()['include_draft'], 'false');
      expect(
        FilterContext.initial(now).withDrafts(true).toDashboardQuery()['include_draft'],
        'true',
      );
    });
  });

  group('dashboard query mapping', () {
    test('sends only the filters that are set, plus the draft flag', () {
      final FilterContext filters = FilterContext.initial(now)
          .withRig('rig-11')
          .withCurrency('USD');
      expect(filters.toDashboardQuery(), <String, String>{
        'from': '2026-01-01',
        'to': '2026-03-31',
        'rig_id': 'rig-11',
        'currency': 'USD',
        'include_draft': 'false',
      });
    });

    test('the well route never receives a portfolio rig filter', () {
      final FilterContext filters = FilterContext.initial(now).withWell('well-alpha-1');
      expect(filters.toWellDetailQuery().containsKey('rig_id'), isFalse);
      expect(filters.toWellDetailQuery()['include_draft'], 'false');
    });

    test('all cost dates drops the from/to pair', () {
      final FilterContext filters =
          FilterContext.initial(now).withPeriod(PeriodPreset.allCostDates, now: now);
      expect(filters.toDashboardQuery().containsKey('from'), isFalse);
      expect(filters.toDashboardQuery().containsKey('to'), isFalse);
      expect(filters.periodLabel, 'All cost dates');
    });

    test('the rolling presets resolve against the given clock', () {
      final FilterContext last30 =
          FilterContext.initial(now).withPeriod(PeriodPreset.last30Days, now: now);
      expect(last30.from, const IsoDate(2026, 3, 2));
      expect(last30.to, const IsoDate(2026, 3, 31));
      final FilterContext last90 =
          FilterContext.initial(now).withPeriod(PeriodPreset.last90Days, now: now);
      expect(last90.from, const IsoDate(2026, 1, 1));
    });
  });

  group('parent changes clear their descendants', () {
    test('choosing another rig clears the well, AFE and scope', () {
      final FilterContext filters = FilterContext.initial(now)
          .withWell('well-alpha-1', wellRigId: 'rig-11')
          .withScope('drilling')
          .withRig('rig-07');
      expect(filters.rigId, 'rig-07');
      expect(filters.wellId, isEmpty);
      expect(filters.afeId, isEmpty);
      expect(filters.scope, isEmpty);
    });

    test('a well from another rig replaces the rig instead of contradicting it', () {
      final FilterContext filters =
          FilterContext.initial(now).withRig('rig-11').withWell('well-charlie-3', wellRigId: 'rig-07');
      expect(filters.rigId, 'rig-07');
      expect(filters.wellId, 'well-charlie-3');
    });

    test('an AFE selection narrows the well it belongs to', () {
      final FilterContext filters =
          FilterContext.initial(now).withAfe('afe-alpha-drl', wellIdValue: 'well-alpha-1');
      expect(filters.afeId, 'afe-alpha-drl');
      expect(filters.wellId, 'well-alpha-1');
    });

    test('clearNarrowing keeps the period, currency and draft basis', () {
      final FilterContext filters = FilterContext.initial(now)
          .withRig('rig-11')
          .withCurrency('EUR')
          .withDrafts(true)
          .withoutScopeSelection();
      expect(filters.rigId, isEmpty);
      expect(filters.currency, 'EUR');
      expect(filters.includeDrafts, isTrue);
      expect(filters.from, const IsoDate(2026, 1, 1));
    });
  });

  test('equality drives the reload guard', () {
    expect(FilterContext.initial(now), FilterContext.initial(now));
    expect(FilterContext.initial(now) == FilterContext.initial(now).withRig('rig-11'), isFalse);
  });
}
