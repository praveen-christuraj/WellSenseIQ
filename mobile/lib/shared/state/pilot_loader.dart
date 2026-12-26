/// One loader contract for every screen.
///
/// It keeps three things apart that a naive `FutureBuilder` merges:
/// * the last successful value, so the screen is not emptied by a failed refresh;
/// * the current failure, so a stale screen can say what went wrong;
/// * the request generation, so a slow response for an older filter set can
///   never overwrite a newer one (docs/mobile/README.md NAV-01).
library;

import 'package:flutter/material.dart';

import '../../core/errors/app_failure.dart';

@immutable
class PilotSnapshot<T> {
  const PilotSnapshot({
    this.data,
    this.failure,
    this.loading = false,
    this.fetchedAt,
    required this.reload,
  });

  final T? data;
  final AppFailure? failure;
  final bool loading;
  final DateTime? fetchedAt;
  final Future<void> Function() reload;

  bool get hasData => data != null;

  /// True when earlier data is still on screen but the refresh failed.
  bool get isStale => data != null && failure != null;

  /// True when a restricted section should replace the data: the failure says
  /// the caller may not read it, and nothing older is being shown.
  bool get isRestricted => failure != null && failure!.isRestriction && data == null;

  /// True when the very first load failed with a non-restriction failure.
  bool get isEmptyFailure => data == null && failure != null && !failure!.isRestriction;
}

class PilotLoader<T> extends StatefulWidget {
  const PilotLoader({
    super.key,
    required this.watch,
    required this.load,
    required this.builder,
  });

  /// Anything that should trigger a reload when it changes: the filter
  /// revision, a well id, the signed-in account.
  final Object? watch;

  final Future<T> Function() load;
  final Widget Function(BuildContext context, PilotSnapshot<T> snapshot) builder;

  @override
  State<PilotLoader<T>> createState() => _PilotLoaderState<T>();
}

class _PilotLoaderState<T> extends State<PilotLoader<T>> {
  T? _data;
  AppFailure? _failure;
  bool _loading = true;
  DateTime? _fetchedAt;
  int _generation = 0;

  @override
  void initState() {
    super.initState();
    _run();
  }

  @override
  void didUpdateWidget(covariant PilotLoader<T> oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.watch != widget.watch) {
      setState(() {
        _loading = true;
        _failure = null;
      });
      _run();
    }
  }

  Future<void> _run() async {
    final generation = ++_generation;
    try {
      final value = await widget.load();
      if (!mounted || generation != _generation) {
        return;
      }
      setState(() {
        _data = value;
        _failure = null;
        _loading = false;
        _fetchedAt = DateTime.now();
      });
    } on AppFailure catch (failure) {
      if (!mounted || generation != _generation) {
        return;
      }
      setState(() {
        _failure = failure;
        _loading = false;
      });
    } catch (error) {
      if (!mounted || generation != _generation) {
        return;
      }
      setState(() {
        _failure = AppFailure(
          FailureKind.unknown,
          'The app could not finish reading this screen ($error). Nothing was changed.',
        );
        _loading = false;
      });
    }
  }

  Future<void> _reload() async {
    if (mounted) {
      setState(() {
        _loading = true;
        _failure = null;
      });
    }
    await _run();
  }

  @override
  Widget build(BuildContext context) => widget.builder(
        context,
        PilotSnapshot<T>(
          data: _data,
          failure: _failure,
          loading: _loading,
          fetchedAt: _fetchedAt,
          reload: _reload,
        ),
      );
}
