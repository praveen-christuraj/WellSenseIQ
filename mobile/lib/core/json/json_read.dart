/// Small, explicit JSON readers.
///
/// The API contract has three kinds of absence and they must stay distinct:
/// a field that is `null` because the caller may not read it, a field that is
/// `null` because there is no data yet, and a field that is genuinely `0`.
/// These helpers therefore return nullable values and never coerce to zero.
library;

import '../decimal/decimal.dart';

typedef JsonMap = Map<String, dynamic>;

JsonMap asJsonMap(Object? value) {
  if (value is JsonMap) {
    return value;
  }
  if (value is Map) {
    return value.map<String, dynamic>((Object? key, Object? item) => MapEntry<String, dynamic>(key.toString(), item));
  }
  return <String, dynamic>{};
}

List<Object?> asJsonList(Object? value) => value is List ? value : const <Object?>[];

String readString(JsonMap json, String key, {String fallback = ''}) {
  final value = json[key];
  if (value is String) {
    return value;
  }
  if (value == null) {
    return fallback;
  }
  return value.toString();
}

String? readStringOrNull(JsonMap json, String key) {
  final value = json[key];
  if (value == null) {
    return null;
  }
  return value is String ? value : value.toString();
}

bool readBool(JsonMap json, String key, {bool fallback = false}) {
  final value = json[key];
  if (value is bool) {
    return value;
  }
  if (value is num) {
    return value != 0;
  }
  if (value is String) {
    final lowered = value.toLowerCase();
    if (lowered == 'true' || lowered == '1') {
      return true;
    }
    if (lowered == 'false' || lowered == '0') {
      return false;
    }
  }
  return fallback;
}

int? readInt(JsonMap json, String key) {
  final value = json[key];
  if (value is int) {
    return value;
  }
  if (value is double) {
    return value == value.roundToDouble() ? value.round() : null;
  }
  if (value is String) {
    final parsed = int.tryParse(value.trim());
    return parsed;
  }
  return null;
}

/// An exact decimal, or null when absent, empty or unreadable.
Decimal? readDecimal(JsonMap json, String key) => Decimal.tryParse(json[key]);

List<T> readList<T>(JsonMap json, String key, T Function(JsonMap item) parse) {
  final items = asJsonList(json[key]);
  final result = <T>[];
  for (final item in items) {
    if (item is Map) {
      result.add(parse(asJsonMap(item)));
    }
  }
  return result;
}

List<String> readStringList(JsonMap json, String key) {
  final items = asJsonList(json[key]);
  final result = <String>[];
  for (final item in items) {
    if (item == null) {
      continue;
    }
    result.add(item is String ? item : item.toString());
  }
  return result;
}
