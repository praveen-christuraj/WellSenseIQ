/// Display formatting that mirrors the web client exactly.
///
/// Sources of truth: `frontend/src/lib/currency.ts` (symbols, KPI compaction)
/// and `frontend/src/lib/precision.ts` (three business decimals, U+2212 minus).
/// A missing or unauthorised value renders as an em dash and is never shown as
/// zero (docs/mobile/README.md section 05).
library;

import '../decimal/decimal.dart';

/// Symbol per currency code, copied from the web's `CURRENCY_SYMBOLS`.
const Map<String, String> currencySymbols = <String, String>{
  'USD': r'$',
  'US\$': r'$',
  'EUR': '\u20AC',
  'GBP': '\u00A3',
  'NGN': '\u20A6',
  'CAD': r'C$',
  'AUD': r'A$',
  'ZAR': 'R',
  'INR': '\u20B9',
  'AED': 'AED ',
};

/// Business precision used by the API and the web client.
const int businessDecimals = 3;

/// The web compacts KPI cards at or above this magnitude (`$10.00M`).
const int kpiCompactThreshold = 10000000;

/// Rendered when a value is null, empty or unauthorised.
const String unavailableFigure = '\u2014';

/// Symbol for a currency code, or the code itself when no symbol is known.
String currencySymbol(String? code) {
  final cleaned = (code ?? '').trim().toUpperCase();
  if (cleaned.isEmpty) {
    return '';
  }
  return currencySymbols[cleaned] ?? '$cleaned ';
}

String _withSymbol(String figure, String currency) {
  final symbol = currencySymbol(currency);
  if (figure.startsWith('\u2212')) {
    return '\u2212$symbol${figure.substring(1)}';
  }
  return '$symbol$figure';
}

/// Full-precision money text, e.g. `$12,345.678`.
String formatMoneyFull(String? value, String currency, {int digits = businessDecimals}) {
  final parsed = Decimal.tryParse(value);
  if (parsed == null) {
    return unavailableFigure;
  }
  return _withSymbol(parsed.format(digits: digits), currency);
}

/// KPI-card money text: full precision below 10,000,000, `M`/`B` with two
/// decimals at or above it, e.g. `$10.00M`, `−$1.23B`.
String formatMoneyKpi(String? value, String currency, {int digits = businessDecimals}) {
  final parsed = Decimal.tryParse(value);
  if (parsed == null) {
    return unavailableFigure;
  }
  final magnitude = parsed.abs();
  final symbol = currencySymbol(currency);
  final sign = parsed.isNegative ? '\u2212' : '';
  if (magnitude >= Decimal.billion) {
    final compact = magnitude.divideRounded(Decimal.billion, digits: 2);
    return '$sign$symbol${compact.format(digits: 2)}B';
  }
  if (magnitude >= Decimal.fromInt(kpiCompactThreshold)) {
    final compact = magnitude.divideRounded(Decimal.million, digits: 2);
    return '$sign$symbol${compact.format(digits: 2)}M';
  }
  return _withSymbol(parsed.format(digits: digits), currency);
}

/// A plain decimal (no currency) at business precision, or an em dash.
String formatDecimal(String? value, {int digits = businessDecimals}) {
  final parsed = Decimal.tryParse(value);
  if (parsed == null) {
    return unavailableFigure;
  }
  return parsed.format(digits: digits);
}

/// A whole count, grouped. Null stays unavailable, never `0`.
String formatCount(int? value) {
  if (value == null) {
    return unavailableFigure;
  }
  return Decimal.fromInt(value).format(digits: 0);
}

/// A percentage as returned by the API (already a percentage, not a fraction).
String formatPercent(String? value, {int digits = 1}) {
  final parsed = Decimal.tryParse(value);
  if (parsed == null) {
    return unavailableFigure;
  }
  return '${parsed.format(digits: digits)}%';
}

/// Days as returned by the API. The API keeps three decimals for elapsed days.
String formatDays(String? value, {int digits = businessDecimals}) {
  final parsed = Decimal.tryParse(value);
  if (parsed == null) {
    return unavailableFigure;
  }
  return '${parsed.format(digits: digits)} d';
}

/// Depth in the unit the API reported. Canonical storage is metres; the client
/// never converts a value the server has already normalised.
String formatDepth(String? value, String unit) {
  final parsed = Decimal.tryParse(value);
  if (parsed == null) {
    return unavailableFigure;
  }
  final suffix = unit.trim();
  final text = parsed.format(digits: 1);
  return suffix.isEmpty ? text : '$text $suffix';
}

/// Relative change for a variance chip. Positive means "more than" the plan.
String formatSignedDecimal(String? value, {int digits = businessDecimals}) {
  final parsed = Decimal.tryParse(value);
  if (parsed == null) {
    return unavailableFigure;
  }
  final text = parsed.abs().format(digits: digits);
  if (parsed.isZero) {
    return text;
  }
  return parsed.isNegative ? '\u2212$text' : '+$text';
}
