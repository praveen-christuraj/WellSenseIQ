/// One immutable filter context for the whole app.
///
/// Rules from docs/mobile/README.md §05:
/// * the context carries only stable identifiers, never a display name and never
///   an organisation identifier (the server derives the workspace from the token);
/// * changing a parent clears the descendants that no longer apply;
/// * knowledge of the two API spellings of the draft flag (`include_draft` on the
///   business dashboard) lives here, so a screen cannot get it wrong.
library;

import 'package:flutter/foundation.dart';

import '../time/iso_date.dart';

enum PeriodPreset {
  currentYear,
  last30Days,
  last90Days,
  allCostDates,
  custom;

  String get label {
    switch (this) {
      case PeriodPreset.currentYear:
        return 'This year';
      case PeriodPreset.last30Days:
        return 'Last 30 days';
      case PeriodPreset.last90Days:
        return 'Last 90 days';
      case PeriodPreset.allCostDates:
        return 'All cost dates';
      case PeriodPreset.custom:
        return 'Custom range';
    }
  }
}

@immutable
class FilterContext {
  const FilterContext({
    this.preset = PeriodPreset.currentYear,
    this.from,
    this.to,
    this.rigId = '',
    this.wellId = '',
    this.afeId = '',
    this.afeType = '',
    this.wellStatus = '',
    this.currency = '',
    this.includeDrafts = false,
    this.scope = '',
  });

  /// The web opens on the current year (`currentYearFilters()` in
  /// `frontend/src/lib/businessDashboard.ts`). The pilot keeps that period and
  /// deliberately differs on one point only: drafts start **excluded**
  /// (docs/mobile/README.md §05, "Default drafts explicitly off"), which is why
  /// [include_drafts] is always sent explicitly.
  factory FilterContext.initial(DateTime now) => FilterContext(
        preset: PeriodPreset.currentYear,
        from: IsoDate(now.year, 1, 1),
        to: IsoDate.fromDateTime(now),
      );

  final PeriodPreset preset;
  final IsoDate? from;
  final IsoDate? to;
  final String rigId;
  final String wellId;
  final String afeId;
  final String afeType;
  final String wellStatus;

  /// Empty means "the workspace default currency", resolved by the server.
  final String currency;

  final bool includeDrafts;

  /// `drilling` or `completion`; empty means the whole well.
  final String scope;

  FilterContext copyWith({
    PeriodPreset? preset,
    IsoDate? from,
    IsoDate? to,
    String? rigId,
    String? wellId,
    String? afeId,
    String? afeType,
    String? wellStatus,
    String? currency,
    bool? includeDrafts,
    String? scope,
  }) =>
      FilterContext(
        preset: preset ?? this.preset,
        from: from ?? this.from,
        to: to ?? this.to,
        rigId: rigId ?? this.rigId,
        wellId: wellId ?? this.wellId,
        afeId: afeId ?? this.afeId,
        afeType: afeType ?? this.afeType,
        wellStatus: wellStatus ?? this.wellStatus,
        currency: currency ?? this.currency,
        includeDrafts: includeDrafts ?? this.includeDrafts,
        scope: scope ?? this.scope,
      );

  /// Selecting a rig clears any well, AFE and scope chosen under another rig.
  FilterContext withRig(String value) {
    if (value == rigId) {
      return this;
    }
    return FilterContext(
      preset: preset,
      from: from,
      to: to,
      rigId: value,
      currency: currency,
      includeDrafts: includeDrafts,
      wellStatus: wellStatus,
      afeType: afeType,
    );
  }

  /// Selecting a well keeps the rig only when the well belongs to it.
  FilterContext withWell(String value, {String? wellRigId}) {
    final keepRig = value.isEmpty || wellRigId == null || wellRigId.isEmpty || wellRigId == rigId;
    return FilterContext(
      preset: preset,
      from: from,
      to: to,
      rigId: keepRig ? rigId : wellRigId!,
      wellId: value,
      currency: currency,
      includeDrafts: includeDrafts,
      wellStatus: wellStatus,
      afeType: afeType,
    );
  }

  /// Selecting an AFE narrows the well it belongs to.
  FilterContext withAfe(String afeIdValue, {String? wellIdValue}) => FilterContext(
        preset: preset,
        from: from,
        to: to,
        rigId: rigId,
        wellId: wellIdValue ?? wellId,
        afeId: afeIdValue,
        afeType: afeType,
        wellStatus: wellStatus,
        currency: currency,
        includeDrafts: includeDrafts,
      );

  FilterContext withAfeType(String value) => copyWith(afeType: value, afeId: '');

  FilterContext withWellStatus(String value) => copyWith(wellStatus: value);

  FilterContext withCurrency(String value) => copyWith(currency: value);

  FilterContext withDrafts(bool value) => copyWith(includeDrafts: value);

  FilterContext withScope(String value) => copyWith(scope: value);

