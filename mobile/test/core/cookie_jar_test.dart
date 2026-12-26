import 'dart:io' show Cookie;

import 'package:flutter_test/flutter_test.dart';
import 'package:wellsenseiq_mobile/core/http/cookie_jar.dart';

Cookie refreshCookie(
  String value, {
  String path = '/api/v1/auth',
  bool secure = true,
  int? maxAge = 3600,
}) {
  final Cookie cookie = Cookie('refresh_token', value)
    ..path = path
    ..httpOnly = true
    ..secure = secure;
  if (maxAge != null) {
    cookie.maxAge = maxAge;
  }
  return cookie;
}

void main() {
  final Uri origin = Uri.parse('https://staging.example.com');

  test('the refresh cookie is only sent to its own path', () {
    final CookieJar jar = CookieJar();
    jar.absorb(origin.replace(path: '/api/v1/auth/login'), <Cookie>[refreshCookie('abc')]);

    expect(
      jar.cookieHeaderFor(origin.replace(path: '/api/v1/auth/refresh')),
      'refresh_token=abc',
    );
    // The dashboard and every other module must never see this cookie.
    expect(jar.cookieHeaderFor(origin.replace(path: '/api/v1/dashboard/business')), isNull);
    expect(jar.cookieHeaderFor(origin.replace(path: '/api/v1/auth')), 'refresh_token=abc');
    expect(jar.cookieHeaderFor(origin.replace(path: '/api/v1/authx')), isNull);
  });

  test('a Secure cookie is never sent over http', () {
    final CookieJar jar = CookieJar();
    jar.absorb(origin.replace(path: '/api/v1/auth/login'), <Cookie>[refreshCookie('abc')]);
    expect(
      jar.cookieHeaderFor(Uri.parse('http://staging.example.com/api/v1/auth/refresh')),
      isNull,
    );
  });

  test('a cookie for another host is not sent', () {
    final CookieJar jar = CookieJar();
    jar.absorb(origin.replace(path: '/api/v1/auth/login'), <Cookie>[refreshCookie('abc')]);
    expect(
      jar.cookieHeaderFor(Uri.parse('https://other.example.com/api/v1/auth/refresh')),
      isNull,
    );
  });

  test('an expired cookie is dropped', () {
    DateTime now = DateTime.utc(2026, 3, 31, 12);
    final CookieJar jar = CookieJar(clock: () => now);
    jar.absorb(origin.replace(path: '/api/v1/auth/login'), <Cookie>[refreshCookie('abc', maxAge: 60)]);
    expect(jar.cookieHeaderFor(origin.replace(path: '/api/v1/auth/refresh')), isNotNull);
    now = now.add(const Duration(minutes: 2));
    expect(jar.cookieHeaderFor(origin.replace(path: '/api/v1/auth/refresh')), isNull);
    expect(jar.isEmpty, isTrue);
  });

  test('logout deletes the cookie through an empty value', () {
    final CookieJar jar = CookieJar();
    jar.absorb(origin.replace(path: '/api/v1/auth/login'), <Cookie>[refreshCookie('abc')]);
    expect(jar.length, 1);
    jar.absorb(origin.replace(path: '/api/v1/auth/logout'), <Cookie>[refreshCookie('')]);
    expect(jar.isEmpty, isTrue);
  });

  test('serialising and restoring keeps path, secure and host scoping', () {
    final CookieJar jar = CookieJar();
    jar.absorb(origin.replace(path: '/api/v1/auth/login'), <Cookie>[refreshCookie('abc')]);
    final CookieJar restored = CookieJar.fromJson(jar.toJson());
    expect(restored.cookies.single.path, '/api/v1/auth');
    expect(restored.cookies.single.secure, isTrue);
    expect(restored.cookies.single.hostOnly, isTrue);
    expect(
      restored.cookieHeaderFor(origin.replace(path: '/api/v1/auth/refresh')),
      'refresh_token=abc',
    );
  });

  test('restoring drops an already expired cookie', () {
    DateTime now = DateTime.utc(2026, 3, 31, 12);
    final CookieJar jar = CookieJar(clock: () => now);
    jar.absorb(origin.replace(path: '/api/v1/auth/login'), <Cookie>[refreshCookie('abc', maxAge: 30)]);
    final CookieJar restored = CookieJar(clock: () => now);
    now = now.add(const Duration(hours: 1));
    restored.restore(jar.cookies);
    expect(restored.isEmpty, isTrue);
  });

  test('RFC 6265 path matching', () {
    expect(CookieJar.pathMatches('/api/v1/auth/refresh', '/api/v1/auth'), isTrue);
    expect(CookieJar.pathMatches('/api/v1/auth', '/api/v1/auth'), isTrue);
    expect(CookieJar.pathMatches('/api/v1/authority', '/api/v1/auth'), isFalse);
    expect(CookieJar.pathMatches('/api/v1/auth/deep/route', '/api/v1/auth'), isTrue);
    expect(CookieJar.pathMatches('/anything', '/'), isTrue);
  });
}
