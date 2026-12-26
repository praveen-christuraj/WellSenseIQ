import 'dart:convert';
import 'dart:io' show Cookie;

import 'package:flutter_test/flutter_test.dart';
import 'package:wellsenseiq_mobile/core/config/app_config.dart';
import 'package:wellsenseiq_mobile/core/errors/app_failure.dart';
import 'package:wellsenseiq_mobile/core/filters/filter_context.dart';
import 'package:wellsenseiq_mobile/core/http/api_client.dart';
import 'package:wellsenseiq_mobile/core/http/api_request.dart';
import 'package:wellsenseiq_mobile/core/http/credential_store.dart';
import 'package:wellsenseiq_mobile/core/http/http_api_client.dart';
import 'package:wellsenseiq_mobile/core/http/transport.dart';

class FakeCall {
  const FakeCall(this.uri, this.method, this.headers, this.body);
  final Uri uri;
  final ApiMethod method;
  final Map<String, String> headers;
  final String? body;

  String get path => uri.path;
  Map<String, String> get query => uri.queryParameters;
}

class FakeTransport implements HttpTransport {
  FakeTransport(this.handler);

  final TransportResponse Function(FakeCall call) handler;
  final List<FakeCall> calls = <FakeCall>[];
  bool closed = false;

  @override
  Future<TransportResponse> send({
    required Uri uri,
    required ApiMethod method,
    required Map<String, String> headers,
    String? jsonBody,
  }) async {
    final FakeCall call = FakeCall(uri, method, Map<String, String>.from(headers), jsonBody);
    calls.add(call);
    return handler(call);
  }

  @override
  void close() {
    closed = true;
  }
}

TransportResponse jsonOk(Map<String, Object?> payload, {List<Cookie> cookies = const <Cookie>[]}) =>
    TransportResponse(statusCode: 200, body: jsonEncode(payload), cookies: cookies);

TransportResponse errorJson(int status, String detail) =>
    TransportResponse(statusCode: status, body: jsonEncode(<String, Object?>{'detail': detail}));

Cookie authCookie(String value) => Cookie('refresh_token', value)
  ..path = '/api/v1/auth'
  ..httpOnly = true
  ..secure = true
  ..maxAge = 3600;

Map<String, Object?> loginPayload(String token) => <String, Object?>{
      'access_token': token,
      'token_type': 'bearer',
      'expires_in': 1800,
      'must_change_password': false,
      'password_expired': false,
    };

Map<String, Object?> mePayload() => <String, Object?>{
      'id': 'user-1',
      'email': 'manager@wellsenseiq.example',
      'full_name': 'Pilot Finance Manager',
      'organization_name': 'Pilot Workspace',
      'organization_slug': 'pilot-demo',
      'is_owner': false,
      'permission_keys': <String>['rig-well:read', 'afe:read', 'daily-cost:read'],
      'must_change_password': false,
      'password_expired': false,
      'roles': <Object?>[],
    };

Map<String, Object?> dashboardPayload() => <String, Object?>{
      'generated_at': '2026-03-31T18:05:00',
      'include_draft': false,
      'currency': 'USD',
      'default_currency': 'USD',
      'capabilities': <String, Object?>{'plan': true, 'budget': true, 'actuals': true},
      'filters': <String, Object?>{
        'rigs': <Object?>[],
        'wells': <Object?>[],
        'afes': <Object?>[],
        'currencies': <String>['USD'],
        'default_currency': 'USD',
        'afe_types': <String>['Drilling'],
      },
      'kpis': <String, Object?>{'wells': 3, 'actual_amount': '10632915.000'},
      'alerts': <Object?>[],
      'daily': <Object?>[],
      'wells': <Object?>[],
      'afes': <Object?>[],
      'rigs': <Object?>[],
    };

class ClientFixture {
  ClientFixture(this.client, this.transport, this.store, this.failures);

  final HttpApiClient client;
  final FakeTransport transport;
  final MemoryCredentialStore store;
  final List<AppFailure> failures;
}

