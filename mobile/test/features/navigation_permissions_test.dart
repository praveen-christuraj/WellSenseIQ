import 'package:flutter_test/flutter_test.dart';
import 'package:wellsenseiq_mobile/app/nav_destinations.dart';
import 'package:wellsenseiq_mobile/core/auth/session_user.dart';

SessionUser userWith({
  List<String> permissions = const <String>[],
  bool owner = false,
  String email = 'user@wellsenseiq.example',
}) =>
    SessionUser(
      id: 'user-1',
      email: email,
      fullName: 'Pilot User',
      organizationName: 'Pilot Workspace',
      organizationSlug: 'pilot-demo',
      isOwner: owner,
      permissionKeys: permissions.toSet(),
      mustChangePassword: false,
      passwordExpired: false,
      passwordDaysRemaining: null,
      roleNames: const <String>['Pilot Role'],
    );

void main() {
  test('an account with a dashboard read key gets the three pilot destinations', () {
    final List<DestinationSpec> destinations =
        PilotNavigation.forUser(userWith(permissions: <String>['rig-well:read']));
    expect(destinations.map((DestinationSpec spec) => spec.id), <PilotDestination>[
      PilotDestination.home,
      PilotDestination.dashboard,
      PilotDestination.wells,
    ]);
  });

  test('the owner sees them without an explicit key', () {
    expect(PilotNavigation.forUser(userWith(owner: true)), hasLength(3));
  });

  test('an account with no read key gets no navigation, so the gate explains why', () {
    expect(PilotNavigation.forUser(userWith()), isEmpty);
    expect(PilotNavigation.forUser(null), isEmpty);
  });

  test('only stages A-C are offered, so no destination is a dead end', () {
    expect(
      PilotNavigation.all.map((DestinationSpec spec) => spec.id).toSet(),
      <PilotDestination>{
        PilotDestination.home,
        PilotDestination.dashboard,
        PilotDestination.wells,
      },
    );
    for (final DestinationSpec spec in PilotNavigation.all) {
      expect(spec.availableInPilot, isTrue, reason: '${spec.id} is declared unavailable');
      expect(spec.stage, 'A\u2013C');
      expect(spec.permissionNote, isNotEmpty);
    }
    expect(PilotNavigation.forUser(userWith(permissions: <String>['rig-well:read'])),
        hasLength(PilotNavigation.all.length));
  });
}
