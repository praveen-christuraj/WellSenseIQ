/// Decides which top-level screen the session state allows.
library;

import 'package:flutter/material.dart';

import '../core/auth/session_manager.dart';
import '../core/filters/filter_scope.dart';
import '../core/auth/session_user.dart';
import '../features/auth/presentation/access_explanation_screen.dart';
import '../features/auth/presentation/password_blocked_screen.dart';
import '../features/auth/presentation/sign_in_screen.dart';
import '../shared/widgets/surface.dart';
import 'app_scope.dart';
import 'app_shell.dart';
import 'theme/app_theme.dart';
import 'theme/design_tokens.dart';

class SessionGate extends StatefulWidget {
  const SessionGate({super.key});

  @override
  State<SessionGate> createState() => _SessionGateState();
}

class _SessionGateState extends State<SessionGate> with WidgetsBindingObserver {
  SessionStatus? _lastStatus;
  late final SessionManager _session;
  late final FilterScope _filters;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    final dependencies = AppScope.read(context);
    _session = dependencies.session;
    _filters = dependencies.filters;
    dependencies.session.addListener(_onSessionChanged);
    // After the first frame, so the restoring state is rendered before any
    // listener notification arrives.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) {
        return;
      }
      if (dependencies.session.status == SessionStatus.restoring) {
        dependencies.session.restore();
      }
    });
  }

  @override
  void dispose() {
    _session.removeListener(_onSessionChanged);
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Rights can change while the app is backgrounded: re-check on resume
    // (docs/mobile/README.md §02).
    if (state == AppLifecycleState.resumed && mounted) {
      AppScope.read(context).session.revalidate();
    }
  }

  void _onSessionChanged() {
    final status = _session.status;
    if (status == _lastStatus) {
      return;
    }
    final previous = _lastStatus;
    _lastStatus = status;
    if (previous != status && (status == SessionStatus.signedIn || status == SessionStatus.signedOut)) {
      // A new account must never inherit the previous account's filters.
      _filters.reset();
    }
    if (mounted) {
      setState(() {});
    }
  }

  @override
  Widget build(BuildContext context) {
    final dependencies = AppScope.of(context);
    final session = dependencies.session;
    _lastStatus = session.status;

    if (!dependencies.config.isUsable) {
      return _ConfigurationProblemScreen(problem: dependencies.config.problem ?? 'Not configured');
    }

    switch (session.status) {
      case SessionStatus.restoring:
        return const _SplashScreen();
      case SessionStatus.signedOut:
        return SignInScreen(notice: session.notice);
      case SessionStatus.passwordBlocked:
        return PasswordBlockedScreen(user: session.user);
      case SessionStatus.signedIn:
        final user = session.user;
        if (user == null) {
          return SignInScreen(notice: session.notice);
        }
        if (!user.canReadDashboard) {
          return AccessExplanationScreen(user: user);
        }
        return AppShell(key: ValueKey<String>(user.id), user: user);
    }
  }
}

class _SplashScreen extends StatelessWidget {
  const _SplashScreen();

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    return Scaffold(
      backgroundColor: palette.navigation,
      body: Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: <Widget>[
            Container(
              width: 54,
              height: 54,
              decoration: BoxDecoration(
                color: PilotBrand.shade600,
                borderRadius: BorderRadius.circular(PilotRadius.lg),
              ),
              alignment: Alignment.center,
              child: const Text(
                'W',
                style: TextStyle(
                  fontSize: 24,
                  fontWeight: FontWeight.w700,
                  color: Colors.white,
                ),
              ),
            ),
            const SizedBox(height: PilotSpace.lg),
            Text(
              'WellSenseIQ',
              style: TextStyle(
                fontSize: PilotType.h2,
                fontWeight: FontWeight.w700,
                color: palette.onNavigation,
              ),
            ),
            const SizedBox(height: PilotSpace.xxs),
            Text(
              'Read-only pilot \u00b7 checking the saved session',
              style: TextStyle(fontSize: PilotType.meta, color: palette.meta),
            ),
            const SizedBox(height: PilotSpace.xl),
            SizedBox(
              width: 20,
              height: 20,
              child: CircularProgressIndicator(strokeWidth: 2.2, color: palette.accent),
            ),
          ],
        ),
      ),
    );
  }
}

class _ConfigurationProblemScreen extends StatelessWidget {
  const _ConfigurationProblemScreen({required this.problem});

  final String problem;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(PilotSpace.xl),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 520),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Icon(Icons.settings_suggest_outlined, size: 32, color: palette.meta),
                  PilotGaps.md,
                  Text('This build is not configured', style: Theme.of(context).textTheme.headlineSmall),
                  PilotGaps.sm,
                  Text(
                    problem,
                    style: TextStyle(fontSize: PilotType.label, color: palette.text, height: 1.5),
                  ),
                  PilotGaps.lg,
                  const MetaLine(
                    text: 'Fixture mode is never used as a substitute for a broken staging '
                        'configuration. Rebuild with an approved origin, or with '
                        'WELLSENSEIQ_DATA_SOURCE=fixture for the synthetic pilot.',
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
