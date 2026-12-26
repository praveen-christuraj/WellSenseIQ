/// Turns API payloads into chart and table inputs.
///
/// This is presentation wiring only. Nothing here adds, subtracts or re-prices a
/// business figure: each point's display text is the API's own decimal formatted
/// with the web's rules, and the numeric value exists solely to place a pixel.
library;

import '../../../core/decimal/decimal.dart';
import '../../../core/format/money_format.dart';
import '../../../shared/charts/chart_data_table.dart';
import '../../../shared/charts/chart_models.dart';
import '../../../shared/charts/slice_bars.dart';
import 'dashboard_models.dart';

double _plotValue(String? raw) => Decimal.tryParse(raw)?.toDouble() ?? 0;

/// Builds a trend series from a plain list of daily points, used by the well
/// detail route whose payload carries the same point shape.
abstract final class ChartSeriesFactory {
  static ChartSeries daily(List<DashboardDailyPoint> daily, String currency) => ChartSeries(
        name: 'Recorded cost by day',
        unitLabel: 'Cost per day',
        points: daily
            .map(
              (DashboardDailyPoint point) => ChartPoint(
                axisLabel: point.costDate.shortDisplay,
                value: _plotValue(point.actual),
                formatted: formatMoneyFull(point.actual, currency),
                detail: '${point.costDate.display} \u00b7 ${point.sheets} sheet(s) '
                    '\u00b7 running total ${formatMoneyFull(point.cumulative, currency)}',
              ),
            )
            .toList(growable: false),
      );
}

class DashboardPresentation {
  const DashboardPresentation._();

  static ChartSeries dailyActualSeries(BusinessDashboard dashboard) {
    final currency = dashboard.effectiveCurrency;
    return ChartSeries(
      name: 'Recorded cost by day',
      unitLabel: 'Cost per day',
      points: dashboard.daily
          .map(
            (DashboardDailyPoint point) => ChartPoint(
              axisLabel: point.costDate.shortDisplay,
              value: _plotValue(point.actual),
              formatted: formatMoneyFull(point.actual, currency),
              detail: '${point.costDate.display} \u00b7 ${point.sheets} sheet(s) '
                  '\u00b7 running total ${formatMoneyFull(point.cumulative, currency)}',
            ),
          )
          .toList(growable: false),
    );
  }

  static ChartSeries cumulativeSeries(BusinessDashboard dashboard) {
    final currency = dashboard.effectiveCurrency;
    return ChartSeries(
      name: 'Running total',
      unitLabel: 'Running total',
      points: dashboard.daily
          .map(
            (DashboardDailyPoint point) => ChartPoint(
              axisLabel: point.costDate.shortDisplay,
              value: _plotValue(point.cumulative),
              formatted: formatMoneyFull(point.cumulative, currency),
              detail: '${point.costDate.display} \u00b7 day ${formatMoneyFull(point.actual, currency)}',
            ),
          )
          .toList(growable: false),
    );
  }

  static List<SliceBarItem> classificationItems(BusinessDashboard dashboard) {
    final currency = dashboard.effectiveCurrency;
    return dashboard.classification
        .map(
          (DashboardSlice slice) => SliceBarItem(
            label: slice.label.isEmpty ? slice.key : slice.label,
            valueFormatted: slice.actual == null
                ? formatDays(slice.days)
                : formatMoneyFull(slice.actual, currency),
            fraction: _shareFraction(slice.share, slice.actual, dashboard.daily),
            secondary: <String>[
              if (slice.days != null) formatDays(slice.days),
              if (slice.count != null) '${formatCount(slice.count)} event(s)',
            ].join(' \u00b7 '),
          ),
        )
        .toList(growable: false);
  }

  static List<SliceBarItem> classificationItemsFor(
    List<DashboardSlice> slices,
    List<DashboardDailyPoint> daily,
  ) {
    return slices
        .map(
          (DashboardSlice slice) => SliceBarItem(
            label: slice.label.isEmpty ? slice.key : slice.label,
            valueFormatted: slice.actual == null ? formatDays(slice.days) : formatDecimal(slice.actual),
            fraction: _shareFraction(slice.share, slice.actual, daily),
            secondary: <String>[
              if (slice.days != null) formatDays(slice.days),
              if (slice.count != null) '${formatCount(slice.count)} event(s)',
            ].join(' \u00b7 '),
          ),
        )
        .toList(growable: false);
  }

