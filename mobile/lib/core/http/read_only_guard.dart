/// The pilot's read-only request policy, enforced in the client as a second
/// line of defence.
///
/// **This is not the security boundary.** A bearer token carries whatever
/// authority the account has (docs/mobile/README.md §02), so the server must
/// prove the boundary. This allowlist exists so the app physically cannot send
/// a business write, an approval, an export-audit or an AI action even if a
/// future screen is wired incorrectly. Unknown routes and every method other
/// than GET are denied.
library;

import '../errors/app_failure.dart';
import 'api_request.dart';

class ReadOnlyGuard {
  const ReadOnlyGuard();

  /// Exact GET routes the pilot uses (stages A–C only).
  static const Set<String> allowedExactGets = <String>{
    '/api/v1/auth/me',
    '/api/v1/dashboard/business',
  };

  /// Prefixes for GET routes whose last segment is a record identifier.
  static const List<String> allowedGetPrefixes = <String>[
    '/api/v1/dashboard/business/wells/',
  ];

  /// The only POST routes: session establishment and the current-device logout.
  static const Set<String> allowedPosts = <String>{
    '/api/v1/auth/login',
    '/api/v1/auth/refresh',
    '/api/v1/auth/logout',
  };

  bool isAllowed(ApiRequest request) {
    final path = request.path;
    if (!path.startsWith('/api/v1/')) {
      return false;
    }
    if (path.contains('..') || path.contains('//')) {
      return false;
    }
    switch (request.method) {
      case ApiMethod.post:
        return allowedPosts.contains(path) && (request.body == null || path == '/api/v1/auth/login');
      case ApiMethod.get:
        if (allowedExactGets.contains(path)) {
          return request.body == null;
        }
        for (final prefix in allowedGetPrefixes) {
          if (path.startsWith(prefix) && path.length > prefix.length) {
            final identifier = path.substring(prefix.length);
            // A single path segment, no nested route and no traversal.
            return request.body == null && !identifier.contains('/');
          }
        }
        return false;
    }
  }

  /// Fails closed with a message that names the route, so a mistake is visible
  /// in development instead of silently working.
  void check(ApiRequest request) {
    if (isAllowed(request)) {
      return;
    }
    throw AppFailure(
      FailureKind.blocked,
      'This pilot build is read-only. It may not call ${request.method.httpName} ${request.path}. '
      'Business changes, approvals, exports and AI actions remain in the web application.',
    );
  }
}
