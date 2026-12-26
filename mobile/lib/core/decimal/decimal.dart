/// Exact decimal arithmetic for figures that arrive from the WellSenseIQ API.
///
/// The web client keeps money as decimal text and formats it without floating
/// point (`frontend/src/lib/precision.ts`), so the pilot parses every API figure
/// into this value type before displaying it. Nothing here decides a business
/// total: values are parsed, compared, occasionally added for a display-only
/// subtotal, and formatted. All real totals are the server's.
library;

import 'dart:math' as math;

/// An exact base-10 number: `unscaled / 10^scale`.
class Decimal implements Comparable<Decimal> {
  const Decimal._(this.unscaled, this.scale);

  final BigInt unscaled;
  final int scale;

  static final Decimal zero = Decimal._(BigInt.zero, 0);
  static final Decimal one = Decimal._(BigInt.one, 0);
  static final Decimal thousand = Decimal._(BigInt.from(1000), 0);
  static final Decimal million = Decimal._(BigInt.from(1000000), 0);
  static final Decimal billion = Decimal._(BigInt.from(1000000000), 0);

  factory Decimal.fromInt(int value) => Decimal._(BigInt.from(value), 0);
  factory Decimal.fromBigInt(BigInt value) => Decimal._(value, 0);

  /// Parses an API value. Accepts an `int`, a `double`, a decimal string, or the
  /// U+2212 minus sign the web formatter produces. Returns null for anything
  /// that is not a number, so a caller can render "unavailable" instead of 0.
  static Decimal? tryParse(Object? value) {
    if (value == null) {
      return null;
    }
    if (value is Decimal) {
      return value;
    }
    if (value is int) {
      return Decimal._(BigInt.from(value), 0);
    }
    if (value is BigInt) {
      return Decimal._(value, 0);
    }
    final String text;
    if (value is String) {
      text = value;
    } else if (value is num) {
      text = value.toString();
    } else {
      return null;
    }
    final trimmed = text.trim();
    if (trimmed.isEmpty) {
      return null;
    }
    var body = trimmed;
    var negative = false;
    if (body.startsWith('-') || body.startsWith('\u2212')) {
      negative = true;
      body = body.substring(1);
    } else if (body.startsWith('+')) {
      body = body.substring(1);
    }
    var exponent = 0;
    final exponentIndex = body.indexOf(RegExp('[eE]'));
    if (exponentIndex >= 0) {
      final parsedExponent = int.tryParse(body.substring(exponentIndex + 1));
      if (parsedExponent == null) {
        return null;
      }
      exponent = parsedExponent;
      body = body.substring(0, exponentIndex);
    }
    final dot = body.indexOf('.');
    if (dot >= 0 && body.indexOf('.', dot + 1) >= 0) {
      return null;
    }
    final whole = dot < 0 ? body : body.substring(0, dot);
    final fraction = dot < 0 ? '' : body.substring(dot + 1);
    if (whole.isEmpty && fraction.isEmpty) {
      return null;
    }
    if (whole.isNotEmpty && !_allDigits(whole)) {
      return null;
    }
    if (fraction.isNotEmpty && !_allDigits(fraction)) {
      return null;
    }
    final digits = (whole.isEmpty ? '0' : whole) + fraction;
    var scale = fraction.length - exponent;
    var unscaled = BigInt.parse(digits);
    if (scale < 0) {
      unscaled = unscaled * BigInt.from(10).pow(-scale);
      scale = 0;
    }
    if (negative) {
      unscaled = -unscaled;
    }
    return Decimal._(unscaled, scale)._normalised();
  }

  /// Parses [text] and throws when it is not a number. Used for constants and
  /// tests, never for unvalidated API input.
  static Decimal parse(String text) {
    final parsed = tryParse(text);
    if (parsed == null) {
      throw FormatException('Not a decimal number', text);
    }
    return parsed;
  }

  static bool _allDigits(String text) {
    if (text.isEmpty) {
      return false;
    }
    for (var index = 0; index < text.length; index += 1) {
      final unit = text.codeUnitAt(index);
      if (unit < 0x30 || unit > 0x39) {
        return false;
      }
    }
    return true;
  }

  bool get isZero => unscaled == BigInt.zero;
  bool get isNegative => unscaled.isNegative;
  bool get isPositive => unscaled > BigInt.zero;
  int get sign => unscaled.sign;

  Decimal abs() => Decimal._(unscaled.abs(), scale);
  Decimal operator -() => Decimal._(-unscaled, scale);

  Decimal operator +(Decimal other) {
    final target = math.max(scale, other.scale);
    return Decimal._(
      _rescale(unscaled, scale, target) + _rescale(other.unscaled, other.scale, target),
      target,
    )._normalised();
  }

