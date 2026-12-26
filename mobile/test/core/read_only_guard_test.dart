import 'package:flutter_test/flutter_test.dart';
import 'package:wellsenseiq_mobile/core/errors/app_failure.dart';
import 'package:wellsenseiq_mobile/core/http/api_request.dart';
import 'package:wellsenseiq_mobile/core/http/read_only_guard.dart';

void main() {
  const ReadOnlyGuard guard = ReadOnlyGuard();

  group('permitted reads', () {
    test('the three pilot reads are allowed', () {
      expect(guard.isAllowed(const ApiRequest(ApiMethod.get, '/api/v1/auth/me')), isTrue);
      expect(guard.isAllowed(const ApiRequest(ApiMethod.get, '/api/v1/dashboard/business')), isTrue);
      expect(
        guard.isAllowed(
          const ApiRequest(ApiMethod.get, '/api/v1/dashboard/business/wells/well-alpha-1'),
        ),
        isTrue,
      );
    });

    test('the session operations are the only permitted posts', () {
      expect(guard.isAllowed(const ApiRequest(ApiMethod.post, '/api/v1/auth/login')), isTrue);
      expect(guard.isAllowed(const ApiRequest(ApiMethod.post, '/api/v1/auth/refresh')), isTrue);
      expect(guard.isAllowed(const ApiRequest(ApiMethod.post, '/api/v1/auth/logout')), isTrue);
    });
  });

  group('refused operations', () {
    test('any business write is refused', () {
      for (final String path in <String>[
        '/api/v1/daily-cost/entries',
        '/api/v1/afe/estimate',
        '/api/v1/ops-report/submit',
        '/api/v1/report-builder/my-reports/abc/run',
        '/api/v1/assistant/ask',
        '/api/v1/dashboard/business/export-audit',
        '/api/v1/auth/change-password',
        '/api/v1/auth/logout-all',
      ]) {
        expect(guard.isAllowed(ApiRequest(ApiMethod.post, path)), isFalse, reason: path);
      }
    });

    test('reads outside the pilot allowlist are refused even though they are GETs', () {
      for (final String path in <String>[
        '/api/v1/daily-cost/entries',
        '/api/v1/operations/dashboard',
        '/api/v1/report-builder/my-reports',
        '/api/v1/rig-well/wells',
        '/api/v1/security/overview',
        '/api/v1/dashboard/business/',
        '/api/v1/dashboard/business/wells/well-1/costs',
        '/api/v1/dashboard/business/../daily-cost/entries',
        '/api/v1/dashboard/business//wells/x',
        '/',
        '/api/v1/',
      ]) {
        expect(guard.isAllowed(ApiRequest(ApiMethod.get, path)), isFalse, reason: path);
      }
    });

    test('the refusal is a typed failure that names the route', () {
      expect(
        () => guard.check(const ApiRequest(ApiMethod.post, '/api/v1/daily-cost/entries')),
        throwsA(
          isA<AppFailure>()
              .having((AppFailure failure) => failure.kind, 'kind', FailureKind.blocked)
              .having((AppFailure failure) => failure.message, 'message',
                  contains('read-only')),
        ),
      );
    });
  });
}
