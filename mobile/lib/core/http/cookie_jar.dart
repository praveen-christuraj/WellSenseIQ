/// A small RFC 6265-style cookie jar for the rotating refresh cookie.
///
/// `dart:io`'s HttpClient does not scope cookies, but the API's refresh cookie is
/// deliberately scoped to `path=/api/v1/auth`, HttpOnly and (in a secure
/// deployment) Secure. This jar keeps those rules: a cookie is only sent to a
/// matching host and path, over https when it is marked Secure, and it is
/// dropped once it expires. The serialised jar is what the platform keystore
/// encrypts at rest; the cookie value itself is never logged.
library;

import 'dart:io' show Cookie;

import 'package:flutter/foundation.dart';

@immutable
class StoredCookie {
  const StoredCookie({
    required this.name,
    required this.value,
    required this.domain,
    required this.path,
    required this.secure,
    required this.httpOnly,
    required this.hostOnly,
    this.expiresAt,
    this.sameSite = '',
  });

  final String name;
  final String value;
  final String domain;
  final String path;
  final bool secure;
  final bool httpOnly;
  final bool hostOnly;
  final DateTime? expiresAt;
  final String sameSite;

  bool isExpired(DateTime now) => expiresAt != null && !expiresAt!.isAfter(now);

  Map<String, dynamic> toJson() => <String, dynamic>{
        'name': name,
        'value': value,
        'domain': domain,
        'path': path,
        'secure': secure,
        'http_only': httpOnly,
        'host_only': hostOnly,
        'expires_at': expiresAt?.toUtc().toIso8601String(),
        'same_site': sameSite,
      };

  factory StoredCookie.fromJson(Map<String, dynamic> json) => StoredCookie(
        name: (json['name'] ?? '').toString(),
        value: (json['value'] ?? '').toString(),
        domain: (json['domain'] ?? '').toString(),
        path: (json['path'] ?? '/').toString(),
        secure: json['secure'] == true,
        httpOnly: json['http_only'] == true,
        hostOnly: json['host_only'] != false,
        expiresAt: json['expires_at'] == null
            ? null
            : DateTime.tryParse(json['expires_at'].toString())?.toUtc(),
        sameSite: (json['same_site'] ?? '').toString(),
      );

  @override
  String toString() => 'StoredCookie($name, domain: $domain, path: $path)';

  @override
  bool operator ==(Object other) =>
      other is StoredCookie &&
      other.name == name &&
      other.value == value &&
      other.domain == domain &&
      other.path == path;

  @override
  int get hashCode => Object.hash(name, value, domain, path);
}

class CookieJar {
  CookieJar({DateTime Function()? clock}) : _clock = clock ?? DateTime.now;

  final DateTime Function() _clock;
  final Map<String, StoredCookie> _cookies = <String, StoredCookie>{};

  static String _key(String domain, String path, String name) => '$domain|$path|$name';

  bool get isEmpty => _cookies.isEmpty;
  int get length => _cookies.length;

  List<StoredCookie> get cookies {
    _purgeExpired();
    return List<StoredCookie>.unmodifiable(_cookies.values);
  }

  void clear() => _cookies.clear();

  /// Restores a previously serialised jar. Expired cookies are dropped on the
  /// way in, so a stale refresh cookie is never presented to the API.
  void restore(Iterable<StoredCookie> cookies) {
    final now = _clock();
    for (final cookie in cookies) {
      if (cookie.name.isEmpty || cookie.value.isEmpty || cookie.isExpired(now)) {
        continue;
      }
      _cookies[_key(cookie.domain, cookie.path, cookie.name)] = cookie;
    }
  }

