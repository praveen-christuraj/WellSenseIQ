/// Chart inputs. Every point keeps the API's own formatted text, so the
/// accessible table and the tooltip show exactly the number the server sent.
library;

import 'package:flutter/foundation.dart';

@immutable
class ChartPoint {
  const ChartPoint({
    required this.axisLabel,
    required this.value,
    required this.formatted,
    this.detail = '',
    this.secondaryFormatted = '',
  });

  /// Short label for the x axis (`05 Jan`).
  final String axisLabel;

  /// The plotted magnitude. Only ever derived from an API decimal, and only used
  /// for geometry — never displayed.
  final double value;

  /// The exact figure the API supplied, already formatted.
  final String formatted;

  /// Optional second line for the selected-point panel.
  final String detail;

  /// Optional secondary figure shown in the accessible table.
  final String secondaryFormatted;
}

@immutable
class ChartSeries {
  const ChartSeries({
    required this.name,
    required this.points,
    this.unitLabel = '',
  });

  final String name;
  final List<ChartPoint> points;
  final String unitLabel;

  bool get isEmpty => points.isEmpty;
}
