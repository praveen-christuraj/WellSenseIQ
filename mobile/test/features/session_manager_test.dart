import 'package:flutter_test/flutter_test.dart';
import 'package:wellsenseiq_mobile/core/auth/session_manager.dart';
import 'package:wellsenseiq_mobile/core/errors/app_failure.dart';
import 'package:wellsenseiq_mobile/core/http/api_client.dart';
import 'package:wellsenseiq_mobile/core/http/fixture_api.dart';

import '../support/harness.dart';

void main() {
  late FixtureApi api;
  late SessionManager session;

  setUp(() {
    api = fixtureApi();
    session = SessionManager(api: api, clock: () => fixedNow);
  });

  tearDown(() => session.dispose());

  test('a cold start with no stored credential lands on sign-in', () async {
    await session.restore();
    expect(session.status, SessionStatus.signedOut);
    expect(session.user, isNull);
  });

  test('signing in moves to signed-in and records when it happened', () async {
    await session.signIn(
      organization: 'pilot-demo',
      email: managerEmail,
      password: fixturePassword,
    );
    expect(session.status, SessionStatus.signedIn);
    expect(session.user!.email, managerEmail);
    expect(session.signedInAt, fixedNow);
    expect(session.notice, isEmpty);
  });

  test('a wrong password keeps the form and reports the server answer', () async {
    await expectLater(
      session.signIn(
        organization: 'pilot-demo',
        email: managerEmail,
        password: 'nope',
      ),
      throwsA(isA<AppFailure>()),
    );
    expect(session.status, SessionStatus.signedOut);
    expect(session.lastFailure!.kind, FailureKind.unauthorized);
    expect(session.user, isNull);
  });

  test('an expired password is blocked rather than half signed in', () async {
    await session.signIn(
      organization: 'pilot-demo',
      email: expiredEmail,
      password: fixturePassword,
    );
    expect(session.status, SessionStatus.passwordBlocked);
    expect(session.user!.needsPasswordChange, isTrue);
    expect(session.user!.canReadDashboard, isTrue);
  });

  test('an expiry during use clears the user and explains why', () async {
    await session.signIn(
      organization: 'pilot-demo',
      email: managerEmail,
      password: fixturePassword,
    );
    api.simulateSessionExpiry();
    expect(session.status, SessionStatus.signedOut);
    expect(session.user, isNull);
    expect(session.notice.toLowerCase(), contains('session'));
  });

  test('a resume revalidates permission changes', () async {
    await session.signIn(
      organization: 'pilot-demo',
      email: managerEmail,
      password: fixturePassword,
    );
    await session.revalidate();
    expect(session.status, SessionStatus.signedIn);
    expect(session.user!.email, managerEmail);
  });

  test('signing out reports server revocation in fixture mode', () async {
    await session.signIn(
      organization: 'pilot-demo',
      email: managerEmail,
      password: fixturePassword,
    );
    final LogoutOutcome outcome = await session.signOut();
    expect(outcome.serverRevoked, isTrue);
    expect(session.status, SessionStatus.signedOut);
    expect(session.user, isNull);
  });

  test('the notice can be dismissed without clearing the session', () async {
    await session.signIn(
      organization: 'pilot-demo',
      email: managerEmail,
      password: fixturePassword,
    );
    api.simulateSessionExpiry();
    session.clearNotice();
    expect(session.notice, isEmpty);
    expect(session.status, SessionStatus.signedOut);
  });
}
