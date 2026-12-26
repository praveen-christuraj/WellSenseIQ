/// The one place that touches the network.
///
/// Kept behind an interface so every test can drive the real API client with
/// recorded responses instead of a live server.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import '../errors/app_failure.dart';
import 'api_request.dart';

class TransportResponse {
  const TransportResponse({
    required this.statusCode,
    required this.body,
    this.cookies = const <Cookie>[],
    this.contentType = '',
  });

  final int statusCode;
  final String body;
  final List<Cookie> cookies;
  final String contentType;

  bool get isSuccess => statusCode >= 200 && statusCode < 300;
}

abstract class HttpTransport {
  Future<TransportResponse> send({
    required Uri uri,
    required ApiMethod method,
    required Map<String, String> headers,
    String? jsonBody,
  });

  void close();
}

/// `dart:io` transport.
///
/// Deliberate choices:
/// * redirects are never followed — an approved origin cannot bounce a session
///   to an unapproved host (`followRedirects = false`);
/// * no `Origin` or `Referer` header is ever set, so the API's browser-only
///   origin guard is not engaged (see docs/mobile/pilot-api.md);
/// * timeouts are enforced per phase, and a timeout is reported as ambiguous.
class IoHttpTransport implements HttpTransport {
  IoHttpTransport({this.timeout = const Duration(seconds: 25)});

  final Duration timeout;
  HttpClient? _client;

  HttpClient get _httpClient => _client ??= HttpClient()
    ..connectionTimeout = const Duration(seconds: 15)
    ..idleTimeout = const Duration(seconds: 5)
    ..userAgent = 'WellSenseIQ-Mobile-Pilot';

  @override
  Future<TransportResponse> send({
    required Uri uri,
    required ApiMethod method,
    required Map<String, String> headers,
    String? jsonBody,
  }) async {
    HttpClientRequest? request;
    try {
      request = await _httpClient.openUrl(method.httpName, uri).timeout(timeout);
      request.followRedirects = false;
      headers.forEach((String name, String value) {
        if (value.trim().isEmpty) {
          return;
        }
        if (name.toLowerCase() == 'origin' || name.toLowerCase() == 'referer') {
          return;
        }
        request!.headers.set(name, value);
      });
      request.headers.set(HttpHeaders.acceptHeader, 'application/json');
      if (jsonBody != null) {
        request.headers.contentType = ContentType.json;
        request.add(utf8.encode(jsonBody));
      }
      final response = await request.close().timeout(timeout);
      final body = await response.transform(utf8.decoder).join().timeout(timeout);
      return TransportResponse(
        statusCode: response.statusCode,
        body: body,
        cookies: response.cookies,
        contentType: response.headers.contentType?.mimeType ?? '',
      );
    } on TimeoutException {
      throw AppFailure.timeout();
    } on SocketException {
      throw AppFailure.offline();
    } on HandshakeException {
      throw const AppFailure(
        FailureKind.offline,
        'The secure connection to the API could not be established. Check the device '
        'certificate trust and network, then try again.',
      );
    } on IOException {
      throw AppFailure.offline();
    } finally {
      // The request object is closed by the response; nothing else to release.
    }
  }

  @override
  void close() {
    _client?.close(force: true);
    _client = null;
  }
}
