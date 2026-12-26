/// A labelled bar list for a categorical cut of the ledger (cost groups, cost
/// classification, well status). Built from widgets rather than a canvas so the
/// text reflows with the system font and TalkBack reads it as a list.
library;

import 'dart:ui' show FontFeature;

import 'package:flutter/material.dart';

import '../../app/theme/app_theme.dart';
import '../../app/theme/design_tokens.dart';
import 'chart_models.dart';

@immutable
class SliceBarItem {
  const SliceBarItem({
    required this.label,
    required this.valueFormatted,
    required this.fraction,
    this.secondary = '',
  });

  final String label;
  final String valueFormatted;

  /// 0..1 share of the largest value; drives the bar width only.
  final double fraction;
  final String secondary;
}

class SliceBarList extends StatelessWidget {
  const SliceBarList({super.key, required this.items, this.emptyMessage = 'No data for this cut.'});

  final List<SliceBarItem> items;
  final String emptyMessage;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    if (items.isEmpty) {
      return Text(emptyMessage, style: TextStyle(fontSize: PilotType.body, color: palette.muted));
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        for (var index = 0; index < items.length; index += 1) ...<Widget>[
          if (index > 0) const SizedBox(height: PilotSpace.md),
          _SliceRow(item: items[index], color: palette.chartSeries[index % palette.chartSeries.length]),
        ],
      ],
    );
  }
}

class _SliceRow extends StatelessWidget {
  const _SliceRow({required this.item, required this.color});

  final SliceBarItem item;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final fraction = item.fraction.isNaN ? 0.0 : item.fraction.clamp(0.0, 1.0);
    return Semantics(
      label: '${item.label}: ${item.valueFormatted}',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              Expanded(
                child: Text(
                  item.label,
                  style: TextStyle(fontSize: PilotType.label, color: palette.text),
                ),
              ),
              Text(
                item.valueFormatted,
                style: TextStyle(
                  fontSize: PilotType.label,
                  fontWeight: FontWeight.w700,
                  color: palette.text,
                  fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
                ),
              ),
            ],
          ),
          if (item.secondary.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: PilotSpace.xxs),
              child: Text(
                item.secondary,
                style: TextStyle(fontSize: PilotType.meta, color: palette.meta),
              ),
            ),
          const SizedBox(height: PilotSpace.xs),
          ClipRRect(
            borderRadius: BorderRadius.circular(PilotRadius.xs),
            child: Container(
              height: 8,
              color: palette.sunken,
              child: FractionallySizedBox(
                alignment: Alignment.centerLeft,
                widthFactor: fraction == 0 ? 0.002 : fraction,
                child: ColoredBox(color: color),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Builds bar items from points that already carry the API's formatted text.
List<SliceBarItem> sliceItemsFromPoints(
  List<ChartPoint> points, {
  String Function(ChartPoint point)? secondaryBuilder,
}) {
  if (points.isEmpty) {
    return const <SliceBarItem>[];
  }
  var maxValue = 0.0;
  for (final point in points) {
    maxValue = maxValue > point.value ? maxValue : point.value;
  }
  return points
      .map(
        (ChartPoint point) => SliceBarItem(
          label: point.axisLabel,
          valueFormatted: point.formatted,
          fraction: maxValue <= 0 ? 0 : (point.value / maxValue),
          secondary: secondaryBuilder == null ? point.detail : secondaryBuilder(point),
        ),
      )
      .toList(growable: false);
}
