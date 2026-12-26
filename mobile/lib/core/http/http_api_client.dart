/// The approved-origin API client.
///
/// Responsibilities, in order of importance:
/// 1. send only routes the read-only policy allows ([ReadOnlyGuard]);
/// 2. keep the access token in memory and the refresh cookie encrypted at rest;
/// 3. serialise refresh so parallel 401s produce **one** renewal, and retry an
///    eligible read once;
/// 4. fail closed: an ambiguous refresh (timeout, interruption) ends the session
///    instead of replaying a spent token, because the server revokes every
///    session when a rotated cookie is replayed.
library;

import 'dart:convert';

import '../../features/dashboard/data/dashboard_models.dart';
import '../auth/session_user.dart';
import '../config/app_config.dart';
import '../errors/app_failure.dart';
import '../filters/filter_context.dart';
import '../json/json_read.dart';
import 'api_client.dart';
import 'api_request.dart';
import 'cookie_jar.dart';
import 'credential_store.dart';
import 'read_only_guard.dart';
import 'transport.dart';

class HttpApiClient implements WellSenseApi {
  HttpApiClient({
    required AppConfig config,
    required HttpTransport transport,
    required CredentialStore credentialStore,
    ReadOnlyGuard guard = const ReadOnlyGuard(),
    DateTime Function()? clock,
  })  : _config = config,
        _transport = transport,
        _store = credentialStore,
        _guard = guard,
        _clock = clock ?? DateTime.now,
        _jar = CookieJar(clock: clock ?? DateTime.now);

  final AppConfig _config;
  final HttpTransport _transport;
  final CredentialStore _store;
  final ReadOnlyGuard _guard;
  final DateTime Function() _clock;
  final CookieJar _jar;

  /// Called when the session can no longer be used, so the session gate can
  /// show the sign-in screen with an explanation.
  @override
  void Function(AppFailure failure)? onSessionExpiredCallback;

  String? _accessToken;
  Future<ApiSession>? _refreshInFlight;
  bool _jarLoaded = false;

  @override
  bool get isFixture => false;

  @override
  String get dataSourceLabel => '${_config.dataSourceLabel} \u00b7 ${_config.originText}';

  // ---------------------------------------------------------------- lifecycle

  Future<void> _ensureJarLoaded() async {
    if (_jarLoaded) {
      return;
    }
    _jarLoaded = true;
    final payload = await _store.read();
    if (payload == null || payload.isEmpty) {
      return;
    }
    try {
      final decoded = jsonDecode(payload);
      _jar.restore(CookieJar.fromJson(decoded, clock: _clock).cookies);
    } on FormatException {
      await _store.clear();
    }
  }

  @override
  Future<bool> hasStoredCredential() async {
    await _ensureJarLoaded();
    return !_jar.isEmpty;
  }

  @override
  void dispose() => _transport.close();

  @override
  Future<void> discardSession() => _clearCredentials();

  Future<void> _clearCredentials() async {
    _accessToken = null;
    _jar.clear();
    try {
      await _store.clear();
    } catch (_) {
      // Nothing further can be done locally; the token is already gone.
    }
  }

  // ------------------------------------------------------------------- session

  @override
  Future<ApiSession> logIn({
    required String organization,
    required String email,
    required String password,
  }) async {
    await _ensureJarLoaded();
    final body = <String, Object?>{
      'organization': organization.trim(),
      'email': email.trim(),
      'password': password,
    };
    final response = await _send(
      ApiRequest(ApiMethod.post, '/api/v1/auth/login', body: body),
      bearer: _accessToken,
    );
    if (!response.isSuccess) {
      throw _failureFor(response);
    }
    final session = _acceptSession(_decode(response, '/api/v1/auth/login'));
    return session;
  }

  @override
  Future<ApiSession> renewSession() async {
    await _ensureJarLoaded();
    return _refreshOnce();
  }

