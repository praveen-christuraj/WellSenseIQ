/// Shown when the account must set a new password first.
///
/// The pilot deliberately does not implement a password-change form: the API
/// refuses every other route with 403 while the flag is set, and the sanctioned
/// flow (with its policy, audit and session revocation) is the web application's.
library;

import 'package:flutter/material.dart';

import '../../../app/app_scope.dart';
import '../../../app/theme/app_theme.dart';
import '../../../app/theme/design_tokens.dart';
import '../../../core/auth/session_user.dart';
import '../../../shared/widgets/surface.dart';

class PasswordBlockedScreen extends StatelessWidget {
  const PasswordBlockedScreen({super.key, required this.user});

  final SessionUser? user;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final tones = PilotTheme.tonesOf(context).warning;
    return Scaffold(
      backgroundColor: palette.canvas,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(PilotSpace.lg),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 460),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  Container(
                    padding: const EdgeInsets.all(PilotSpace.lg),
                    decoration: BoxDecoration(
                      color: palette.paper,
                      borderRadius: BorderRadius.circular(PilotRadius.md),
                      border: Border.all(color: tones.border),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Icon(Icons.lock_clock_outlined, size: 26, color: tones.foreground),
                        PilotGaps.sm,
                        Text(
                          'A new password is required',
                          style: TextStyle(
                            fontSize: PilotType.h2,
                            fontWeight: FontWeight.w700,
                            color: palette.text,
                          ),
                        ),
                        PilotGaps.sm,
                        Text(
                          'The API will not serve any workspace data to '
                          '${user?.email ?? 'this account'} until its password is replaced. The '
                          'pilot has no password form on purpose: the trusted web application '
                          'owns the password policy, the audit trail and the session revocation '
                          'that follows a change.',
                          style: TextStyle(fontSize: PilotType.label, color: palette.text, height: 1.5),
                        ),
                        PilotGaps.md,
                        PlainPanel(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: <Widget>[
                              MetaLine(
                                text: user?.passwordExpired == true
                                    ? 'The password reached its maximum age.'
                                    : 'An administrator asked for a new password.',
                                icon: Icons.info_outline,
                              ),
                              if (user?.passwordDaysRemaining != null) ...<Widget>[
                                PilotGaps.xs,
                                MetaLine(
                                  text: 'Days remaining on the old password: '
                                      '${user!.passwordDaysRemaining}',
                                  icon: Icons.schedule,
                                ),
                              ],
                            ],
                          ),
                        ),
                        PilotGaps.lg,
                        Text(
                          'Next: open WellSenseIQ in a browser on a trusted device, set the new '
                          'password, then return here and sign in again.',
                          style: TextStyle(fontSize: PilotType.body, color: palette.muted, height: 1.5),
                        ),
                        PilotGaps.lg,
                        SizedBox(
                          width: double.infinity,
                          child: OutlinedButton.icon(
                            onPressed: () => AppScope.read(context).session.signOut(),
                            icon: const Icon(Icons.logout, size: 18),
                            label: const Text('Sign out'),
                          ),
                        ),
                      ],
                    ),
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
