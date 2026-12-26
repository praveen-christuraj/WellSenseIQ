/// Owns identity, capabilities and the signed-in/signed-out state.
///
/// The HTTP client owns the token and the cookie; this class owns *who* is signed
/// in and *what they may read*. Screens listen to it and never read a token.
library;

import 'package:flutter/foundation.dart';

import '../errors/app_failure.dart';
import '../http/api_client.dart';
import 'session_user.dart';

enum SessionStatus {
  /// A cold start is checking whether a stored refresh credential can be used.
  restoring,

  /// No usable session: show sign-in.
  signedOut,

  /// Signed in, but the account must set a new password in the web application
  /// first (the API refuses everything else with 403).
  passwordBlocked,

  /// Fully usable read-only session.
  signedIn,
}

class SessionManager extends ChangeNotifier {
  SessionManager({required WellSenseApi api, DateTime Function()? clock})
      : _api = api,
        _clock = clock ?? DateTime.now {
    // The HTTP client reports an unusable session (exhausted refresh, revoked
    // cookie, replay protection) so the gate can return to sign-in with the
    // server's own explanation.
    api.onSessionExpiredCallback = _handleSessionExpired;
  }

  final WellSenseApi _api;
  final DateTime Function() _clock;

  SessionStatus _status = SessionStatus.restoring;
  SessionUser? _user;
  String _notice = '';
  AppFailure? _lastFailure;
  bool _busy = false;
  DateTime? _signedInAt;

  SessionStatus get status => _status;
  SessionUser? get user => _user;
  String get notice => _notice;
  AppFailure? get lastFailure => _lastFailure;
  bool get busy => _busy;
  DateTime? get signedInAt => _signedInAt;
  String get dataSourceLabel => _api.dataSourceLabel;
  bool get isFixture => _api.isFixture;
  WellSenseApi get api => _api;

  /// Attempts a silent renewal from the stored refresh cookie.
  Future<void> restore() async {
    _status = SessionStatus.restoring;
    notifyListeners();
    try {
      if (!await _api.hasStoredCredential()) {
        _status = SessionStatus.signedOut;
        notifyListeners();
        return;
      }
      await _api.renewSession();
      final user = await _api.fetchMe();
      _acceptUser(user);
    } on AppFailure catch (failure) {
      // A cold start may legitimately be offline or the cookie may be gone. Both
      // end at sign-in, with the reason stated rather than a bare form.
      _notice = failure.kind == FailureKind.offline || failure.kind == FailureKind.timeout
          ? 'The saved session could not be renewed because the API is unreachable. '
              'Sign in again when the connection returns.'
          : failure.message;
      _user = null;
      _status = SessionStatus.signedOut;
      notifyListeners();
    }
  }

  Future<void> signIn({
    required String organization,
    required String email,
    required String password,
  }) async {
    _busy = true;
    _lastFailure = null;
    notifyListeners();
    try {
      await _api.logIn(organization: organization, email: email, password: password);
      final user = await _api.fetchMe();
      _acceptUser(user);
    } on AppFailure catch (failure) {
      _lastFailure = failure;
      _status = SessionStatus.signedOut;
      rethrow;
    } finally {
      _busy = false;
      notifyListeners();
    }
  }

  /// Signs out, reporting honestly whether the server confirmed revocation.
  Future<LogoutOutcome> signOut() async {
    _busy = true;
    notifyListeners();
    try {
      final outcome = await _api.logOut();
      _user = null;
      _signedInAt = null;
      _status = SessionStatus.signedOut;
      _notice = outcome.message;
      return outcome;
    } on AppFailure catch (failure) {
      _user = null;
      _status = SessionStatus.signedOut;
      _notice = 'Signed out on this device. ${failure.message}';
      return LogoutOutcome(serverRevoked: false, message: _notice);
    } finally {
      _busy = false;
      notifyListeners();
    }
  }

  /// Re-checks identity and permissions when the app returns to the foreground,
  /// because an administrator may have changed the role while it was paused.
  Future<void> revalidate() async {
    if (_status != SessionStatus.signedIn) {
      return;
    }
    try {
      final user = await _api.fetchMe();
      _acceptUser(user);
    } on AppFailure catch (failure) {
      if (failure.requiresSignIn) {
        _handleSessionExpired(failure);
      }
      // Any other failure keeps the current session: a transient network error
      // must not throw the user out mid-review.
    }
  }

  void clearNotice() {
    if (_notice.isEmpty) {
      return;
    }
    _notice = '';
    notifyListeners();
  }

  void _acceptUser(SessionUser user) {
    _user = user;
    _signedInAt = _clock();
    _notice = '';
    _lastFailure = null;
    _status = user.needsPasswordChange ? SessionStatus.passwordBlocked : SessionStatus.signedIn;
    notifyListeners();
  }

  void _handleSessionExpired(AppFailure failure) {
    if (_status == SessionStatus.signedOut) {
      return;
    }
    _user = null;
    _signedInAt = null;
    _status = SessionStatus.signedOut;
    _notice = failure.message;
    notifyListeners();
  }
}
