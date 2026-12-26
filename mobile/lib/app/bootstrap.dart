/// Composition root: the only place that decides fixture or staging.
library;

import '../core/auth/session_manager.dart';
import '../core/auth/session_user.dart';
import '../core/config/app_config.dart';
import '../core/errors/app_failure.dart';
import '../core/filters/filter_context.dart';
import '../core/filters/filter_scope.dart';
import '../core/http/api_client.dart';
import '../core/http/credential_store.dart';
import '../core/http/fixture_api.dart';
import '../core/http/http_api_client.dart';
import '../core/http/transport.dart';
import '../features/dashboard/data/dashboard_models.dart';
import 'app_scope.dart';
import 'pilot_settings.dart';

class PilotBootstrap {
  const PilotBootstrap._();

  /// Builds the dependency graph.
  ///
  /// * `fixture` needs no network and is labelled on screen;
  /// * `staging` requires a valid approved https origin and never falls back to
  ///   fixtures;
  /// * a broken configuration yields a client that fails every call with the
  ///   configuration problem, and the gate shows only that message.
  static Future<AppDependencies> boot({
    AppConfig? config,
    WellSenseApi? apiOverride,
    CredentialStore? credentialStore,
    PilotSettings? settings,
    DateTime Function()? clock,
  }) async {
    final resolved = config ?? AppConfig.fromEnvironment();
    final store = credentialStore ?? const PlatformCredentialStore();
    final WellSenseApi api;
    if (apiOverride != null) {
      api = apiOverride;
    } else if (!resolved.isUsable) {
      api = BlockedApi(resolved.problem ?? 'The build configuration is not usable.');
    } else if (resolved.isFixture) {
      api = FixtureApi(clock: clock);
    } else {
      api = HttpApiClient(
        config: resolved,
        transport: IoHttpTransport(timeout: resolved.requestTimeout),
        credentialStore: store,
        clock: clock,
      );
    }
    return AppDependencies(
      config: resolved,
      api: api,
      session: SessionManager(api: api, clock: clock),
      filters: FilterScope(clock: clock, initial: clock == null ? null : FilterContext.initial(clock())),
      settings: settings ?? PilotSettings(),
    );
  }
}

/// A client that refuses everything with the configuration problem, so a
/// misconfigured build can never quietly show synthetic or stale data.
class BlockedApi implements WellSenseApi {
  BlockedApi(this.reason);

  final String reason;

  AppFailure get _failure => AppFailure(FailureKind.blocked, reason);

  @override
  bool get isFixture => false;

  @override
  String get dataSourceLabel => 'Not configured';

  @override
  Future<ApiSession> logIn({
    required String organization,
    required String email,
    required String password,
  }) async =>
      throw _failure;

  @override
  Future<ApiSession> renewSession() async => throw _failure;

  @override
  Future<bool> hasStoredCredential() async => false;

  @override
  Future<SessionUser> fetchMe() async => throw _failure;

  @override
  Future<LogoutOutcome> logOut() async => throw _failure;

  @override
  Future<BusinessDashboard> fetchDashboard(FilterContext filters) async => throw _failure;

  @override
  Future<DashboardWellDetail> fetchWellDetail({
    required String wellId,
    required FilterContext filters,
  }) async =>
      throw _failure;

  @override
  Future<void> discardSession() async {}

  @override
  set onSessionExpiredCallback(void Function(AppFailure failure)? handler) {}

  @override
  void dispose() {}
}
