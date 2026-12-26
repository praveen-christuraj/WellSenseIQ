/// Build-time configuration and the approved-origin policy.
///
/// Selection rules (docs/mobile/ARENA-PILOT-PROMPT.md §3):
/// * Fixture mode is chosen **only** by an explicit
///   `--dart-define=WELLSENSEIQ_DATA_SOURCE=fixture`.
/// * Any other value means staging, which then requires a valid approved HTTPS
///   origin. A broken staging configuration produces a blocking configuration
///   screen; the app never falls back to synthetic fixtures.
/// * Production is not an option in this pilot build.
library;

/// Where the pilot reads its data from. There is no "auto" and no fallback.
enum DataSource {
  fixture,
  staging;

  String get label {
    switch (this) {
      case DataSource.fixture:
        return 'Synthetic pilot fixture';
      case DataSource.staging:
        return 'Approved staging API';
    }
  }
}

/// Immutable, validated application configuration.
class AppConfig {
  const AppConfig({
    required this.dataSource,
    required this.apiOrigin,
    required this.problem,
    required this.buildLabel,
    this.requestTimeout = const Duration(seconds: 25),
    this.refreshTimeout = const Duration(seconds: 20),
  });

  static const String dataSourceDefine = 'WELLSENSEIQ_DATA_SOURCE';
  static const String apiOriginDefine = 'WELLSENSEIQ_API_ORIGIN';
  static const String buildLabelDefine = 'WELLSENSEIQ_BUILD_LABEL';

  /// Identifier stamped on every synthetic payload and on screen.
  static const String fixtureId = 'PILOT-FIXTURE-001';

  static const String appTitle = 'WellSenseIQ Mobile';
  static const String pilotStage = 'Pilot stages A\u2013C \u00b7 read-only';

  final DataSource dataSource;

  /// Null in fixture mode, or when the configured origin failed validation.
  final Uri? apiOrigin;

  /// Non-null when the configuration cannot be used; the app then shows only
  /// this message and a Sign-out/close action.
  final String? problem;

  final String buildLabel;
  final Duration requestTimeout;
  final Duration refreshTimeout;

  bool get isFixture => dataSource == DataSource.fixture;
  bool get isUsable => problem == null;

  String get dataSourceLabel => dataSource.label;

  /// The only origin the HTTP client may talk to. Also the redirect allowlist:
  /// a redirect anywhere else is treated as a malformed response.
  String get originText => apiOrigin == null
      ? ''
      : '${apiOrigin!.scheme}://${apiOrigin!.host}${apiOrigin!.hasPort ? ':${apiOrigin!.port}' : ''}';

  factory AppConfig.fromEnvironment() => AppConfig.resolve(
        dataSourceValue: const String.fromEnvironment(dataSourceDefine, defaultValue: 'fixture'),
        originValue: const String.fromEnvironment(apiOriginDefine, defaultValue: ''),
        buildLabel: const String.fromEnvironment(buildLabelDefine, defaultValue: 'pilot-dev'),
      );

  /// Pure resolver so the rules can be unit-tested without dart-define.
  factory AppConfig.resolve({
    required String dataSourceValue,
    required String originValue,
    required String buildLabel,
  }) {
    final sourceText = dataSourceValue.trim().toLowerCase();
    if (sourceText.isEmpty || sourceText == 'fixture') {
      return AppConfig(
        dataSource: DataSource.fixture,
        apiOrigin: null,
        problem: null,
        buildLabel: buildLabel,
      );
    }
    if (sourceText != 'staging') {
      return AppConfig(
        dataSource: DataSource.staging,
        apiOrigin: null,
        problem: 'Unknown data source "$dataSourceValue". Use "fixture" or "staging". '
            'The pilot will not guess and will not read synthetic data instead.',
        buildLabel: buildLabel,
      );
    }
    final originProblem = validateOrigin(originValue);
    if (originProblem != null) {
      return AppConfig(
        dataSource: DataSource.staging,
        apiOrigin: null,
        problem: originProblem,
        buildLabel: buildLabel,
      );
    }
    return AppConfig(
      dataSource: DataSource.staging,
      apiOrigin: parseOrigin(originValue),
      problem: null,
      buildLabel: buildLabel,
    );
  }

  static Uri? parseOrigin(String value) {
    final uri = Uri.tryParse(value.trim());
    if (uri == null || !uri.hasAuthority) {
      return null;
    }
    return Uri(scheme: uri.scheme, host: uri.host, port: uri.hasPort ? uri.port : null);
  }

  /// Returns null when [value] is an acceptable approved API origin, otherwise
  /// the reason it is refused.
  static String? validateOrigin(String value) {
    final text = value.trim();
    if (text.isEmpty) {
      return '$apiOriginDefine is required when $dataSourceDefine=staging. '
          'No production origin is offered by this pilot build.';
    }
    final uri = Uri.tryParse(text);
    if (uri == null || uri.host.isEmpty) {
      return '$apiOriginDefine is not a valid URL: "$text".';
    }
    if (uri.scheme.toLowerCase() != 'https') {
      return 'Only an approved https origin is accepted. Received scheme "${uri.scheme}".';
    }
    if (uri.userInfo.isNotEmpty) {
      return 'Credentials must never be placed in the API origin.';
    }
    final path = uri.path;
    if (path.isNotEmpty && path != '/') {
      return 'Give the origin only, without a path: "https://host.example.com".';
    }
    if (uri.hasQuery || uri.hasFragment) {
      return 'Give the origin only, without a query or fragment.';
    }
    final host = uri.host.toLowerCase();
    if (host == 'localhost' || host == '127.0.0.1' || host == '::1' || host.endsWith('.localhost')) {
      return 'A loopback origin cannot be approved for a mobile pilot build.';
    }
    if (_looksLikeIpAddress(host)) {
      return 'Use the approved host name rather than the raw address "$host": the API '
          'validates its Host header against the approved deployment names.';
    }
    return null;
  }

  static bool _looksLikeIpAddress(String host) {
    final ipv4 = RegExp(r'^\d{1,3}(\.\d{1,3}){3}$');
    return ipv4.hasMatch(host) || host.contains(':');
  }
}