  Decimal operator -(Decimal other) {
    final target = math.max(scale, other.scale);
    return Decimal._(
      _rescale(unscaled, scale, target) - _rescale(other.unscaled, other.scale, target),
      target,
    )._normalised();
  }

  /// Multiplication and division exist for display geometry (a chart axis, a
  /// share of a bar). They are never used to replace a server business figure.
  Decimal operator *(Decimal other) =>
      Decimal._(unscaled * other.unscaled, scale + other.scale)._normalised();

  /// Division rounded half-up to [digits] fractional places.
  Decimal divideRounded(Decimal divisor, {int digits = 2}) {
    if (divisor.isZero) {
      throw ArgumentError('Cannot divide by zero');
    }
    final target = digits < 0 ? 0 : digits;
    var numerator = unscaled * BigInt.from(10).pow(target + divisor.scale);
    var denominator = divisor.unscaled * BigInt.from(10).pow(scale);
    final negativeResult = numerator.isNegative != denominator.isNegative;
    numerator = numerator.abs();
    denominator = denominator.abs();
    var quotient = numerator ~/ denominator;
    final remainder = numerator % denominator;
    if (remainder * BigInt.two >= denominator) {
      quotient += BigInt.one;
    }
    return Decimal._(negativeResult ? -quotient : quotient, target)._normalised();
  }

  static BigInt _rescale(BigInt value, int from, int to) =>
      to == from ? value : value * BigInt.from(10).pow(to - from);

  Decimal _normalised() {
    var value = unscaled;
    var digits = scale;
    const ten = BigInt.from(10);
    while (digits > 0 && value % ten == BigInt.zero) {
      value = value ~/ ten;
      digits -= 1;
    }
    return Decimal._(value, digits);
  }

  /// Rounds half-up to [digits] fractional places and returns the text.
  ///
  /// Grouping is a plain comma every three digits of the integral part, matching
  /// the en-US rendering of `Intl.NumberFormat` used by the web. A negative value
  /// uses U+2212 (the web's `−`) unless [useMinusSign] is false.
  String format({int digits = 3, bool group = true, bool useMinusSign = true}) {
    final places = math.max(0, digits);
    final negative = unscaled.isNegative;
    final magnitude = unscaled.abs();
    final BigInt scaled;
    if (scale <= places) {
      scaled = magnitude * BigInt.from(10).pow(places - scale);
    } else {
      final divisor = BigInt.from(10).pow(scale - places);
      var rounded = magnitude ~/ divisor;
      final remainder = magnitude % divisor;
      if (remainder * BigInt.two >= divisor) {
        rounded += BigInt.one;
      }
      scaled = rounded;
    }
    final base = BigInt.from(10).pow(places);
    final wholeText = (scaled ~/ base).toString();
    final fractionText = places == 0 ? '' : (scaled % base).toString().padLeft(places, '0');
    final sign = negative && scaled != BigInt.zero ? (useMinusSign ? '\u2212' : '-') : '';
    final grouped = group ? _group(wholeText) : wholeText;
    return places == 0 ? '$sign$grouped' : '$sign$grouped.$fractionText';
  }

  static String _group(String digits) {
    if (digits.length <= 3) {
      return digits;
    }
    final buffer = StringBuffer();
    final firstGroup = digits.length % 3;
    var index = 0;
    if (firstGroup > 0) {
      buffer.write(digits.substring(0, firstGroup));
      index = firstGroup;
    }
    while (index < digits.length) {
      if (buffer.isNotEmpty) {
        buffer.write(',');
      }
      buffer.write(digits.substring(index, index + 3));
      index += 3;
    }
    return buffer.toString();
  }

  /// Plain machine-readable text (`-1234.567`), for tests and logs.
  String toPlainString() => format(digits: scale, group: false, useMinusSign: false);

  /// Only for chart geometry. Never for a displayed figure.
  double toDouble() => double.parse(format(digits: math.max(scale, 6), group: false, useMinusSign: false));

  @override
  int compareTo(Decimal other) => (this - other).sign;

  bool operator >(Decimal other) => compareTo(other) > 0;
  bool operator <(Decimal other) => compareTo(other) < 0;
  bool operator >=(Decimal other) => compareTo(other) >= 0;
  bool operator <=(Decimal other) => compareTo(other) <= 0;

  @override
  bool operator ==(Object other) => other is Decimal && other.unscaled == unscaled && other.scale == scale;

  @override
  int get hashCode => Object.hash(unscaled, scale);

  @override
  String toString() => toPlainString();
}
