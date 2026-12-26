/// The KPI card used on Home and the Business Dashboard.
///
/// Contract (docs/mobile/README.md §03, §05):
/// * the figure is the API's own value, formatted with the web's rules;
/// * a restricted figure shows an em dash and the word "Restricted" — never `0`;
/// * the scope travels with the number, so a figure is never bare;
/// * the whole card is a 48dp-or-larger touch target when it drills down, and it
///   says where it goes.
library;

import 'dart:ui' show FontFeature;

import 'package:flutter/material.dart';

import '../../app/theme/app_theme.dart';
import '../../app/theme/design_tokens.dart';
import 'surface.dart';

class KpiCard extends StatelessWidget {
  const KpiCard({
    super.key,
    required this.label,
    required this.value,
    this.caption,
    this.scopeNote,
    this.tone = 'neutral',
    this.restricted = false,
    this.restrictedNote = 'Not permitted for this account',
    this.onTap,
    this.tapHint,
    this.valueSize = PilotType.figureXl,
    this.badge,
  });

  final String label;
  final String value;
  final String? caption;
  final String? scopeNote;
  final String tone;
  final bool restricted;
  final String restrictedNote;
  final VoidCallback? onTap;
  final String? tapHint;
  final double valueSize;
  final Widget? badge;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final toneColors = PilotTheme.tonesOf(context).byName(restricted ? 'warning' : tone);
    final content = Container(
      constraints: const BoxConstraints(minHeight: 96),
      padding: const EdgeInsets.all(PilotSpace.md),
      decoration: BoxDecoration(
        color: palette.paper,
        borderRadius: BorderRadius.circular(PilotRadius.md),
        border: Border.all(color: tone == 'neutral' && !restricted ? palette.rule : toneColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Expanded(
                child: Text(
                  label.toUpperCase(),
                  style: TextStyle(
                    fontSize: PilotType.micro,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 0.5,
                    color: palette.meta,
                  ),
                ),
              ),
              if (restricted)
                Icon(Icons.lock_outline, size: 14, color: toneColors.foreground)
              else if (badge != null)
                badge!,
            ],
          ),
          const SizedBox(height: PilotSpace.xs),
          Text(
            restricted ? '\u2014' : value,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              fontSize: valueSize,
              fontWeight: FontWeight.w700,
              color: restricted ? palette.meta : palette.text,
              fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
              height: 1.1,
            ),
          ),
          if (restricted)
            Padding(
              padding: const EdgeInsets.only(top: PilotSpace.xxs),
              child: Text(
                restrictedNote,
                style: TextStyle(fontSize: PilotType.micro, color: toneColors.foreground, height: 1.3),
              ),
            )
          else if (caption != null && caption!.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: PilotSpace.xxs),
              child: Text(
                caption!,
                style: TextStyle(fontSize: PilotType.meta, color: palette.muted, height: 1.3),
              ),
            ),
          if (scopeNote != null && scopeNote!.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: PilotSpace.xxs),
              child: Text(
                scopeNote!,
                style: TextStyle(fontSize: PilotType.micro, color: palette.meta, height: 1.3),
              ),
            ),
          if (onTap != null)
            Padding(
              padding: const EdgeInsets.only(top: PilotSpace.sm),
              child: Row(
                children: <Widget>[
                  Flexible(
                    child: Text(
                      tapHint ?? 'Open',
                      style: TextStyle(
                        fontSize: PilotType.micro,
                        fontWeight: FontWeight.w600,
                        color: palette.accent,
                      ),
                    ),
                  ),
                  Icon(Icons.chevron_right, size: 14, color: palette.accent),
                ],
              ),
            ),
        ],
      ),
    );

    if (onTap == null) {
      return content;
    }
    return Semantics(
      button: true,
      label: '$label: ${restricted ? 'restricted' : value}. ${tapHint ?? ''}',
      child: Material(
        color: Colors.transparent,
        borderRadius: BorderRadius.circular(PilotRadius.md),
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(PilotRadius.md),
          child: content,
        ),
      ),
    );
  }
}

