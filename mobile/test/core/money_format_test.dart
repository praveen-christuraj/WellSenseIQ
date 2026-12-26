import 'package:flutter_test/flutter_test.dart';
import 'package:wellsenseiq_mobile/core/format/money_format.dart';

void main() {
  group('currency symbols mirror frontend/src/lib/currency.ts', () {
    test('known codes use their symbol', () {
      expect(currencySymbol('USD'), r'$');
      expect(currencySymbol('usd'), r'$');
      expect(currencySymbol('EUR'), '\u20AC');
      expect(currencySymbol('GBP'), '\u00A3');
      expect(currencySymbol('NGN'), '\u20A6');
    });

    test('AED keeps its trailing space and unknown codes keep the ISO code', () {
      expect(currencySymbol('AED'), 'AED ');
      expect(currencySymbol('XOF'), 'XOF ');
      expect(currencySymbol(''), '');
    });
  });

  group('money formatting', () {
    test('full precision keeps three business decimals', () {
      expect(formatMoneyFull('123456.789', 'USD'), r'$123,456.789');
      expect(formatMoneyFull('0', 'USD'), r'$0.000');
    });

    test('KPI compaction starts at 10,000,000 with two decimals', () {
      expect(formatMoneyKpi('9999999.999', 'USD'), r'$9,999,999.999');
      expect(formatMoneyKpi('10000000', 'USD'), r'$10.00M');
      expect(formatMoneyKpi('1234567890.5', 'USD'), r'$1.23B');
      expect(formatMoneyKpi('-10000000', 'USD'), '\u2212\$10.00M');
    });

    test('a missing or unauthorised value is an em dash, never zero', () {
      expect(formatMoneyFull(null, 'USD'), unavailableFigure);
      expect(formatMoneyFull('', 'USD'), unavailableFigure);
      expect(formatMoneyKpi(null, 'USD'), unavailableFigure);
      expect(formatDecimal(null), unavailableFigure);
      expect(formatCount(null), unavailableFigure);
      expect(formatPercent(null), unavailableFigure);
      expect(formatDays(null), unavailableFigure);
      expect(formatDepth(null, 'm'), unavailableFigure);
    });

    test('scalars follow the product conventions', () {
      expect(formatDecimal('45', digits: 3), '45.000');
      expect(formatCount(1234), '1,234');
      expect(formatPercent('82.043'), '82.0%');
      expect(formatDays('12.3456'), '12.346 d');
      expect(formatDays('12.3456', digits: 2), '12.35 d');
      expect(formatDepth('3180.4', 'm'), '3,180.4 m');
      expect(formatDepth('3180.4', ''), '3,180.4');
      expect(formatSignedDecimal('12.5'), '+12.500');
      expect(formatSignedDecimal('-12.5'), '\u221212.500');
      expect(formatSignedDecimal('0'), '0.000');
    });

    test('excluded or foreign amounts keep their own currency code', () {
      expect(formatMoneyFull('850000', 'EUR'), '\u20AC850,000.000');
      expect(formatMoneyFull('850000', 'XOF'), 'XOF 850,000.000');
    });
  });
}