  static List<SliceBarItem> costGroupItemsFor(List<DashboardSlice> slices) {
    double maxValue = 0;
    for (final slice in slices) {
      final value = _plotValue(slice.actual);
      if (value > maxValue) {
        maxValue = value;
      }
    }
    return slices
        .map(
          (DashboardSlice slice) => SliceBarItem(
            label: slice.label.isEmpty ? slice.key : slice.label,
            valueFormatted: formatDecimal(slice.actual),
            fraction: maxValue <= 0 ? 0 : _plotValue(slice.actual) / maxValue,
            secondary: slice.share == null ? '' : '${formatPercent(slice.share)} of recorded cost',
          ),
        )
        .toList(growable: false);
  }

  static List<SliceBarItem> costGroupItems(BusinessDashboard dashboard) {
    final currency = dashboard.effectiveCurrency;
    final groups = dashboard.costGroups;
    double maxValue = 0;
    for (final group in groups) {
      final value = _plotValue(group.actual);
      if (value > maxValue) {
        maxValue = value;
      }
    }
    return groups
        .map(
          (DashboardSlice slice) => SliceBarItem(
            label: slice.label.isEmpty ? slice.key : slice.label,
            valueFormatted: formatMoneyFull(slice.actual, currency),
            fraction: maxValue <= 0 ? 0 : _plotValue(slice.actual) / maxValue,
            secondary: slice.share == null ? '' : '${formatPercent(slice.share)} of recorded cost',
          ),
        )
        .toList(growable: false);
  }

  static List<SliceBarItem> wellStatusItems(BusinessDashboard dashboard) {
    final currency = dashboard.effectiveCurrency;
    return dashboard.wellStatuses
        .map(
          (DashboardSlice slice) => SliceBarItem(
            label: slice.label.isEmpty ? slice.key : slice.label,
            valueFormatted: slice.count == null ? unavailableFigure : '${formatCount(slice.count)} well(s)',
            fraction: _countShare(slice.count, dashboard.kpis.wells),
            secondary: slice.actual == null ? '' : formatMoneyFull(slice.actual, currency),
          ),
        )
        .toList(growable: false);
  }

  static double _countShare(int? count, int? total) {
    if (count == null || total == null || total <= 0) {
      return 0;
    }
    return count / total;
  }

  static double _shareFraction(String? share, String? actual, List<DashboardDailyPoint> daily) {
    final parsedShare = Decimal.tryParse(share);
    if (parsedShare != null) {
      return (parsedShare.toDouble() / 100).clamp(0.0, 1.0);
    }
    final value = _plotValue(actual);
    if (value <= 0 || daily.isEmpty) {
      return 0;
    }
    var maxValue = 0.0;
    for (final point in daily) {
      final pointValue = _plotValue(point.actual);
      if (pointValue > maxValue) {
        maxValue = pointValue;
      }
    }
    return maxValue <= 0 ? 0 : (value / maxValue).clamp(0.0, 1.0);
  }

  static List<TableRowSpec> dailyTableRows(List<DashboardDailyPoint> daily, String currency) => daily
      .map(
        (DashboardDailyPoint point) => TableRowSpec(<String>[
          point.costDate.display,
          formatMoneyFull(point.actual, currency),
          formatMoneyFull(point.cumulative, currency),
          formatDays(point.npt),
          formatDays(point.upa),
          formatCount(point.sheets),
        ]),
      )
      .toList(growable: false);

  static const List<TableColumnSpec> dailyTableColumns = <TableColumnSpec>[
    TableColumnSpec('Cost date'),
    TableColumnSpec('Recorded', numeric: true),
    TableColumnSpec('Running total', numeric: true),
    TableColumnSpec('NPT', numeric: true),
    TableColumnSpec('UPA', numeric: true),
    TableColumnSpec('Sheets', numeric: true),
  ];

  static List<TableRowSpec> sliceTableRows(List<DashboardSlice> slices, String currency) => slices
      .map(
        (DashboardSlice slice) => TableRowSpec(<String>[
          slice.label.isEmpty ? slice.key : slice.label,
          formatCount(slice.count),
          formatDays(slice.days),
          formatMoneyFull(slice.actual, currency),
          formatPercent(slice.share),
        ]),
      )
      .toList(growable: false);

  static const List<TableColumnSpec> sliceTableColumns = <TableColumnSpec>[
    TableColumnSpec('Cut'),
    TableColumnSpec('Count', numeric: true),
    TableColumnSpec('Days', numeric: true),
    TableColumnSpec('Actual', numeric: true),
    TableColumnSpec('Share', numeric: true),
  ];
}
