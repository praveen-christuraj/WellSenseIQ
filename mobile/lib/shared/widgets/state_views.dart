/// The seven states the plan requires on every screen: loading, empty,
/// unavailable, forbidden, stale, offline and retry.
///
/// They are separate widgets on purpose. A restricted value must never look like
/// an error, an offline screen must not look empty, and a failed refresh over
/// existing data must keep the data visible.
library;

import 'package:flutter/material.dart';

import '../../app/theme/app_theme.dart';
import '../../app/theme/design_tokens.dart';
import '../../core/errors/app_failure.dart';
import 'surface.dart';

class LoadingPanel extends StatelessWidget {
  const LoadingPanel({super.key, this.label = 'Reading the workspace\u2026'});

  final String label;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: PilotSpace.xxxl),
      child: Column(
        children: <Widget>[
          const SizedBox(
            width: 22,
            height: 22,
            child: CircularProgressIndicator(strokeWidth: 2.4),
          ),
          const SizedBox(height: PilotSpace.md),
          Text(label, style: TextStyle(fontSize: PilotType.meta, color: palette.muted)),
        ],
      ),
    );
  }
}

class EmptyPanel extends StatelessWidget {
  const EmptyPanel({
    super.key,
    required this.title,
    required this.message,
    this.icon = Icons.inbox_outlined,
    this.action,
  });

  final String title;
  final String message;
  final IconData icon;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: PilotSpace.xxl, horizontal: PilotSpace.lg),
      child: Column(
        children: <Widget>[
          Icon(icon, size: 28, color: palette.meta),
          const SizedBox(height: PilotSpace.md),
          Text(
            title,
            textAlign: TextAlign.center,
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: PilotSpace.xs),
          Text(
            message,
            textAlign: TextAlign.center,
            style: TextStyle(fontSize: PilotType.body, color: palette.muted, height: 1.45),
          ),
          if (action != null) ...<Widget>[const SizedBox(height: PilotSpace.md), action!],
        ],
      ),
    );
  }
}

/// Shown when the caller may not read a section. It says what is missing and
/// never prints a placeholder zero.
class RestrictedPanel extends StatelessWidget {
  const RestrictedPanel({
    super.key,
    required this.title,
    required this.message,
    this.icon = Icons.lock_outline,
  });

  final String title;
  final String message;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    final tones = PilotTheme.tonesOf(context).warning;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: PilotSpace.xl, horizontal: PilotSpace.lg),
      child: Column(
        children: <Widget>[
          Icon(icon, size: 26, color: tones.foreground),
          const SizedBox(height: PilotSpace.sm),
          Text(
            title,
            textAlign: TextAlign.center,
            style: Theme.of(context).textTheme.titleMedium?.copyWith(color: tones.foreground),
          ),
          const SizedBox(height: PilotSpace.xs),
          Text(
            message,
            textAlign: TextAlign.center,
            style: TextStyle(fontSize: PilotType.body, color: PilotTheme.paletteOf(context).muted, height: 1.45),
          ),
        ],
      ),
    );
  }
}

/// A failure with the server's own words and a retry that keeps the filters.
class FailurePanel extends StatelessWidget {
  const FailurePanel({
    super.key,
    required this.failure,
    this.onRetry,
    this.onSignOut,
    this.compact = false,
  });