  FilterContext withPeriod(
    PeriodPreset value, {
    IsoDate? fromValue,
    IsoDate? toValue,
    DateTime? now,
  }) {
    switch (value) {
      case PeriodPreset.allCostDates:
        return FilterContext(
          preset: value,
          rigId: rigId,
          wellId: wellId,
          afeId: afeId,
          afeType: afeType,
          wellStatus: wellStatus,
          currency: currency,
          includeDrafts: includeDrafts,
          scope: scope,
        );
      case PeriodPreset.custom:
        return copyWith(
          preset: value,
          from: fromValue ?? from,
          to: toValue ?? to,
        );
      case PeriodPreset.currentYear:
      case PeriodPreset.last30Days:
      case PeriodPreset.last90Days:
        final window = windowForPreset(value, now ?? DateTime.now());
        if (window == null) {
          return copyWith(preset: value, from: fromValue, to: toValue);
        }
        return copyWith(preset: value, from: window.$1, to: window.$2);
    }
  }

  /// The date window a preset stands for. [PeriodPreset.allCostDates] has none.
  static (IsoDate?, IsoDate?)? windowForPreset(PeriodPreset preset, DateTime now) {
    final today = IsoDate.fromDateTime(now);
    switch (preset) {
      case PeriodPreset.currentYear:
        return (IsoDate(now.year, 1, 1), today);
      case PeriodPreset.last30Days:
        return (today.addDays(-29), today);
      case PeriodPreset.last90Days:
        return (today.addDays(-89), today);
      case PeriodPreset.allCostDates:
      case PeriodPreset.custom:
        return null;
    }
  }

  /// Everything except the reporting period and currency that narrows the rows.
  FilterContext withoutScopeSelection() => FilterContext(
        preset: preset,
        from: from,
        to: to,
        currency: currency,
        includeDrafts: includeDrafts,
      );

  bool get hasNarrowingFilters =>
      rigId.isNotEmpty ||
      wellId.isNotEmpty ||
      afeId.isNotEmpty ||
      afeType.isNotEmpty ||
      wellStatus.isNotEmpty ||
      scope.isNotEmpty;

  /// Query parameters for `GET /api/v1/dashboard/business`.
  ///
  /// `include_draft` is always present: the API defaults it to `true`, so
  /// "submitted only" must be stated explicitly or the app would quietly show
  /// drafts the web shows only when asked.
  Map<String, String> toDashboardQuery() => <String, String>{
        if (from != null) 'from': from!.iso,
        if (to != null) 'to': to!.iso,
        if (rigId.isNotEmpty) 'rig_id': rigId,
        if (wellId.isNotEmpty) 'well_id': wellId,
        if (afeId.isNotEmpty) 'afe_id': afeId,
        if (afeType.isNotEmpty) 'afe_type': afeType,
        if (wellStatus.isNotEmpty) 'well_status': wellStatus,
        if (currency.isNotEmpty) 'currency': currency,
        'include_draft': includeDrafts ? 'true' : 'false',
      };

  /// Query parameters for `GET /api/v1/dashboard/business/wells/{well_id}`.
  /// The well route does not accept portfolio filters such as `rig_id`.
  Map<String, String> toWellDetailQuery() => <String, String>{
        if (from != null) 'from': from!.iso,
        if (to != null) 'to': to!.iso,
        if (currency.isNotEmpty) 'currency': currency,
        if (scope.isNotEmpty) 'scope': scope,
        'include_draft': includeDrafts ? 'true' : 'false',
      };

  String get periodLabel {
    if (preset == PeriodPreset.allCostDates) {
      return 'All cost dates';
    }
    if (from == null && to == null) {
      return 'All cost dates';
    }
    final start = from?.display ?? 'Start';
    final end = to?.display ?? 'Today';
    return '$start \u2192 $end';
  }

  String get draftLabel => includeDrafts ? 'Draft sheets included' : 'Submitted sheets only';

  int get activeFilterCount {
    var count = 0;
    if (preset != PeriodPreset.currentYear) {
      count += 1;
    }
    if (rigId.isNotEmpty) {
      count += 1;
    }
    if (wellId.isNotEmpty) {
      count += 1;
    }
    if (afeId.isNotEmpty) {
      count += 1;
    }
    if (afeType.isNotEmpty) {
      count += 1;
    }
    if (wellStatus.isNotEmpty) {
      count += 1;
    }
    if (currency.isNotEmpty) {
      count += 1;
    }
    if (includeDrafts) {
      count += 1;
    }
    if (scope.isNotEmpty) {
      count += 1;
    }
    return count;
  }

  @override
  bool operator ==(Object other) =>
      other is FilterContext &&
      other.preset == preset &&
      other.from == from &&
      other.to == to &&
      other.rigId == rigId &&
      other.wellId == wellId &&
      other.afeId == afeId &&
      other.afeType == afeType &&
      other.wellStatus == wellStatus &&
      other.currency == currency &&
      other.includeDrafts == includeDrafts &&
      other.scope == scope;

  @override
  int get hashCode => Object.hash(
        preset,
        from,
        to,
        rigId,
        wellId,
        afeId,
        afeType,
        wellStatus,
        currency,
        includeDrafts,
        scope,
      );
}
