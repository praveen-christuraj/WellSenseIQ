import 'package:flutter_test/flutter_test.dart';
import 'package:wellsenseiq_mobile/core/errors/app_failure.dart';
import 'package:wellsenseiq_mobile/core/filters/filter_context.dart';
import 'package:wellsenseiq_mobile/core/http/api_client.dart';
import 'package:wellsenseiq_mobile/core/http/fixture_api.dart';
import 'package:wellsenseiq_mobile/features/dashboard/data/dashboard_models.dart';

import '../support/harness.dart';

void main() {
  final DateTime now = fixedNow;
  late FixtureApi api;

  setUp(() {
    api = fixtureApi();
  });

  Future<ApiSession> signIn(String email) => api.logIn(
        organization: 'pilot-demo',
        email: email,
        password: fixturePassword,
      );

  group('identity', () {
    test('a wrong password is an unauthorised failure, not a fallback', () async {
      await expectLater(
        api.logIn(
          organization: 'pilot-demo',
          email: managerEmail,
          password: 'wrong-password',
        ),
        throwsA(isA<AppFailure>()
            .having((AppFailure failure) => failure.kind, 'kind', FailureKind.unauthorized)),
      );
    });

    test('an unknown workspace is refused too', () async {
      await expectLater(
        api.logIn(
          organization: 'other-workspace',
          email: managerEmail,
          password: fixturePassword,
        ),
        throwsA(isA<AppFailure>()),
      );
    });

    test('the manager profile carries the three read keys and cannot write', () async {
      await signIn(managerEmail);
      final user = await api.fetchMe();
      expect(user.canReadDashboard, isTrue);
      expect(user.canReadBudget, isTrue);
      expect(user.canReadActuals, isTrue);
      expect(user.isOwner, isFalse);
      expect(user.needsPasswordChange, isFalse);
    });

    test('the expired profile is flagged before any dashboard opens', () async {
      final ApiSession session = await signIn(expiredEmail);
      expect(session.passwordExpired, isTrue);
      final user = await api.fetchMe();
      expect(user.needsPasswordChange, isTrue);
    });

    test('a read before sign-in is refused', () async {
      await expectLater(
        api.fetchDashboard(FilterContext.initial(now)),
        throwsA(isA<AppFailure>()
            .having((AppFailure failure) => failure.kind, 'kind', FailureKind.unauthorized)),
      );
    });
  });

  group('dashboard scopes', () {
    test('portfolio, rig and well scopes all resolve', () async {
      await signIn(managerEmail);
      final BusinessDashboard portfolio = await api.fetchDashboard(FilterContext.initial(now));
      expect(portfolio.synthetic, isTrue);
      expect(portfolio.fixtureId, isNotEmpty);
      expect(portfolio.kpis.wells, 3);
      expect(portfolio.alerts.first.kind, 'synthetic_fixture');

      final BusinessDashboard rig =
          await api.fetchDashboard(FilterContext.initial(now).withRig('rig-07'));
      expect(rig.kpis.wells, 1);

      final BusinessDashboard well =
          await api.fetchDashboard(FilterContext.initial(now).withWell('well-bravo-2'));
      expect(well.wells.single.wellId, 'well-bravo-2');
    });

    test('an uncovered scope fails loudly rather than inventing data', () async {
      await signIn(managerEmail);
      await expectLater(
        api.fetchDashboard(FilterContext.initial(now).withRig('rig-99')),
        throwsA(isA<AppFailure>()
            .having((AppFailure failure) => failure.kind, 'kind', FailureKind.notFound)
            .having((AppFailure failure) => failure.message, 'message', contains('fixture'))),
      );
    });

    test('a well filter takes precedence over a rig filter, as the route does', () async {
      await signIn(managerEmail);
      final BusinessDashboard dashboard = await api.fetchDashboard(
        FilterContext.initial(now).withWell('well-bravo-2', wellRigId: 'rig-11'),
      );
      expect(dashboard.wells.single.wellId, 'well-bravo-2');
    });

    test('an unsupported currency is refused', () async {
      await signIn(managerEmail);
      await expectLater(
        api.fetchDashboard(FilterContext.initial(now).withCurrency('XOF')),
        throwsA(isA<AppFailure>()),
      );
    });

    test('a plan-only account never receives budget or actual figures', () async {
      await signIn(rigReaderEmail);
      final BusinessDashboard dashboard = await api.fetchDashboard(FilterContext.initial(now));
      expect(dashboard.capabilities.plan, isTrue);
      expect(dashboard.capabilities.budget, isFalse);
      expect(dashboard.capabilities.actuals, isFalse);
      expect(dashboard.kpis.actualAmount, isNull);
      expect(dashboard.kpis.effectiveAfeAmount, isNull);
      expect(dashboard.kpis.afeBalance, isNull);
      expect(dashboard.afes, isEmpty);
      // Plan data is still there, which is what the account may see.
      expect(dashboard.kpis.wells, 3);
    });
  });

  group('well detail', () {
    test('serves AFE positions and the daily trend', () async {
      await signIn(managerEmail);
      final DashboardWellDetail detail = await api.fetchWellDetail(
        wellId: 'well-alpha-1',
        filters: FilterContext.initial(now),
      );
      expect(detail.well.wellId, 'well-alpha-1');
      expect(detail.afes, hasLength(2));
      expect(detail.daily, isNotEmpty);
      expect(detail.synthetic, isTrue);
    });

    test('the draft variant is chosen only when the flag is set', () async {
      await signIn(managerEmail);
      final DashboardWellDetail submitted = await api.fetchWellDetail(
        wellId: 'well-bravo-2',
        filters: FilterContext.initial(now),
      );
      final DashboardWellDetail withDrafts = await api.fetchWellDetail(
        wellId: 'well-bravo-2',
        filters: FilterContext.initial(now).withDrafts(true),
      );
      expect(submitted.well.actualAmount, isNot(withDrafts.well.actualAmount));
    });

    test('an unknown well is a 404-style failure', () async {
      await signIn(managerEmail);
      await expectLater(
        api.fetchWellDetail(wellId: 'well-unknown', filters: FilterContext.initial(now)),
        throwsA(isA<AppFailure>()
            .having((AppFailure failure) => failure.kind, 'kind', FailureKind.notFound)),
      );
    });
  });

  test('a simulated expiry returns the app to sign-in', () async {
    await signIn(managerEmail);
    AppFailure? reported;
    api.onSessionExpiredCallback = (AppFailure failure) => reported = failure;
    api.simulateSessionExpiry();
    expect(reported, isNotNull);
    expect(reported!.requiresSignIn, isTrue);
    await expectLater(api.fetchMe(), throwsA(isA<AppFailure>()));
  });
}