  final AppFailure failure;
  final Future<void> Function()? onRetry;
  final VoidCallback? onSignOut;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final tones = PilotTheme.tonesOf(context);
    final tone = failure.kind == FailureKind.offline || failure.kind == FailureKind.timeout
        ? tones.warning
        : tones.error;
    final icon = switch (failure.kind) {
      FailureKind.offline => Icons.wifi_off_outlined,
      FailureKind.timeout => Icons.hourglass_disabled_outlined,
      FailureKind.forbidden || FailureKind.blocked => Icons.lock_outline,
      FailureKind.unauthorized => Icons.lock_clock_outlined,
      FailureKind.throttled => Icons.timelapse_outlined,
      FailureKind.notFound => Icons.search_off_outlined,
      _ => Icons.error_outline,
    };
    return Padding(
      padding: EdgeInsets.symmetric(
        vertical: compact ? PilotSpace.md : PilotSpace.xl,
        horizontal: PilotSpace.lg,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Icon(icon, size: 22, color: tone.foreground),
              const SizedBox(width: PilotSpace.sm),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      failure.title,
                      style: TextStyle(
                        fontSize: PilotType.h3,
                        fontWeight: FontWeight.w700,
                        color: tone.foreground,
                      ),
                    ),
                    const SizedBox(height: PilotSpace.xxs),
                    Text(
                      failure.message,
                      style: TextStyle(
                        fontSize: PilotType.body,
                        color: palette.text,
                        height: 1.45,
                      ),
                    ),
                    if (failure.statusCode != null)
                      Padding(
                        padding: const EdgeInsets.only(top: PilotSpace.xs),
                        child: Text(
                          'HTTP ${failure.statusCode} \u00b7 ${failure.kind.name}',
                          style: TextStyle(fontSize: PilotType.micro, color: palette.meta),
                        ),
                      ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: PilotSpace.md),
          Wrap(
            spacing: PilotSpace.sm,
            runSpacing: PilotSpace.sm,
            children: <Widget>[
              if (onRetry != null && failure.retryable)
                FilledButton.icon(
                  onPressed: () {
                    onRetry!();
                  },
                  icon: const Icon(Icons.refresh, size: 18),
                  label: const Text('Try again'),
                ),
              if (onSignOut != null && failure.requiresSignIn)
                OutlinedButton.icon(
                  onPressed: onSignOut,
                  icon: const Icon(Icons.logout, size: 18),
                  label: const Text('Sign in again'),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

/// A refresh failed but the previous figures are still valid as of [fetchedAt].
class StaleBanner extends StatelessWidget {
  const StaleBanner({
    super.key,
    required this.failure,
    this.onRetry,
    this.fetchedAtLabel = '',
  });

  final AppFailure failure;
  final Future<void> Function()? onRetry;
  final String fetchedAtLabel;

  @override
  Widget build(BuildContext context) {
    final tones = PilotTheme.tonesOf(context);
    final background = failure.kind == FailureKind.offline ? tones.warning : tones.error;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: PilotSpace.md, vertical: PilotSpace.sm),
      decoration: BoxDecoration(
        color: background.background,
        border: Border.all(color: background.border),
        borderRadius: BorderRadius.circular(PilotRadius.sm),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Icon(
            failure.kind == FailureKind.offline ? Icons.wifi_off_outlined : Icons.sync_problem_outlined,
            size: 18,
            color: background.foreground,
          ),
          const SizedBox(width: PilotSpace.sm),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  failure.kind == FailureKind.offline ? 'Offline \u00b7 showing the last figures' : 'Refresh failed \u00b7 showing the last figures',
                  style: TextStyle(
                    fontSize: PilotType.meta,
                    fontWeight: FontWeight.w700,
                    color: background.foreground,
                  ),
                ),
                Text(
                  fetchedAtLabel.isEmpty
                      ? failure.message
                      : '$fetchedAtLabel \u00b7 ${failure.message}',
                  style: TextStyle(fontSize: PilotType.meta, color: background.foreground, height: 1.4),
                ),
              ],
            ),
          ),
          if (onRetry != null)
            TextButton(
              onPressed: () {
                onRetry!();
              },
              child: const Text('Retry'),
            ),
        ],
      ),
    );
  }
}

/// The persistent reminder that the figures are invented.
class SyntheticBanner extends StatelessWidget {
  const SyntheticBanner({super.key, required this.fixtureId});

  final String fixtureId;

  @override
  Widget build(BuildContext context) {
    final tones = PilotTheme.tonesOf(context).info;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: PilotSpace.md, vertical: PilotSpace.sm),
      decoration: BoxDecoration(
        color: tones.background,
        border: Border.all(color: tones.border),
        borderRadius: BorderRadius.circular(PilotRadius.sm),
      ),
      child: Row(
        children: <Widget>[
          Icon(Icons.science_outlined, size: 16, color: tones.foreground),
          const SizedBox(width: PilotSpace.sm),
          Expanded(
            child: Text(
              'SYNTHETIC PILOT DATA \u00b7 $fixtureId \u00b7 not a live workspace',
              style: TextStyle(
                fontSize: PilotType.micro,
                fontWeight: FontWeight.w700,
                letterSpacing: 0.4,
                color: tones.foreground,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// The alert list the API returns. Severity is carried by an icon and a word as
/// well as a colour, so it survives both dark mode and colour-blind viewing.
class AlertCard extends StatelessWidget {
  const AlertCard({super.key, required this.severity, required this.title, required this.detail});

  final String severity;
  final String title;
  final String detail;

  @override
  Widget build(BuildContext context) {
    final tone = PilotTheme.tonesOf(context).byName(severity);
    final icon = switch (severity) {
      'error' => Icons.error_outline,
      'warning' => Icons.warning_amber_outlined,
      _ => Icons.info_outline,
    };
    return PlainPanel(
      background: tone.background,
      borderColor: tone.border,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Icon(icon, size: 18, color: tone.foreground),
          const SizedBox(width: PilotSpace.sm),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  title,
                  style: TextStyle(
                    fontSize: PilotType.label,
                    fontWeight: FontWeight.w700,
                    color: tone.foreground,
                  ),
                ),
                if (detail.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: PilotSpace.xxs),
                    child: Text(
                      detail,
                      style: TextStyle(
                        fontSize: PilotType.meta,
                        color: PilotTheme.paletteOf(context).text,
                        height: 1.4,
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
