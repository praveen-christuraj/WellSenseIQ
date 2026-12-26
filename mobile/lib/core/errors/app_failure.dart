/// One typed failure vocabulary for the whole app.
///
/// Every screen renders these consistently and never invents a message: a
/// restricted value is shown as restricted, an unreachable API as offline, and a
/// server refusal with the server's own detail text (docs/mobile/README.md §03).
library;

enum FailureKind {
  /// 401 — no valid access token and the refresh cookie could not be renewed.
  unauthorized,

  /// 403 — authenticated, but the capability or the record is not permitted.
  forbidden,

  /// 404 — not in this workspace (the API answers 404 across tenants).
  notFound,

  /// The request never reached the server.
  offline,

  /// The request reached the server but no complete answer arrived.
  timeout,

  /// 5xx or an unknown status.
  server,

  /// A response body that is not the contract (HTML, truncated, wrong shape).
  malformed,

  /// 429 — the API's own attempt throttle.
  throttled,

  /// 409 — the server refused a conflicting state (a filter, not a write).
  conflict,

  /// The pilot's own read-only policy blocked the request before it was sent.
  blocked,

  /// Anything else.
  unknown,
}

class AppFailure implements Exception {
  const AppFailure(this.kind, this.message, {this.statusCode, this.serverDetail});

  final FailureKind kind;
  final String message;
  final int? statusCode;
  final String? serverDetail;

  factory AppFailure.unauthorized([String? detail]) => AppFailure(
        FailureKind.unauthorized,
        detail == null || detail.isEmpty ? 'Your session has ended. Sign in again.' : detail,
      );

  factory AppFailure.offline() => const AppFailure(
        FailureKind.offline,
        'No connection to the WellSenseIQ API. The figures on this screen are not current.',
      );

  factory AppFailure.timeout() => const AppFailure(
        FailureKind.timeout,
        'The API did not answer in time. Try again.',
      );

  factory AppFailure.malformed([String? detail]) => AppFailure(
        FailureKind.malformed,
        detail == null || detail.isEmpty
            ? 'The API answered with something this app cannot read. Nothing was guessed.'
            : detail,
      );

  /// Maps an HTTP status to the pilot's vocabulary, keeping the server's detail
  /// text (the API names the capability a user must request).
  factory AppFailure.fromStatus(int statusCode, {String? detail}) {
    final text = (detail ?? '').trim();
    switch (statusCode) {
      case 400:
        return AppFailure(FailureKind.malformed, text.isEmpty ? 'The API rejected the request.' : text,
            statusCode: statusCode, serverDetail: text);
      case 401:
        return AppFailure(
          FailureKind.unauthorized,
          text.isEmpty ? 'Your session has ended. Sign in again.' : text,
          statusCode: statusCode,
          serverDetail: text,
        );
      case 403:
        return AppFailure(
          FailureKind.forbidden,
          text.isEmpty
              ? 'This account may not read that part of the workspace.'
              : text,
          statusCode: statusCode,
          serverDetail: text,
        );
      case 404:
        return AppFailure(
          FailureKind.notFound,
          text.isEmpty ? 'Not found in this workspace.' : text,
          statusCode: statusCode,
          serverDetail: text,
        );
      case 409:
        return AppFailure(FailureKind.conflict, text.isEmpty ? 'The API reported a conflict.' : text,
            statusCode: statusCode, serverDetail: text);
      case 422:
        return AppFailure(
          FailureKind.malformed,
          text.isEmpty ? 'The API refused these filters (422).' : text,
          statusCode: statusCode,
          serverDetail: text,
        );
      case 429:
        return AppFailure(
          FailureKind.throttled,
          text.isEmpty ? 'Too many attempts. Wait a moment and try again.' : text,
          statusCode: statusCode,
          serverDetail: text,
        );
      default:
        if (statusCode >= 500) {
          return AppFailure(
            FailureKind.server,
            text.isEmpty
                ? 'The API reported a server error ($statusCode). Nothing was changed.'
                : text,
            statusCode: statusCode,
            serverDetail: text,
          );
        }
        return AppFailure(
          FailureKind.server,
          text.isEmpty ? 'Unexpected response ($statusCode).' : text,
          statusCode: statusCode,
          serverDetail: text,
        );
    }
  }

  bool get retryable =>
      kind == FailureKind.offline ||
      kind == FailureKind.timeout ||
      kind == FailureKind.server ||
      kind == FailureKind.unknown;

  bool get requiresSignIn => kind == FailureKind.unauthorized;

  /// True when the failure means "this account may not read this", so a screen
  /// shows a restriction explanation instead of an error.
  bool get isRestriction =>
      kind == FailureKind.forbidden || kind == FailureKind.unauthorized || kind == FailureKind.blocked;

  String get title {
    switch (kind) {
      case FailureKind.unauthorized:
        return 'Session ended';
      case FailureKind.forbidden:
        return 'Not permitted';
      case FailureKind.notFound:
        return 'Not found';
      case FailureKind.offline:
        return 'Offline';
      case FailureKind.timeout:
        return 'Timed out';
      case FailureKind.server:
        return 'Server error';
      case FailureKind.malformed:
        return 'Unreadable response';
      case FailureKind.throttled:
        return 'Too many attempts';
      case FailureKind.conflict:
        return 'Conflicting state';
      case FailureKind.blocked:
        return 'Blocked by pilot policy';
      case FailureKind.unknown:
        return 'Something went wrong';
    }
  }

  @override
  String toString() => 'AppFailure(${kind.name}, status: $statusCode, message: $message)';
}
