/// A request the pilot is allowed to make, expressed as data so it can be
/// checked before anything is sent.
library;

enum ApiMethod {
  get('GET'),
  post('POST');

  const ApiMethod(this.httpName);
  final String httpName;
}

class ApiRequest {
  const ApiRequest(
    this.method,
    this.path, {
    this.query = const <String, String>{},
    this.body,
  });

  final ApiMethod method;

  /// Absolute API path, always starting `/api/v1/`.
  final String path;

  final Map<String, String> query;
  final Map<String, Object?>? body;

  /// Query parameters with empty values removed, so the URL carries only the
  /// filters that are actually set (the web client does the same).
  Map<String, String> get effectiveQuery {
    final result = <String, String>{};
    query.forEach((String key, String value) {
      if (value.trim().isNotEmpty) {
        result[key] = value;
      }
    });
    return result;
  }

  Uri resolve(Uri origin) => origin.replace(path: path, queryParameters: effectiveQuery.isEmpty ? null : effectiveQuery);

  @override
  String toString() => '${method.httpName} $path';
}
