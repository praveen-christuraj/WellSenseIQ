/// A single-series trend chart drawn with [CustomPainter].
///
/// Deliberate choices:
/// * no animation — the product forbids decorative motion;
/// * no hover-only interaction: tapping selects the nearest point and the exact
///   figures appear in the panel below and in the accessible data table;
/// * the axis is drawn from API decimals converted once for geometry only.
library;

import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../app/theme/app_theme.dart';
import '../../app/theme/design_tokens.dart';
import 'chart_models.dart';

class TrendChart extends StatelessWidget {
  const TrendChart({
    super.key,
    required this.series,
    required this.valueAxisLabel,
    this.height = 220,
    this.selectedIndex,
    this.onPointSelected,
  });

  final ChartSeries series;
  final String valueAxisLabel;
  final double height;
  final int? selectedIndex;
  final ValueChanged<int>? onPointSelected;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    if (series.isEmpty) {
      return SizedBox(height: height);
    }
    return LayoutBuilder(
      builder: (BuildContext context, BoxConstraints constraints) {
        final width = constraints.maxWidth;
        const labelStyle = TextStyle(fontSize: PilotType.micro);
        return SizedBox(
          height: height,
          width: width,
          child: GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTapUp: (TapUpDetails details) => _handleTap(details.localPosition, width),
            child: CustomPaint(
              painter: _TrendPainter(
                series: series,
                selectedIndex: selectedIndex,
                lineColor: palette.chartSeries.first,
                gridColor: palette.rule,
                axisColor: palette.meta,
                labelColor: palette.muted,
                baselineColor: palette.controlBorder,
                labelStyle: labelStyle,
                valueAxisLabel: valueAxisLabel,
              ),
            ),
          ),
        );
      },
    );
  }

  void _handleTap(Offset position, double width) {
    final callback = onPointSelected;
    if (callback == null || series.points.isEmpty) {
      return;
    }
    final plotWidth = width - _TrendPainter.leftPadding - _TrendPainter.rightPadding;
    if (plotWidth <= 0) {
      return;
    }
    final ratio = ((position.dx - _TrendPainter.leftPadding) / plotWidth).clamp(0.0, 1.0);
    final index = (ratio * (series.points.length - 1)).round().clamp(0, series.points.length - 1);
    callback(index);
  }
}

class _TrendPainter extends CustomPainter {
  _TrendPainter({
    required this.series,
    required this.selectedIndex,
    required this.lineColor,
    required this.gridColor,
    required this.axisColor,
    required this.labelColor,
    required this.baselineColor,
    required this.labelStyle,
    required this.valueAxisLabel,
  });

  static const double leftPadding = 54;
  static const double rightPadding = 10;
  static const double topPadding = 10;
  static const double bottomPadding = 26;

  final ChartSeries series;
  final int? selectedIndex;
  final Color lineColor;
  final Color gridColor;
  final Color axisColor;
  final Color labelColor;
  final Color baselineColor;
  final TextStyle labelStyle;
  final String valueAxisLabel;

