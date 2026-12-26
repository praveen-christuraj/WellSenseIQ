/// Phone and tablet layout rules, and the KPI grid that both use.
library;

import 'package:flutter/material.dart';

import '../../app/theme/app_theme.dart';
import '../../app/theme/design_tokens.dart';

class Responsive {
  const Responsive._();

  static bool isTablet(BuildContext context) =>
      MediaQuery.sizeOf(context).width >= PilotBreakpoints.tablet;

  static bool isWide(BuildContext context) =>
      MediaQuery.sizeOf(context).width >= PilotBreakpoints.wide;

  /// Two KPI columns on a phone (docs/mobile/README.md §03), collapsing to one on
  /// a very narrow screen or when the user has enlarged the system font.
  static int kpiColumns(BuildContext context, {required int maximum}) {
    final width = MediaQuery.sizeOf(context).width;
    final textScale = MediaQuery.textScalerOf(context).scale(PilotType.label) / PilotType.label;
    if (textScale >= 1.3 || width < PilotBreakpoints.narrow) {
      return 1;
    }
    if (width < PilotBreakpoints.tablet) {
      return 2;
    }
    if (width < 1080) {
      return maximum < 3 ? maximum : 3;
    }
    return maximum;
  }

  /// Horizontal padding that keeps dense tables readable on a phone.
  static double pagePadding(BuildContext context) => isTablet(context) ? PilotSpace.xxl : PilotSpace.md;
}

/// A wrapping grid of equal-width cards.
///
/// A `Wrap` rather than a `GridView` on purpose: cards size to their content, so
/// a large system font grows the card instead of clipping it or throwing a
/// layout overflow on a small phone.
class AdaptiveGrid extends StatelessWidget {
  const AdaptiveGrid({
    super.key,
    required this.children,
    required this.columns,
    this.spacing = PilotSpace.md,
    this.minItemWidth = 150,
  });

  final List<Widget> children;
  final int columns;
  final double spacing;
  final double minItemWidth;

  @override
  Widget build(BuildContext context) {
    if (children.isEmpty) {
      return const SizedBox.shrink();
    }
    return LayoutBuilder(
      builder: (BuildContext context, BoxConstraints constraints) {
        final available = constraints.maxWidth;
        final count = available < minItemWidth * 2 ? 1 : columns;
        final width = (available - (spacing * (count - 1))) / count;
        return Wrap(
          spacing: spacing,
          runSpacing: spacing,
          children: children
              .map((Widget child) => SizedBox(width: width, child: child))
              .toList(growable: false),
        );
      },
    );
  }
}

/// Standard page frame: scrollable, padded, max-width on a wide tablet.
class PilotPage extends StatelessWidget {
  const PilotPage({
    super.key,
    required this.children,
    this.controller,
    this.padding,
    this.maxWidth = 1240,
    this.refreshIndicator = false,
    this.onRefresh,
  });

  final List<Widget> children;
  final ScrollController? controller;
  final EdgeInsets? padding;
  final double maxWidth;
  final bool refreshIndicator;
  final Future<void> Function()? onRefresh;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final effectivePadding = padding ??
        EdgeInsets.symmetric(
          horizontal: Responsive.pagePadding(context),
          vertical: PilotSpace.lg,
        );
    Widget content = ListView(
      controller: controller,
      padding: effectivePadding,
      physics: const AlwaysScrollableScrollPhysics(),
      children: <Widget>[
        Center(
          child: ConstrainedBox(
            constraints: BoxConstraints(maxWidth: maxWidth),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: children,
            ),
          ),
        ),
      ],
    );
    if (refreshIndicator && onRefresh != null) {
      content = RefreshIndicator(
        onRefresh: onRefresh!,
        color: palette.accent,
        child: content,
      );
    }
    return ColoredBox(color: palette.canvas, child: content);
  }
}
