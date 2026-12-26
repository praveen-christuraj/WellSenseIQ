/// Live contract check against an approved origin. It is skipped unless the
/// build is configured with credentials, because it must never run with the
/// synthetic fixture and must never be pointed at production by accident:
///
/// ```sh
/// flutter test integration_test/api_contract_test.dart \
///   --dart-define=WELLSENSEIQ_DATA_SOURCE=staging \
///   --dart-define=WELLSENSEIQ_API_ORIGIN=https://staging.example.com \
///   --dart-define=WELLSENSEIQ_ORG=pilot-demo \
///   --dart-define=WELLSENSEIQ_EMAIL=reviewer@example.com \
///   --dart-define=WELLSENSEIQ_PASSWORD='***'
/// ```
///
/// It asserts the response contract the screens depend on, in the same words the
/// web client uses, and proves the client refuses a business write.
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:wellsenseiq_mobile/core/errors/app_failure.dart';
import 'package:wellsenseiq_mobile/core/filters/filter_context.dart';
import 'package:wellsenseiq_mobile/core/http/api_client.dart';
import 'package:wellsenseiq_mobile/core/http/api_request.dart';
import 'package:wellsenseiq_mobile/core/http/credential_store.dart';
import 'package:wellsenseiq_mobile/core/http/http_api_client.dart';
import 'package:wellsenseiq_mobile/core/http/read_only_guard.dart';
import 'package:wellsenseiq_mobile/core/http/transport.dart';
import 'package:wellsenseiq_mobile/core/config/app_config.dart';
import 'package:wellsenseiq_mobile/features/dashboard/data/dashboard_models.dart';

const String org = String.fromEnvironment('WELLSENSEIQ_ORG');
const String email = String.fromEnvironment('WELLSENSEIQ_EMAIL');
const String password = String.fromEnvironment('WELLSENSEIQ_PASSWORD');

bool get configured =>
    org.isNotEmpty && email.isNotEmpty && password.isNotEmpty && AppConfig.fromEnvironment().isUsable;

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('the live response contract matches what the screens read',
      (WidgetTester tester) async {
    final AppConfig config = AppConfig.fromEnvironment();
    if (!configured || config.isFixture) {
      markTestSkipped('Set WELLSENSEIQ_ORG, WELLSENSEIQ_EMAIL and WELLSENSEIQ_PASSWORD for a '
          'staging origin to run the live contract check.');
      return;
    }

    final HttpApiClient api = HttpApiClient(
      config: config,
      transport: IoHttpTransport(timeout: config.requestTimeout),
      credentialStore: MemoryCredentialStore(),
    );
    addTearDown(api.dispose);

    final ApiSession session = await api.logIn(
      organization: org,
      email: email,
      password: password,
    );
    expect(session.accessToken, isNotEmpty);

    final user = await api.fetchMe();
    expect(user.permissionKeys, isNotEmpty);
    expect(user.organizationSlug, isNotEmpty);

    final FilterContext filters = FilterContext.initial(DateTime.now());
    final BusinessDashboard dashboard = await api.fetchDashboard(filters);
    expect(dashboard.generatedAt, isNotEmpty);
    expect(dashboard.includeDraft, isFalse, reason: 'the pilot always sends include_draft=false');
    expect(dashboard.filters.currencies, isNotEmpty);
    // Money arrives as a string with three decimals, exactly as the web renders it.
    if (dashboard.kpis.actualAmount != null) {
      expect(dashboard.kpis.actualAmount, matches(RegExp(r'^-?\d+\.\d{3}$')));
    }
    if (dashboard.wells.isNotEmpty) {
      final DashboardWellRow well = dashboard.wells.first;
      final DashboardWellDetail detail = await api.fetchWellDetail(
        wellId: well.wellId,
        filters: filters,
      );
      expect(detail.well.wellId, well.wellId);
      expect(detail.afes, isNotNull);
    }

    // The client refuses every business write before a socket is opened, which is
    // the second line of defence; the server remains the boundary.
    expect(
      () => const ReadOnlyGuard().check(
        const ApiRequest(ApiMethod.post, '/api/v1/daily-cost/entries'),
      ),
      throwsA(isA<AppFailure>()
          .having((AppFailure failure) => failure.kind, 'kind', FailureKind.blocked)),
    );
  });
}
