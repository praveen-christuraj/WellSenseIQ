/// Calendar dates as the API sends them (`YYYY-MM-DD`), without time zones.
library;

/// A calendar date. Deliberately not [DateTime]: a cost date has no time and no
/// zone, and converting it through a local [DateTime] can shift it by a day.
class IsoDate implements Comparable<IsoDate> {
  const IsoDate(this.year, this.month, this.day);

  factory IsoDate.fromDateTime(DateTime value) => IsoDate(value.year, value.month, value.day);

  /// Parses `YYYY-MM-DD`, ignoring a trailing time component if one appears.
  static IsoDate? tryParse(Object? value) {
    if (value == null) {
      return null;
    }
    final text = value.toString().trim();
    if (text.length < 10) {
      return null;
    }
    final head = text.substring(0, 10);
    final parts = head.split('-');
    if (parts.length != 3) {
      return null;
    }
    final year = int.tryParse(parts[0]);
    final month = int.tryParse(parts[1]);
    final day = int.tryParse(parts[2]);
    if (year == null || month == null || day == null) {
      return null;
    }
    if (month < 1 || month > 12 || day < 1 || day > 31) {
      return null;
    }
    return IsoDate(year, month, day);
  }

  final int year;
  final int month;
  final int day;

  static const List<String> _monthNames = <String>[
    'Jan',
    'Feb',
    'Mar',
    'Apr',
    'May',
    'Jun',
    'Jul',
    'Aug',
    'Sep',
    'Oct',
    'Nov',
    'Dec',
  ];

  String get iso =>
      '$year-${month.toString().padLeft(2, '0')}-${day.toString().padLeft(2, '0')}';

  /// `26 Dec 2026`, the label style used across the pilot.
  String get display => '${day.toString().padLeft(2, '0')} ${_monthNames[month - 1]} $year';

  /// `26 Dec`, for dense axis ticks.
  String get shortDisplay => '${day.toString().padLeft(2, '0')} ${_monthNames[month - 1]}';

  DateTime get asDateTime => DateTime(year, month, day);

  IsoDate addDays(int days) => IsoDate.fromDateTime(asDateTime.add(Duration(days: days)));

  @override
  int compareTo(IsoDate other) {
    if (year != other.year) {
      return year.compareTo(other.year);
    }
    if (month != other.month) {
      return month.compareTo(other.month);
    }
    return day.compareTo(other.day);
  }

  bool operator >(IsoDate other) => compareTo(other) > 0;
  bool operator <(IsoDate other) => compareTo(other) < 0;
  bool operator >=(IsoDate other) => compareTo(other) >= 0;
  bool operator <=(IsoDate other) => compareTo(other) <= 0;

  @override
  bool operator ==(Object other) =>
      other is IsoDate && other.year == year && other.month == month && other.day == day;

  @override
  int get hashCode => Object.hash(year, month, day);

  @override
  String toString() => iso;
}
