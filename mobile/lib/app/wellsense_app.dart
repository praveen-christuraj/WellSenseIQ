/// The application widget: scope, themes and the session gate.
library;

import 'package:flutter/material.dart';

import '../core/config/app_config.dart';
import 'app_scope.dart';
import 'session_gate.dart';
import 'theme/app_theme.dart';

class WellSenseIQApp extends StatefulWidget {
  const WellSenseIQApp({super.key, required this.dependencies});

  final AppDependencies dependencies;

  @override
  State<WellSenseIQApp> createState() => _WellSenseIQAppState();
}

class _WellSenseIQAppState extends State<WellSenseIQApp> {
  @override
  void initState() {
    super.initState();
    widget.dependencies.settings.addListener(_rebuild);
  }

  @override
  void dispose() {
    widget.dependencies.settings.removeListener(_rebuild);
    super.dispose();
  }

  void _rebuild() {
    if (mounted) {
      setState(() {});
    }
  }

  @override
  Widget build(BuildContext context) {
    final settings = widget.dependencies.settings;
    return AppScope(
      dependencies: widget.dependencies,
      child: MaterialApp(
        title: AppConfig.appTitle,
        debugShowCheckedModeBanner: false,
        theme: PilotTheme.light(),
        darkTheme: PilotTheme.dark(),
        themeMode: settings.themeMode,
        home: const SessionGate(),
      ),
    );
  }
}