  /// Absorbs the `Set-Cookie` directives of a response. An empty value or a past
  /// expiry deletes the stored cookie, which is exactly what the API's logout
  /// does.
  void absorb(Uri requestUri, Iterable<Cookie> cookies) {
    final now = _clock();
    for (final cookie in cookies) {
      final name = cookie.name;
      if (name.isEmpty) {
        continue;
      }
      final domain = (cookie.domain != null && cookie.domain!.isNotEmpty)
          ? cookie.domain!.toLowerCase()
          : requestUri.host.toLowerCase();
      final hostOnly = cookie.domain == null || cookie.domain!.isEmpty;
      final path = (cookie.path != null && cookie.path!.isNotEmpty) ? cookie.path! : _defaultPath(requestUri);
      DateTime? expiresAt;
      if (cookie.maxAge != null) {
        expiresAt = now.add(Duration(seconds: cookie.maxAge!));
      } else if (cookie.expires != null) {
        expiresAt = cookie.expires!.toUtc();
      }
      final key = _key(domain, path, name);
      final delete = cookie.value.isEmpty || (expiresAt != null && !expiresAt.isAfter(now));
      if (delete) {
        _cookies.remove(key);
        continue;
      }
      _cookies[key] = StoredCookie(
        name: name,
        value: cookie.value,
        domain: domain,
        path: path,
        secure: cookie.secure,
        httpOnly: cookie.httpOnly,
        hostOnly: hostOnly,
        expiresAt: expiresAt,
        sameSite: _describeSameSite(cookie.sameSite?.name),
      );
    }
  }

  /// The `Cookie` header for [uri], or null when no stored cookie applies.
  String? cookieHeaderFor(Uri uri) {
    _purgeExpired();
    final host = uri.host.toLowerCase();
    final requestPath = uri.path.isEmpty ? '/' : uri.path;
    final secure = uri.scheme.toLowerCase() == 'https';
    final applicable = <StoredCookie>[];
    for (final cookie in _cookies.values) {
      if (!_domainMatches(host, cookie)) {
        continue;
      }
      if (!pathMatches(requestPath, cookie.path)) {
        continue;
      }
      if (cookie.secure && !secure) {
        continue;
      }
      applicable.add(cookie);
    }
    if (applicable.isEmpty) {
      return null;
    }
    // Longest path first, as browsers order them.
    applicable.sort((StoredCookie a, StoredCookie b) => b.path.length.compareTo(a.path.length));
    return applicable.map((StoredCookie cookie) => '${cookie.name}=${cookie.value}').join('; ');
  }

  void _purgeExpired() {
    final now = _clock();
    _cookies.removeWhere((String _, StoredCookie cookie) => cookie.isExpired(now));
  }

  static bool _domainMatches(String host, StoredCookie cookie) {
    if (cookie.hostOnly) {
      return host == cookie.domain;
    }
    return host == cookie.domain || host.endsWith('.${cookie.domain}');
  }

  /// RFC 6265 §5.1.4 path matching.
  static bool pathMatches(String requestPath, String cookiePath) {
    if (cookiePath.isEmpty) {
      return true;
    }
    if (requestPath == cookiePath) {
      return true;
    }
    if (!requestPath.startsWith(cookiePath)) {
      return false;
    }
    if (cookiePath.endsWith('/')) {
      return true;
    }
    return requestPath.substring(cookiePath.length).startsWith('/');
  }

  static String _defaultPath(Uri uri) {
    final path = uri.path;
    if (path.isEmpty || !path.startsWith('/')) {
      return '/';
    }
    final lastSlash = path.lastIndexOf('/');
    if (lastSlash <= 0) {
      return '/';
    }
    return path.substring(0, lastSlash);
  }

  static String _describeSameSite(String? value) {
    if (value == null || value.isEmpty) {
      return '';
    }
    return value;
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
        'version': 1,
        'cookies': _cookies.values.map((StoredCookie cookie) => cookie.toJson()).toList(),
      };

  static CookieJar fromJson(Object? json, {DateTime Function()? clock}) {
    final jar = CookieJar(clock: clock);
    if (json is Map) {
      final list = json['cookies'];
      if (list is List) {
        for (final item in list) {
          if (item is Map) {
            final cookie = StoredCookie.fromJson(Map<String, dynamic>.from(item));
            if (cookie.name.isNotEmpty && cookie.value.isNotEmpty) {
              jar._cookies[_key(cookie.domain, cookie.path, cookie.name)] = cookie;
            }
          }
        }
      }
    }
    return jar;
  }
}
