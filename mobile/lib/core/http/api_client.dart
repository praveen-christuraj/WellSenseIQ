/// The API surface the pilot is allowed to use, and the session value types.
///
/// Two implementations exist: [HttpApiClient] for an approved staging origin and
/// `FixtureApi` for the synthetic pilot. Screens depend on this interface only,
/// so no widget knows whether it is looking at a live workspace or a fixture.
library;

import '../../features/dashboard/data/dashboard_models.dart';
import '../auth/session_user.dart';
import '../errors/app_failure.dart';
import '../filters/filter_context.dart';
import '../json/json_read.dart';

/// The session facts `/auth/login` and `/auth/refresh` return.
class ApiSession {
  const ApiSession({
    required this.accessToken,
    required this.expiresInSeconds,
    this.mustChangePassword = false,
    this.passwordExpired = false,
    this.passwordDaysRemaining,
  });

  final String accessToken;
  final int expiresInSeconds;
  final bool mustChangePassword;
  final bool passwordExpired;
  final int? passwordDaysRemaining;

  factory ApiSession.fromJson(JsonMap json) => ApiSession(
        accessToken: readString(json, 'access_token'),
        expiresInSeconds: readInt(json, 'expires_in') ?? 0,
        mustChangePassword: readBool(json, 'must_change_password'),
        passwordExpired: readBool(json, 'password_expired'),
        passwordDaysRemaining: readInt(json, 'password_days_remaining'),
      );
}

/// What actually happened to the server-side session on sign-out.
class LogoutOutcome {
  const LogoutOutcome({required this.serverRevoked, this.message = ''});

  /// False when revocation could not be confirmed — the UI must say so rather
  /// than implying the server session has ended (docs/mobile/README.md §02).
  final bool serverRevoked;
  final String message;
}

abstract class WellSenseApi {
  /// Human label for the data source, shown in the app bar and on every
  /// synthetic screen.
  String get dataSourceLabel;

  bool get isFixture;

  Future<ApiSession> logIn({
    required String organization,
    required String email,
    required String password,
  });

  /// Rotates the refresh cookie and returns a new access token.
  Future<ApiSession> renewSession();

  /// True when a refresh credential is stored, so a cold start can try a silent
  /// renewal instead of prompting unnecessarily.
  Future<bool> hasStoredCredential();

  Future<SessionUser> fetchMe();

  Future<LogoutOutcome> logOut();

  Future<BusinessDashboard> fetchDashboard(FilterContext filters);

  Future<DashboardWellDetail> fetchWellDetail({
    required String wellId,
    required FilterContext filters,
  });

  /// Clears any stored credential without contacting the server (used when the
  /// API reports the session as unusable).
  Future<void> discardSession();

  /// Installed by the session manager so an unrecoverable session returns the
  /// app to sign-in with the server's own explanation.
  set onSessionExpiredCallback(void Function(AppFailure failure)? handler);

  void dispose();
}
