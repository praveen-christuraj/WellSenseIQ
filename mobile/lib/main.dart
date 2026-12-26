/// Entry point of the WellSenseIQ read-only Android pilot.
///
/// Stages A–C of `docs/mobile/README.md`: sign-in, session handling, a
/// permission-aware Home, the Business Dashboard with rig-wise filtering, and
/// well detail with AFE positions and the daily expenditure trend.
library;

import 'package:flutter/material.dart';

import 'app/app_scope.dart';
import 'app/bootstrap.dart';
import 'app/wellsense_app.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final AppDependencies dependencies = await PilotBootstrap.boot();
  runApp(WellSenseIQApp(dependencies: dependencies));
}
