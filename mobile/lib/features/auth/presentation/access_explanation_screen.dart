/// Shown when the account is valid but no pilot screen is permitted.
library;

import 'package:flutter/material.dart';

import '../../../app/app_scope.dart';
import '../../../app/nav_destinations.dart';
import '../../../app/theme/app_theme.dart';
import '../../../app/theme/design_tokens.dart';
import '../../../core/auth/session_user.dart';
import '../../../shared/widgets/surface.dart';

class AccessExplanationScreen extends StatelessWidget {
  const AccessExplanationScreen({super.key, required this.user});

  final SessionUser user;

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
              child: Container(
                padding: const EdgeInsets.all(PilotSpace.lg),
                decoration: BoxDecoration(
                  color: palette.paper,
                  borderRadius: BorderRadius.circular(PilotRadius.md),
                  border: Border.all(color: tones.border),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Icon(Icons.visibility_off_outlined, size: 26, color: tones.foreground),
                    PilotGaps.sm,
                    Text(
                      'No pilot screen is permitted for this account',
                      style: TextStyle(
                        fontSize: PilotType.h2,
                        fontWeight: FontWeight.w700,
                        color: palette.text,
                      ),
                    ),
                    PilotGaps.sm,
                    Text(
                      'Signed in as ${user.email} in ${user.organizationName.isEmpty ? user.organizationSlug : user.organizationName}. '
                      'The pilot reads the Business Dashboard, which needs one of the source '
                      'capabilities below. Your account currently holds '
                      '${user.permissionKeys.length} permission(s).',
                      style: TextStyle(fontSize: PilotType.label, color: palette.text, height: 1.5),
                    ),
                    PilotGaps.md,
                    PlainPanel(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          for (final spec in PilotNavigation.all) ...<Widget>[
                            MetaLine(
                              text: '${spec.label} (stage ${spec.stage}): ${spec.permissionNote}',
                              icon: Icons.key_outlined,
                            ),
                            PilotGaps.xs,
                          ],
                        ],
                      ),
                    ),
                    PilotGaps.md,
                    const MetaLine(
                      text: 'Ask a workspace administrator for rig-well:read, afe:read or '
                          'daily-cost:read to open the pilot.',
                      icon: Icons.support_agent_outlined,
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
            ),
          ),
        ),
      ),
    );
  }
}