  @override
  Future<SessionUser> fetchMe() async {
    final response = await _authorised(const ApiRequest(ApiMethod.get, '/api/v1/auth/me'));
    if (!response.isSuccess) {
      throw _failureFor(response);
    }
    return SessionUser.fromJson(_decode(response, '/api/v1/auth/me'));
  }

  @override
  Future<LogoutOutcome> logOut() async {
    await _ensureJarLoaded();
    var revoked = false;
    var message = '';
    if (!_jar.isEmpty) {
      try {
        final response = await _send(const ApiRequest(ApiMethod.post, '/api/v1/auth/logout'));
        revoked = response.isSuccess || response.statusCode == 401;
        if (!revoked) {
          message = 'The server did not confirm revocation (HTTP ${response.statusCode}).';
        }
      } on AppFailure catch (failure) {
        message = failure.kind == FailureKind.offline
            ? 'Signed out on this device only. The app is offline, so the server-side '
                'session could not be revoked and may stay active until it expires.'
            : 'Signed out on this device. The server did not confirm revocation: ${failure.message}';
      }
    } else {
      revoked = true;
    }
    await _clearCredentials();
    return LogoutOutcome(serverRevoked: revoked, message: message);
  }

  // --------------------------------------------------------------------- reads

  @override
  Future<BusinessDashboard> fetchDashboard(FilterContext filters) async {
    final response = await _authorised(
      ApiRequest(
        ApiMethod.get,
        '/api/v1/dashboard/business',
        query: filters.toDashboardQuery(),
      ),
    );
    if (!response.isSuccess) {
      throw _failureFor(response);
    }
    return BusinessDashboard.fromJson(_decode(response, '/api/v1/dashboard/business'));
  }

  @override
  Future<DashboardWellDetail> fetchWellDetail({
    required String wellId,
    required FilterContext filters,
  }) async {
    if (wellId.trim().isEmpty) {
      throw const AppFailure(FailureKind.malformed, 'A well identifier is required.');
    }
    final response = await _authorised(
      ApiRequest(
        ApiMethod.get,
        '/api/v1/dashboard/business/wells/${Uri.encodeComponent(wellId.trim())}',
        query: filters.toWellDetailQuery(),
      ),
    );
    if (!response.isSuccess) {
      throw _failureFor(response);
    }
    return DashboardWellDetail.fromJson(
      _decode(response, '/api/v1/dashboard/business/wells/{well_id}'),
    );
  }

  // ------------------------------------------------------------------ plumbing

  Future<TransportResponse> _authorised(ApiRequest request) async {
    await _ensureJarLoaded();
    var response = await _send(request, bearer: _accessToken);
    if (response.statusCode != 401) {
      return response;
    }
    // One renewal, then exactly one retry, and only for reads.
    if (request.method != ApiMethod.get) {
      return response;
    }
    try {
      await _refreshOnce();
    } on AppFailure catch (failure) {
      _accessToken = null;
      onSessionExpiredCallback?.call(failure);
      rethrow;
    }
    response = await _send(request, bearer: _accessToken);
    if (response.statusCode == 401) {
      await _clearCredentials();
      final failure = AppFailure.unauthorized('Your session has ended. Sign in again.');
      onSessionExpiredCallback?.call(failure);
      throw failure;
    }
    return response;
  }

  Future<ApiSession> _refreshOnce() {
    final inFlight = _refreshInFlight;
    if (inFlight != null) {
      return inFlight;
    }
    final future = _performRefresh();
    _refreshInFlight = future;
    return future.whenComplete(() {
      if (identical(_refreshInFlight, future)) {
        _refreshInFlight = null;
      }
    });
  }