  @override
  void paint(Canvas canvas, Size size) {
    final points = series.points;
    if (points.isEmpty) {
      return;
    }
    final plot = Rect.fromLTRB(
      leftPadding,
      topPadding,
      math.max(leftPadding + 1, size.width - rightPadding),
      math.max(topPadding + 1, size.height - bottomPadding),
    );
    var maxValue = 0.0;
    var minValue = 0.0;
    for (final point in points) {
      maxValue = math.max(maxValue, point.value);
      minValue = math.min(minValue, point.value);
    }
    if (maxValue == minValue) {
      maxValue = maxValue + (maxValue.abs() * 0.1) + 1;
    }
    final span = maxValue - minValue;

    double yFor(double value) => plot.bottom - ((value - minValue) / span) * plot.height;
    double xFor(int index) =>
        points.length == 1 ? plot.center.dx : plot.left + (index / (points.length - 1)) * plot.width;

    // Gridlines and value labels.
    final gridPaint = Paint()
      ..color = gridColor
      ..strokeWidth = 1;
    const divisions = 4;
    for (var step = 0; step <= divisions; step += 1) {
      final value = minValue + (span * step / divisions);
      final y = yFor(value);
      canvas.drawLine(Offset(plot.left, y), Offset(plot.right, y), gridPaint);
      _drawText(
        canvas,
        _compact(value),
        Offset(plot.left - 6, y),
        align: _TextAlign.rightMiddle,
      );
    }

    // Baseline.
    if (minValue < 0 && maxValue > 0) {
      canvas.drawLine(
        Offset(plot.left, yFor(0)),
        Offset(plot.right, yFor(0)),
        Paint()
          ..color = baselineColor
          ..strokeWidth = 1.2,
      );
    }

    // Area fill then the line.
    final linePath = Path();
    for (var index = 0; index < points.length; index += 1) {
      final offset = Offset(xFor(index), yFor(points[index].value));
      if (index == 0) {
        linePath.moveTo(offset.dx, offset.dy);
      } else {
        linePath.lineTo(offset.dx, offset.dy);
      }
    }
    final areaPath = Path.from(linePath)
      ..lineTo(xFor(points.length - 1), plot.bottom)
      ..lineTo(xFor(0), plot.bottom)
      ..close();
    canvas.drawPath(
      areaPath,
      Paint()..color = _withAlpha(lineColor, 28),
    );
    canvas.drawPath(
      linePath,
      Paint()
        ..color = lineColor
        ..strokeWidth = 2
        ..style = PaintingStyle.stroke
        ..strokeJoin = StrokeJoin.round
        ..strokeCap = StrokeCap.round,
    );

    // x labels: first, middle and last so they never collide.
    final labelIndexes = <int>{0, points.length ~/ 2, points.length - 1}.toList()..sort();
    for (final index in labelIndexes) {
      final label = points[index].axisLabel;
      final x = xFor(index).clamp(plot.left, plot.right);
      _drawText(
        canvas,
        label,
        Offset(x, plot.bottom + 6),
        align: index == 0
            ? _TextAlign.leftTop
            : index == points.length - 1
                ? _TextAlign.rightTop
                : _TextAlign.centerTop,
      );
    }

    // Selected point.
    final selected = selectedIndex;
    if (selected != null && selected >= 0 && selected < points.length) {
      final x = xFor(selected);
      final y = yFor(points[selected].value);
      canvas.drawLine(
        Offset(x, plot.top),
        Offset(x, plot.bottom),
        Paint()
          ..color = axisColor
          ..strokeWidth = 1,
      );
      canvas.drawCircle(Offset(x, y), 5, Paint()..color = lineColor);
      canvas.drawCircle(
        Offset(x, y),
        5,
        Paint()
          ..color = Colors.white
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2,
      );
    }

    // Unit caption.
    if (valueAxisLabel.isNotEmpty) {
      _drawText(canvas, valueAxisLabel, const Offset(0, 0), align: _TextAlign.leftTop);
    }
  }

  void _drawText(Canvas canvas, String text, Offset anchor, {required _TextAlign align}) {
    final painter = TextPainter(
      text: TextSpan(text: text, style: labelStyle.copyWith(color: labelColor)),
      textDirection: TextDirection.ltr,
      maxLines: 1,
    )..layout();
    final offset = switch (align) {
      _TextAlign.leftTop => Offset(anchor.dx, anchor.dy),
      _TextAlign.rightTop => Offset(anchor.dx - painter.width, anchor.dy),
      _TextAlign.centerTop => Offset(anchor.dx - painter.width / 2, anchor.dy),
      _TextAlign.rightMiddle => Offset(anchor.dx - painter.width, anchor.dy - painter.height / 2),
    };
    painter.paint(canvas, offset);
  }

  static String _compact(double value) {
    final magnitude = value.abs();
    final sign = value < 0 ? '\u2212' : '';
    if (magnitude >= 1000000000) {
      return '$sign${(magnitude / 1000000000).toStringAsFixed(1)}B';
    }
    if (magnitude >= 1000000) {
      return '$sign${(magnitude / 1000000).toStringAsFixed(1)}M';
    }
    if (magnitude >= 1000) {
      return '$sign${(magnitude / 1000).toStringAsFixed(0)}k';
    }
    if (magnitude == 0) {
      return '0';
    }
    return '$sign${magnitude.toStringAsFixed(magnitude < 10 ? 1 : 0)}';
  }

  static Color _withAlpha(Color color, int alpha) => color.withAlpha(alpha);

  @override
  bool shouldRepaint(covariant _TrendPainter oldDelegate) =>
      oldDelegate.selectedIndex != selectedIndex ||
      oldDelegate.series != series ||
      oldDelegate.lineColor != lineColor ||
      oldDelegate.gridColor != gridColor;
}

enum _TextAlign { leftTop, rightTop, centerTop, rightMiddle }
