/// Dependency access for widgets.
library;

import 'package:flutter/widgets.dart';

import '../core/auth/session_manager.dart';
import '../core/config/app_config.dart';
import '../core/filters/filter_scope.dart';
import '../core/http/api_client.dart';
import 'pilot_settings.dart';

class AppDependencies {
  const AppDependencies({
    required this.config,
    required this.api,
    required this.session,
    required this.filters,
    required this.settings,
  });

  final AppConfig config;
  final WellSenseApi api;
  final SessionManager session;
  final FilterScope filters;
  final PilotSettings settings;
}

class AppScope extends InheritedWidget {
  const AppScope({super.key, required this.dependencies, required super.child});

  final AppDependencies dependencies;

  static AppDependencies of(BuildContext context) {
    final scope = context.dependOnInheritedWidgetOfExactType<AppScope>();
    assert(scope != null, 'AppScope is missing above this widget.');
    return scope!.dependencies;
  }

  static AppDependencies read(BuildContext context) {
    final scope = context.getInheritedWidgetOfExactType<AppScope>();
    assert(scope != null, 'AppScope is missing above this widget.');
    return scope!.dependencies;
  }

  @override
  bool updateShouldNotify(AppScope oldWidget) => oldWidget.dependencies != dependencies;
}
