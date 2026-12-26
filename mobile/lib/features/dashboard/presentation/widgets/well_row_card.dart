/// One well row in the list, with a compact set of columns first and the rest
/// available on the detail screen. The identifier column (well code) is always
/// visible, which is the plan's rule for wide tables.
library;

import 'package:flutter/material.dart';

import '../../../../app/theme/app_theme.dart';
import '../../../../app/theme/design_tokens.dart';
import '../../../../core/format/money_format.dart';
import '../../../../shared/widgets/surface.dart';
import '../../data/dashboard_models.dart';

String wellStatusTone(String status) {
  switch (status) {
    case 'completed':
      return 'neutral';
    case 'final_review':
      return 'warning';
    case 'upcoming':
      return 'info';
    default:
      return 'success';
  }
}

class WellRowCard extends StatelessWidget {
  const WellRowCard({
    super.key,
    required this.well,
    required this.currency,
    required this.showBudget,
    required this.showActuals,
    this.onTap,
  });

  final DashboardWellRow well;
  final String currency;
  final bool showBudget;
  final bool showActuals;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final content = Padding(
      padding: const EdgeInsets.all(PilotSpace.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      well.wellCode,
                      style: TextStyle(
                        fontSize: PilotType.h3,
                        fontWeight: FontWeight.w700,
                        color: palette.text,
                      ),
                    ),
                    Text(
                      well.wellName,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: PilotType.meta, color: palette.muted),
                    ),
                    const SizedBox(height: PilotSpace.xxs),
                    Text(
                      '${well.rigCode} \u00b7 ${well.block.isEmpty ? 'No block' : well.block}',
                      style: TextStyle(fontSize: PilotType.micro, color: palette.meta),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: PilotSpace.sm),
              Wrap(
                spacing: PilotSpace.xs,
                runSpacing: PilotSpace.xs,
                alignment: WrapAlignment.end,
                children: <Widget>[
                  StatusTag(label: _statusLabel(well.status), tone: wellStatusTone(well.status)),
                  if (well.overBudget) const StatusTag(label: 'OVER AFE', tone: 'error'),
                  if ((well.draftSheets ?? 0) > 0)
                    StatusTag(
                      label: '${formatCount(well.draftSheets)} DRAFT',
                      tone: 'info',
                    ),
                ],
              ),
            ],
          ),
          const SizedBox(height: PilotSpace.sm),
          Wrap(
            spacing: PilotSpace.lg,
            runSpacing: PilotSpace.sm,
            children: <Widget>[
              _Metric(
                label: 'Effective AFE',
                value: showBudget ? formatMoneyFull(well.effectiveAfeAmount, currency) : unavailableFigure,
                restricted: !showBudget,
              ),
              _Metric(
                label: 'Recorded',
                value: showActuals ? formatMoneyFull(well.actualAmount, currency) : unavailableFigure,
                restricted: !showActuals,
              ),
              _Metric(
                label: 'Balance',
                value: showBudget && showActuals
                    ? formatMoneyFull(well.afeBalance, currency)
                    : unavailableFigure,
                restricted: !(showBudget && showActuals),
                tone: _balanceTone(well.afeBalance),
              ),
              _Metric(label: 'Planned days', value: formatDays(well.plannedDays)),
              _Metric(
                label: 'Elapsed days',
                value: showActuals ? formatDays(well.actualDays) : unavailableFigure,
                restricted: !showActuals,
                caption: well.actualDaysBasis.isEmpty ? null : 'basis: ${well.actualDaysBasis}',
              ),
              _Metric(
                label: 'Progress',
                value: formatDepth(well.actualDepth, well.depthUnit),
                caption: 'planned ${formatDepth(well.plannedDepth, well.depthUnit)}',
              ),
            ],
          ),
          if (onTap != null)
            Padding(
              padding: const EdgeInsets.only(top: PilotSpace.sm),
              child: Row(
                children: <Widget>[
                  Text(
                    'Open well detail',
                    style: TextStyle(
                      fontSize: PilotType.micro,
                      fontWeight: FontWeight.w700,
                      color: palette.accent,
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
      return PlainPanel(child: content, background: palette.paper);
    }
    return Material(
      color: palette.paper,
      borderRadius: BorderRadius.circular(PilotRadius.sm),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(PilotRadius.sm),
        child: Container(
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(PilotRadius.sm),
            border: Border.all(color: palette.rule),
          ),
          child: content,
        ),
      ),
    );
  }

  static String _statusLabel(String status) {
    switch (status) {
      case 'completed':
        return 'COMPLETED';
      case 'final_review':
        return 'FINAL REVIEW';
      case 'upcoming':
        return 'UPCOMING';
      case 'active':
        return 'ACTIVE';
      default:
        return status.toUpperCase();
    }
  }

  static String _balanceTone(String? balance) {
    final value = balance == null ? null : double.tryParse(balance);
    if (value == null) {
      return 'neutral';
    }
    return value < 0 ? 'error' : 'neutral';
  }
}

class _Metric extends StatelessWidget {
  const _Metric({
    required this.label,
    required this.value,
    this.restricted = false,
    this.tone = 'neutral',
    this.caption,
  });

  final String label;
  final String value;
  final bool restricted;
  final String tone;
  final String? caption;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final toneColors = PilotTheme.tonesOf(context).byName(tone);
    return SizedBox(
      width: 132,
      child: Column(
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
          Text(
            value,
            style: TextStyle(
              fontSize: PilotType.body,
              fontWeight: FontWeight.w700,
              color: tone == 'neutral' ? palette.text : toneColors.foreground,
            ),
          ),
          if (restricted)
            Text(
              'Restricted',
              style: TextStyle(fontSize: PilotType.micro, color: palette.meta),
            )
          else if (caption != null)
            Text(
              caption!,
              style: TextStyle(fontSize: PilotType.micro, color: palette.meta),
            ),
        ],
      ),
    );
  }
}