/// A labelled figure inside a panel (no drill-down).
class MiniStat extends StatelessWidget {
  const MiniStat({super.key, required this.label, required this.value, this.tone = 'neutral', this.caption});

  final String label;
  final String value;
  final String tone;
  final String? caption;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final toneColors = PilotTheme.tonesOf(context).byName(tone);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          label.toUpperCase(),
          style: TextStyle(
            fontSize: PilotType.micro,
            fontWeight: FontWeight.w700,
            letterSpacing: 0.4,
            color: palette.meta,
          ),
        ),
        const SizedBox(height: PilotSpace.xxs),
        Text(
          value,
          style: TextStyle(
            fontSize: PilotType.figure,
            fontWeight: FontWeight.w700,
            color: tone == 'neutral' ? palette.text : toneColors.foreground,
            fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
          ),
        ),
        if (caption != null)
          Text(
            caption!,
            style: TextStyle(fontSize: PilotType.micro, color: palette.meta, height: 1.3),
          ),
      ],
    );
  }
}

/// The one-line scope summary that must sit above any figures.
class ScopeSummaryBar extends StatelessWidget {
  const ScopeSummaryBar({
    super.key,
    required this.periodLabel,
    required this.currencyLabel,
    required this.draftLabel,
    this.trailing,
    this.onTap,
    this.freshnessLabel = '',
  });

  final String periodLabel;
  final String currencyLabel;
  final String draftLabel;
  final Widget? trailing;
  final VoidCallback? onTap;
  final String freshnessLabel;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final content = Container(
      padding: const EdgeInsets.symmetric(horizontal: PilotSpace.md, vertical: PilotSpace.sm),
      decoration: BoxDecoration(
        color: palette.paper,
        borderRadius: BorderRadius.circular(PilotRadius.sm),
        border: Border.all(color: palette.rule),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Wrap(
            spacing: PilotSpace.md,
            runSpacing: PilotSpace.xs,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              _ScopeChip(icon: Icons.event_outlined, text: periodLabel),
              _ScopeChip(icon: Icons.payments_outlined, text: currencyLabel),
              _ScopeChip(
                icon: draftLabel.startsWith('Draft') ? Icons.edit_note : Icons.check_circle_outline,
                text: draftLabel,
              ),
              if (trailing != null) trailing!,
              if (onTap != null)
                Text(
                  'Adjust filters',
                  style: TextStyle(
                    fontSize: PilotType.meta,
                    fontWeight: FontWeight.w700,
                    color: palette.accent,
                  ),
                ),
            ],
          ),
          if (freshnessLabel.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: PilotSpace.xs),
              child: Text(
                freshnessLabel,
                style: TextStyle(fontSize: PilotType.micro, color: palette.meta),
              ),
            ),
        ],
      ),
    );
    if (onTap == null) {
      return content;
    }
    return Material(
      color: Colors.transparent,
      borderRadius: BorderRadius.circular(PilotRadius.sm),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(PilotRadius.sm),
        child: content,
      ),
    );
  }
}

class _ScopeChip extends StatelessWidget {
  const _ScopeChip({required this.icon, required this.text});

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Icon(icon, size: 14, color: palette.muted),
        const SizedBox(width: PilotSpace.xs),
        Text(text, style: TextStyle(fontSize: PilotType.meta, color: palette.text)),
      ],
    );
  }
}

/// Legend row for a chart, kept explicit so colour is never the only signal.
class ChartLegend extends StatelessWidget {
  const ChartLegend({super.key, required this.label, required this.color, this.detail = ''});

  final String label;
  final Color color;
  final String detail;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Container(
          width: 10,
          height: 10,
          decoration: BoxDecoration(
            color: color,
            borderRadius: BorderRadius.circular(PilotRadius.xs),
          ),
        ),
        const SizedBox(width: PilotSpace.xs),
        Text(
          detail.isEmpty ? label : '$label \u00b7 $detail',
          style: TextStyle(fontSize: PilotType.meta, color: palette.muted),
        ),
      ],
    );
  }
}
