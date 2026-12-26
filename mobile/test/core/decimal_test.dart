import 'package:flutter_test/flutter_test.dart';
import 'package:wellsenseiq_mobile/core/decimal/decimal.dart';

void main() {
  group('Decimal parsing', () {
    test('parses the shapes the API can send', () {
      expect(Decimal.tryParse('1234.567')!.toPlainString(), '1234.567');
      expect(Decimal.tryParse(42)!.toPlainString(), '42');
      expect(Decimal.tryParse('42')!.toPlainString(), '42');
      expect(Decimal.tryParse('-0.5')!.toPlainString(), '-0.5');
      expect(Decimal.tryParse('\u22120.5')!.toPlainString(), '-0.5');
      expect(Decimal.tryParse('1e3')!.toPlainString(), '1000');
      expect(Decimal.tryParse('1.5E-2')!.toPlainString(), '0.015');
    });

    test('returns null rather than zero for anything unreadable', () {
      expect(Decimal.tryParse(null), isNull);
      expect(Decimal.tryParse(''), isNull);
      expect(Decimal.tryParse('   '), isNull);
      expect(Decimal.tryParse('abc'), isNull);
      expect(Decimal.tryParse('1.2.3'), isNull);
      expect(Decimal.tryParse(true), isNull);
    });

    test('normalises trailing zeros so equality is value equality', () {
      expect(Decimal.parse('1.500'), Decimal.parse('1.5'));
      expect(Decimal.parse('1.500').toPlainString(), '1.5');
      expect(Decimal.parse('0.000'), Decimal.zero);
    });
  });

  group('Decimal arithmetic stays exact', () {
    test('0.1 + 0.2 is 0.3, not 0.30000000000000004', () {
      expect((Decimal.parse('0.1') + Decimal.parse('0.2')).toPlainString(), '0.3');
    });

    test('adds and subtracts across scales', () {
      expect(
        (Decimal.parse('1234567.891') + Decimal.parse('0.009')).toPlainString(),
        '1234567.9',
      );
      expect(
        (Decimal.parse('1000') - Decimal.parse('0.001')).toPlainString(),
        '999.999',
      );
    });

    test('compares without floating point drift', () {
      expect(Decimal.parse('0.1') < Decimal.parse('0.2'), isTrue);
      expect(Decimal.parse('1000000000000.001') > Decimal.parse('1000000000000'), isTrue);
      expect(Decimal.parse('-5').abs(), Decimal.parse('5'));
      expect(Decimal.parse('-5').sign, -1);
      expect(Decimal.zero.isZero, isTrue);
    });

    test('divideRounded rounds half-up at the requested precision', () {
      expect(Decimal.parse('10000000').divideRounded(Decimal.fromInt(1000000), digits: 2).toPlainString(), '10');
      expect(Decimal.parse('1').divideRounded(Decimal.fromInt(3), digits: 2).toPlainString(), '0.33');
      expect(Decimal.parse('2').divideRounded(Decimal.fromInt(3), digits: 2).toPlainString(), '0.67');
      expect(
        () => Decimal.one.divideRounded(Decimal.zero),
        throwsA(isA<ArgumentError>()),
      );
    });
  });

  group('Decimal formatting matches the web client', () {
    test('groups the integral part with commas', () {
      expect(Decimal.parse('1234567.891').format(), '1,234,567.891');
      expect(Decimal.parse('999').format(), '999.000');
      expect(Decimal.parse('1000').format(digits: 0), '1,000');
      expect(Decimal.parse('1234.5').format(group: false), '1234.500');
    });

    test('uses the U+2212 minus sign, as the web does', () {
      expect(Decimal.parse('-1234.5').format(), '\u22121,234.500');
      expect(Decimal.parse('-0.000').format(), '0.000');
      expect(Decimal.parse('-1234.5').format(useMinusSign: false), '-1,234.500');
    });

    test('rounds half-up on the first discarded digit', () {
      expect(Decimal.parse('1.2345').format(digits: 3), '1.235');
      expect(Decimal.parse('1.2344').format(digits: 3), '1.234');
      expect(Decimal.parse('-1.2345').format(digits: 3), '\u22121.235');
    });
  });
}
