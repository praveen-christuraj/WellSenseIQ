/// Timestamp labels for the freshness line the plan requires on every screen.
library;

import 'iso_date.dart';

/// Formats an API timestamp (`generated_at`, `2026-12-26T07:30:00` or with an
/// offset). The API writes UTC without a zone suffix, so a value without an
/// offset is read as UTC and the label says so.
String formatApiTimestamp(String? value) {
  if (value == null || value.trim().isEmpty) {
    return '';
  }
  final text = value.trim();
  final parsed = DateTime.tryParse(text);
  if (parsed == null) {
    return text;
  }
  final utc = text.endsWith('Z') || text.contains('+') || text.contains(RegExp(r'\d-\d{2}:\d{2}$'))
      ? parsed.toUtc()
      : DateTime.utc(parsed.year, parsed.month, parsed.day, parsed.hour, parsed.minute, parsed.second);
  final date = IsoDate(utc.year, utc.month, utc.day);
  final clock =
      '${utc.hour.toString().padLeft(2, '0')}:${utc.minute.toString().padLeft(2, '0')}';
  return '${date.display} $clock UTC';
}

/// Formats a locally generated fetch time (used when the API sends no source
/// timestamp, so the two can never be mistaken for one another).
String formatFetchTime(DateTime value) {
  final utc = value.toUtc();
  final date = IsoDate(utc.year, utc.month, utc.day);
  final clock =
      '${utc.hour.toString().padLeft(2, '0')}:${utc.minute.toString().padLeft(2, '0')}';
  return '${date.display} $clock UTC';
}
