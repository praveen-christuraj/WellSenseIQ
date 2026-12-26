/// Permission-aware navigation.
///
/// `docs/mobile/README.md` §03 defines four destinations for the full product
/// (Home · Wells · Operations · Reports). Stages A–C deliver Home, the Business
/// Dashboard and Wells; Operations and Reports arrive in stages E and F, so they
/// are declared here but not offered by this build rather than shown as dead
/// ends.
library;

import 'package:flutter/material.dart';

import '../core/auth/session_user.dart';

enum PilotDestination { home, dashboard, wells }

@immutable
class DestinationSpec {
  const DestinationSpec({
    required this.id,
    required this.label,
    required this.icon,
    required this.selectedIcon,
    required this.stage,
    required this.availableInPilot,
    required this.permissionNote,
  });

  final PilotDestination id;
  final String label;
  final IconData icon;
  final IconData selectedIcon;
  final String stage;
  final bool availableInPilot;
  final String permissionNote;
}

class PilotNavigation {
  const PilotNavigation._();

  static const List<DestinationSpec> all = <DestinationSpec>[
    DestinationSpec(
      id: PilotDestination.home,
      label: 'Home',
      icon: Icons.dashboard_outlined,
      selectedIcon: Icons.dashboard,
      stage: 'A\u2013C',
      availableInPilot: true,
      permissionNote: 'Needs rig-well:read, afe:read or daily-cost:read',
    ),
    DestinationSpec(
      id: PilotDestination.dashboard,
      label: 'Dashboard',
      icon: Icons.insights_outlined,
      selectedIcon: Icons.insights,
      stage: 'A\u2013C',
      availableInPilot: true,
      permissionNote: 'Needs rig-well:read, afe:read or daily-cost:read',
    ),
    DestinationSpec(
      id: PilotDestination.wells,
      label: 'Wells',
      icon: Icons.list_alt_outlined,
      selectedIcon: Icons.list_alt,
      stage: 'A\u2013C',
      availableInPilot: true,
      permissionNote: 'Needs rig-well:read or another dashboard source capability',
    ),
  ];

  /// Destinations this account may see. The API is still the authority for every
  /// figure; this only decides which screens are worth opening.
  static List<DestinationSpec> forUser(SessionUser? user) {
    if (user == null) {
      return const <DestinationSpec>[];
    }
    return all
        .where((DestinationSpec spec) => spec.availableInPilot && _allowed(spec, user))
        .toList(growable: false);
  }

  static bool _allowed(DestinationSpec spec, SessionUser user) {
    switch (spec.id) {
      case PilotDestination.home:
      case PilotDestination.dashboard:
      case PilotDestination.wells:
        return user.canReadDashboard;
    }
  }
}