ClientFixture buildClient(TransportResponse Function(FakeCall call) handler) {
  final AppConfig config = AppConfig.resolve(
    dataSourceValue: 'staging',
    originValue: 'https://staging.example.com',
    buildLabel: 'test',
  );
  final FakeTransport transport = FakeTransport(handler);
  final MemoryCredentialStore store = MemoryCredentialStore();
  final List<AppFailure> failures = <AppFailure>[];
  final HttpApiClient client = HttpApiClient(
    config: config,
    transport: transport,
    credentialStore: store,
    clock: () => DateTime.utc(2026, 3, 31, 12),
  )..onSessionExpiredCallback = failures.add;
  return ClientFixture(client, transport, store, failures);
}

void main() {
  test('login stores the token, persists the cookie and never sends it to the dashboard', () async {
    final ClientFixture fixture = buildClient((FakeCall call) {
      if (call.path == '/api/v1/auth/login') {
        return jsonOk(loginPayload('token-1'), cookies: <Cookie>[authCookie('refresh-1')]);
      }
      return jsonOk(dashboardPayload());
    });

    await fixture.client.logIn(
      organization: 'pilot-demo',
      email: 'manager@wellsenseiq.example',
      password: 'secret',
    );
    final String? stored = await fixture.store.read();
    expect(stored, isNotNull);
    expect(stored, contains('refresh-1'));

    await fixture.client.fetchDashboard(FilterContext.initial(DateTime.utc(2026, 3, 31)));
    final FakeCall dashboard = fixture.transport.calls.last;
    expect(dashboard.headers['Authorization'], 'Bearer token-1');
    expect(dashboard.headers.containsKey('Cookie'), isFalse);
    expect(dashboard.headers.containsKey('Origin'), isFalse);
    expect(dashboard.query['include_draft'], 'false');
    expect(dashboard.query['from'], '2026-01-01');
    expect(dashboard.query['to'], '2026-03-31');
  });

  test('a 401 refreshes once and retries the read exactly once', () async {
    int refreshCount = 0;
    int dashboardCount = 0;
    final ClientFixture fixture = buildClient((FakeCall call) {
      if (call.path == '/api/v1/auth/login') {
        return jsonOk(loginPayload('token-1'), cookies: <Cookie>[authCookie('refresh-1')]);
      }
      if (call.path == '/api/v1/auth/refresh') {
        refreshCount += 1;
        return jsonOk(loginPayload('token-2'), cookies: <Cookie>[authCookie('refresh-2')]);
      }
      dashboardCount += 1;
      if (call.headers['Authorization'] == 'Bearer token-1') {
        return errorJson(401, 'Invalid or expired access token');
      }
      return jsonOk(dashboardPayload());
    });

    await fixture.client.logIn(
      organization: 'pilot-demo',
      email: 'manager@wellsenseiq.example',
      password: 'secret',
    );
    final dashboard = await fixture.client.fetchDashboard(FilterContext.initial(DateTime.utc(2026, 3, 31)));
    expect(dashboard.kpis.wells, 3);
    expect(refreshCount, 1);
    expect(dashboardCount, 2);
  });

  test('parallel 401s produce a single refresh (one renewal in flight)', () async {
    int refreshCount = 0;
    final ClientFixture fixture = buildClient((FakeCall call) {
      if (call.path == '/api/v1/auth/login') {
        return jsonOk(loginPayload('token-1'), cookies: <Cookie>[authCookie('refresh-1')]);
      }
      if (call.path == '/api/v1/auth/refresh') {
        refreshCount += 1;
        return jsonOk(loginPayload('token-2'), cookies: <Cookie>[authCookie('refresh-3')]);
      }
      if (call.headers['Authorization'] == 'Bearer token-1') {
        return errorJson(401, 'Invalid or expired access token');
      }
      return jsonOk(dashboardPayload());
    });

    await fixture.client.logIn(
      organization: 'pilot-demo',
      email: 'manager@wellsenseiq.example',
      password: 'secret',
    );
    final FilterContext filters = FilterContext.initial(DateTime.utc(2026, 3, 31));
    await Future.wait(<Future<Object>>[
      fixture.client.fetchDashboard(filters),
      fixture.client.fetchDashboard(filters),
    ]);
    expect(refreshCount, 1);
  });

  test('a refresh that times out ends the session instead of replaying the cookie', () async {
    final ClientFixture fixture = buildClient((FakeCall call) {
      if (call.path == '/api/v1/auth/login') {
        return jsonOk(loginPayload('token-1'), cookies: <Cookie>[authCookie('refresh-1')]);
      }
      if (call.path == '/api/v1/auth/refresh') {
        throw AppFailure.timeout();
      }
      return errorJson(401, 'Invalid or expired access token');
    });

    await fixture.client.logIn(
      organization: 'pilot-demo',
      email: 'manager@wellsenseiq.example',
      password: 'secret',
    );
    await expectLater(
      fixture.client.fetchDashboard(FilterContext.initial(DateTime.utc(2026, 3, 31))),
      throwsA(
        isA<AppFailure>()
            .having((AppFailure failure) => failure.kind, 'kind', FailureKind.unauthorized)
            .having((AppFailure failure) => failure.message, 'message',
                contains('could not be renewed safely')),
      ),
    );
    // The stored cookie is gone, so a cold start cannot replay a spent token.
    expect(await fixture.store.read(), isNull);
    expect(fixture.failures, isNotEmpty);
  });

  test('a rejected refresh reports a session that ended and clears the credential', () async {
    final ClientFixture fixture = buildClient((FakeCall call) {
      if (call.path == '/api/v1/auth/login') {
        return jsonOk(loginPayload('token-1'), cookies: <Cookie>[authCookie('refresh-1')]);
      }
      if (call.path == '/api/v1/auth/refresh') {
        return errorJson(401, 'Session expired. Sign in again.');
      }
      return errorJson(401, 'Invalid or expired access token');
    });

    await fixture.client.logIn(
      organization: 'pilot-demo',
      email: 'manager@wellsenseiq.example',
      password: 'secret',
    );
    await expectLater(
      fixture.client.fetchDashboard(FilterContext.initial(DateTime.utc(2026, 3, 31))),
      throwsA(isA<AppFailure>()),
    );
    expect(await fixture.store.read(), isNull);
    expect(fixture.failures.single.requiresSignIn, isTrue);
  });

  test('permission and tenant answers keep the server detail', () async {
    final ClientFixture forbidden = buildClient(
      (FakeCall call) => errorJson(403, 'Permission denied. This action needs afe:read.'),
    );
    await expectLater(
      forbidden.client.fetchDashboard(FilterContext.initial(DateTime.utc(2026, 3, 31))),
      throwsA(
        isA<AppFailure>()
            .having((AppFailure failure) => failure.kind, 'kind', FailureKind.forbidden)
            .having((AppFailure failure) => failure.message, 'message', contains('afe:read')),
      ),
    );

    final ClientFixture notFound = buildClient(
      (FakeCall call) => errorJson(404, 'Well not found in this workspace'),
    );
    await expectLater(
      notFound.client.fetchWellDetail(
        wellId: 'well-unknown',
        filters: FilterContext.initial(DateTime.utc(2026, 3, 31)),
      ),
      throwsA(
        isA<AppFailure>().having((AppFailure failure) => failure.kind, 'kind', FailureKind.notFound),
      ),
    );
  });

  test('a web page instead of JSON is reported, never parsed', () async {
    final ClientFixture fixture = buildClient(
      (FakeCall call) => const TransportResponse(statusCode: 200, body: '<!doctype html><html></html>'),
    );
    await expectLater(
      fixture.client.fetchDashboard(FilterContext.initial(DateTime.utc(2026, 3, 31))),
      throwsA(
        isA<AppFailure>().having((AppFailure failure) => failure.kind, 'kind', FailureKind.malformed),
      ),
    );
  });

  test('a redirect is refused so a session cannot leave the approved host', () async {
    final ClientFixture fixture = buildClient(
      (FakeCall call) => const TransportResponse(statusCode: 302, body: ''),
    );
    await expectLater(
      fixture.client.fetchDashboard(FilterContext.initial(DateTime.utc(2026, 3, 31))),
      throwsA(
        isA<AppFailure>()
            .having((AppFailure failure) => failure.kind, 'kind', FailureKind.malformed)
            .having((AppFailure failure) => failure.message, 'message', contains('redirect')),
      ),
    );
  });

  test('the read-only policy stops a write before any socket is opened', () async {
    final ClientFixture fixture = buildClient((FakeCall call) => jsonOk(<String, Object?>{}));
    // The guard is exercised through a request the client would never build; this
    // asserts the guarantee the transport relies on.
    await expectLater(
      fixture.client.fetchWellDetail(
        wellId: 'well-1/../daily-cost/entries',
        filters: FilterContext.initial(DateTime.utc(2026, 3, 31)),
      ),
      throwsA(
        isA<AppFailure>().having((AppFailure failure) => failure.kind, 'kind', FailureKind.blocked),
      ),
    );
    expect(fixture.transport.calls, isEmpty);
  });

  test('sign-out confirms revocation, and an offline sign-out says it did not', () async {
    final ClientFixture online = buildClient((FakeCall call) {
      if (call.path == '/api/v1/auth/login') {
        return jsonOk(loginPayload('token-1'), cookies: <Cookie>[authCookie('refresh-1')]);
      }
      return const TransportResponse(statusCode: 204, body: '');
    });
    await online.client.logIn(
      organization: 'pilot-demo',
      email: 'manager@wellsenseiq.example',
      password: 'secret',
    );
    final LogoutOutcome outcome = await online.client.logOut();
    expect(outcome.serverRevoked, isTrue);
    expect(await online.store.read(), isNull);

    final ClientFixture offline = buildClient((FakeCall call) {
      if (call.path == '/api/v1/auth/login') {
        return jsonOk(loginPayload('token-1'), cookies: <Cookie>[authCookie('refresh-1')]);
      }
      throw AppFailure.offline();
    });
    await offline.client.logIn(
      organization: 'pilot-demo',
      email: 'manager@wellsenseiq.example',
      password: 'secret',
    );
    final LogoutOutcome offlineOutcome = await offline.client.logOut();
    expect(offlineOutcome.serverRevoked, isFalse);
    expect(offlineOutcome.message, contains('offline'));
    expect(await offline.store.read(), isNull);
  });

  test('a stored cookie is restored on a cold start and used for the refresh', () async {
    final MemoryCredentialStore store = MemoryCredentialStore();
    final AppConfig config = AppConfig.resolve(
      dataSourceValue: 'staging',
      originValue: 'https://staging.example.com',
      buildLabel: 'test',
    );
    final FakeTransport seedTransport = FakeTransport((FakeCall call) {
      if (call.path == '/api/v1/auth/login') {
        return jsonOk(loginPayload('token-1'), cookies: <Cookie>[authCookie('refresh-restored')]);
      }
      return jsonOk(mePayload());
    });
    final HttpApiClient seed = HttpApiClient(
      config: config,
      transport: seedTransport,
      credentialStore: store,
    );
    await seed.logIn(
      organization: 'pilot-demo',
      email: 'manager@wellsenseiq.example',
      password: 'secret',
    );

    final FakeTransport coldTransport = FakeTransport((FakeCall call) {
      if (call.path == '/api/v1/auth/refresh') {
        expect(call.headers['Cookie'], contains('refresh-restored'));
        return jsonOk(loginPayload('token-cold'), cookies: <Cookie>[authCookie('refresh-next')]);
      }
      return jsonOk(mePayload());
    });
    final HttpApiClient cold = HttpApiClient(
      config: config,
      transport: coldTransport,
      credentialStore: store,
    );
    expect(await cold.hasStoredCredential(), isTrue);
    final ApiSession session = await cold.renewSession();
    expect(session.accessToken, 'token-cold');
  });
}
