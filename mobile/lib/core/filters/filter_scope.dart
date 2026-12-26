/// Holds the one filter context, above the navigation stack.
library;

import 'package:flutter/foundation.dart';

import '../time/iso_date.dart';
import 'filter_context.dart';

/// Because this lives above the tabs and the pushed well detail route, Back
/// returns to exactly the filters, scroll position and selected chart point the
/// user left (docs/mobile/README.md §03, NAV-01).
class FilterScope extends ChangeNotifier {
  FilterScope({FilterContext? initial, DateTime Function()? clock})
      : _clock = clock ?? DateTime.now,
        _value = initial ?? FilterContext.initial((clock ?? DateTime.now)());

  final DateTime Function() _clock;
  FilterContext _value;

  /// Increments on every change; loaders use it to discard late responses.
  int _revision = 0;

  FilterContext get value => _value;
  int get revision => _revision;

  void apply(FilterContext next) {
    if (next == _value) {
      return;
    }
    _value = next;
    _revision += 1;
    notifyListeners();
  }

  void setRig(String rigId) => apply(_value.withRig(rigId));

  void setWell(String wellId, {String? wellRigId}) => apply(_value.withWell(wellId, wellRigId: wellRigId));

  void setAfe(String afeId, {String? wellId}) => apply(_value.withAfe(afeId, wellIdValue: wellId));

  void setAfeType(String afeType) => apply(_value.withAfeType(afeType));

  void setWellStatus(String status) => apply(_value.withWellStatus(status));

  void setCurrency(String currency) => apply(_value.withCurrency(currency));

  void setDrafts(bool include) => apply(_value.withDrafts(include));

  void setScope(String scope) => apply(_value.withScope(scope));

  void setPeriod(PeriodPreset preset, {DateTime? now, DateTime? customFrom, DateTime? customTo}) {
    apply(
      _value.withPeriod(
        preset,
        fromValue: customFrom == null ? null : IsoDate.fromDateTime(customFrom),
        toValue: customTo == null ? null : IsoDate.fromDateTime(customTo),
        now: now ?? _clock(),
      ),
    );
  }

  /// Returns to the pilot's opening state (current year, submitted only).
  void reset() => apply(FilterContext.initial(_clock()));

  void clearNarrowing() {
    apply(
      FilterContext(
        preset: _value.preset,
        from: _value.from,
        to: _value.to,
        currency: _value.currency,
        includeDrafts: _value.includeDrafts,
      ),
    );
  }
}
