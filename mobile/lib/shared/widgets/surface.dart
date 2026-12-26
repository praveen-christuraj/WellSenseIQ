/// Surfaces, headings and the small typographic pieces every screen shares.
library;

import 'dart:ui' show FontFeature;

import 'package:flutter/material.dart';

import '../../app/theme/design_tokens.dart';
import '../../app/theme/app_theme.dart';

class SectionCard extends StatelessWidget {
  const SectionCard({
    super.key,
    required this.title,
    this.subtitle,
    this.actions,
    this.child,
    this.padding = const EdgeInsets.all(PilotSpace.lg),
    this.tone,
  });

  final String title;
  final String? subtitle;
  final Widget? actions;
  final Widget? child;
  final EdgeInsets padding;
  final String? tone;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final tones = PilotTheme.tonesOf(context);
    final emphasis = tone == null ? null : tones.byName(tone!);
    return Container(
      decoration: BoxDecoration(
        color: palette.paper,
        borderRadius: BorderRadius.circular(PilotRadius.md),
        border: Border.all(color: emphasis?.border ?? palette.rule),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(
              PilotSpace.lg,
              PilotSpace.md,
              PilotSpace.md,
              PilotSpace.sm,
            ),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        title,
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                      if (subtitle != null && subtitle!.isNotEmpty)
                        Padding(
                          padding: const EdgeInsets.only(top: PilotSpace.xxs),
                          child: Text(
                            subtitle!,
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                        ),
                    ],
                  ),
                ),
                if (actions != null) ...<Widget>[const PilotGaps.inlineSm, actions!],
              ],
            ),
          ),
          Divider(color: palette.rule, height: 1),
          if (child != null) Padding(padding: padding, child: child),
        ],
      ),
    );
  }
}

/// A bordered surface without a heading, for nested blocks.
class PlainPanel extends StatelessWidget {
  const PlainPanel({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(PilotSpace.md),
    this.background,
    this.borderColor,
  });

  final Widget child;
  final EdgeInsets padding;
  final Color? background;
  final Color? borderColor;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    return Container(
      padding: padding,
      decoration: BoxDecoration(
        color: background ?? palette.sunken,
        borderRadius: BorderRadius.circular(PilotRadius.sm),
        border: Border.all(color: borderColor ?? palette.rule),
      ),
      child: child,
    );
  }
}

/// A status chip. The tone colours data; the label always carries the meaning.
class StatusTag extends StatelessWidget {
  const StatusTag({super.key, required this.label, this.tone = 'neutral', this.icon});

  final String label;
  final String tone;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final tones = PilotTheme.tonesOf(context).byName(tone);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: PilotSpace.sm, vertical: PilotSpace.xxs),
      decoration: BoxDecoration(
        color: tones.background,
        borderRadius: BorderRadius.circular(PilotRadius.pill),
        border: Border.all(color: tones.border),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          if (icon != null) ...<Widget>[
            Icon(icon, size: 13, color: tones.foreground),
            const SizedBox(width: PilotSpace.xs),
          ],
          Text(
            label,
            style: TextStyle(
              fontSize: PilotType.micro,
              fontWeight: FontWeight.w700,
              color: tones.foreground,
              letterSpacing: 0.3,
            ),
          ),
        ],
      ),
    );
  }
}

/// A label above a figure, used inside panels and dense rows.
class LabelValue extends StatelessWidget {
  const LabelValue({
    super.key,
    required this.label,
    required this.value,
    this.valueStyle,
    this.trailing,
    this.caption,
  });

  final String label;
  final String value;
  final TextStyle? valueStyle;
  final Widget? trailing;
  final String? caption;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          label.toUpperCase(),
          style: TextStyle(
            fontSize: PilotType.micro,
            fontWeight: FontWeight.w700,
            letterSpacing: 0.5,
            color: palette.meta,
          ),
        ),
        const SizedBox(height: PilotSpace.xxs),
        Row(
          crossAxisAlignment: CrossAxisAlignment.center,
          children: <Widget>[
            Flexible(
              child: Text(
                value,
                style: valueStyle ??
                    TextStyle(
                      fontSize: PilotType.figure,
                      fontWeight: FontWeight.w700,
                      color: palette.text,
                      fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
                    ),
              ),
            ),
            if (trailing != null) ...<Widget>[const SizedBox(width: PilotSpace.sm), trailing!],
          ],
        ),
        if (caption != null && caption!.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: PilotSpace.xxs),
            child: Text(caption!, style: Theme.of(context).textTheme.bodySmall),
          ),
      ],
    );
  }
}

class MetaLine extends StatelessWidget {
  const MetaLine({super.key, required this.text, this.icon});

  final String text;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        if (icon != null) ...<Widget>[
          Icon(icon, size: 14, color: palette.meta),
          const SizedBox(width: PilotSpace.xs),
        ],
        Expanded(
          child: Text(
            text,
            style: TextStyle(fontSize: PilotType.meta, color: palette.meta, height: 1.4),
          ),
        ),
      ],
    );
  }
}