  Future<ApiSession> _performRefresh() async {
    final TransportResponse response;
    try {
      response = await _send(const ApiRequest(ApiMethod.post, '/api/v1/auth/refresh'));
    } on AppFailure catch (failure) {
      if (failure.kind == FailureKind.timeout ||
          failure.kind == FailureKind.offline ||
          failure.kind == FailureKind.unknown) {
        // Ambiguous outcome: the server may already have rotated the cookie held
        // here. Replaying a spent token makes the API revoke every session, so
        // end this one and ask for a fresh sign-in.
        await _clearCredentials();
        throw AppFailure(
          FailureKind.unauthorized,
          '${failure.message} The session could not be renewed safely, so sign in again.',
        );
      }
      rethrow;
    }
    if (response.statusCode == 401 || response.statusCode == 403) {
      await _clearCredentials();
      throw AppFailure.unauthorized('Your session has ended. Sign in again.');
    }
    if (!response.isSuccess) {
      throw _failureFor(response);
    }
    return _acceptSession(_decode(response, '/api/v1/auth/refresh'));
  }

  ApiSession _acceptSession(JsonMap json) {
    final token = readString(json, 'access_token');
    if (token.isEmpty) {
      throw AppFailure.malformed('The API did not return an access token.');
    }
    _accessToken = token;
    return ApiSession.fromJson(json);
  }

  Future<TransportResponse> _send(ApiRequest request, {String? bearer}) async {
    _guard.check(request);
    final origin = _config.apiOrigin;
    if (origin == null) {
      throw const AppFailure(
        FailureKind.blocked,
        'No approved API origin is configured in this build.',
      );
    }
    final uri = request.resolve(origin);
    final headers = <String, String>{
      if (bearer != null && bearer.isNotEmpty) 'Authorization': 'Bearer $bearer',
    };
    final cookieHeader = _jar.cookieHeaderFor(uri);
    if (cookieHeader != null) {
      headers['Cookie'] = cookieHeader;
    }
    final response = await _transport.send(
      uri: uri,
      method: request.method,
      headers: headers,
      jsonBody: request.body == null ? null : jsonEncode(request.body),
    );
    if (response.statusCode >= 300 && response.statusCode < 400) {
      throw const AppFailure(
        FailureKind.malformed,
        'The API tried to redirect this request. Redirects are refused so that a session '
        'can never be sent to another host.',
      );
    }
    await _absorbCookies(uri, response);
    return response;
  }

  Future<void> _absorbCookies(Uri uri, TransportResponse response) async {
    if (response.cookies.isEmpty) {
      return;
    }
    _jar.absorb(uri, response.cookies);
    try {
      // Persist before any waiting read is released, so a process interruption
      // after a rotation cannot resurrect the previous cookie.
      await _store.write(jsonEncode(_jar.toJson()));
    } catch (_) {
      // Storage failed. The in-memory cookie still serves this process; a cold
      // start will simply require a sign-in.
    }
  }

  JsonMap _decode(TransportResponse response, String path) {
    final text = response.body.trim();
    if (text.isEmpty) {
      throw AppFailure.malformed('The API returned an empty response for $path.');
    }
    if (text.startsWith('<')) {
      throw AppFailure.malformed(
        'The API returned a web page instead of data for $path. Check the approved origin '
        'and the network path.',
      );
    }
    final Object? decoded;
    try {
      decoded = jsonDecode(text);
    } on FormatException {
      throw AppFailure.malformed('The API response for $path is not valid JSON.');
    }
    final map = asJsonMap(decoded);
    if (map.isEmpty) {
      throw AppFailure.malformed('The API returned unexpected JSON for $path.');
    }
    return map;
  }

  AppFailure _failureFor(TransportResponse response) {
    var detail = '';
    final text = response.body.trim();
    if (text.isNotEmpty && !text.startsWith('<')) {
      try {
        final decoded = jsonDecode(text);
        if (decoded is Map) {
          final value = decoded['detail'];
          if (value is String) {
            detail = value;
          } else if (value != null) {
            detail = jsonEncode(value);
          }
        }
      } on FormatException {
        detail = '';
      }
    }
    return AppFailure.fromStatus(response.statusCode, detail: detail);
  }
}
