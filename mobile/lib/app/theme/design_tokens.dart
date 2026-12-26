/// Design tokens for the pilot, mirroring the web design system.
///
/// Source of truth: `.agent/memory/design-system.md` and
/// `frontend/src/designSystem.ts` (brand ramp, Slate Ink, Lavender Mist, 4pt
/// spacing rhythm, one radius per component kind) plus the `--wcp-tone-*`
/// status variables in `frontend/src/styles.css`. A widget never hardcodes a
/// colour, radius or font size: it reads a token from here, directly or through
/// the [ThemeData] built in `app_theme.dart`.
library;

import 'package:flutter/material.dart';

/// Brand ramp (indigo). `600` is the light-mode action colour, `300` its
/// counterpart on dark surfaces, `700` the ink form for text and links.
abstract final class PilotBrand {
  static const Color shade50 = Color(0xFFEEF2FF);
  static const Color shade100 = Color(0xFFE0E7FF);
  static const Color shade200 = Color(0xFFC7D2FE);
  static const Color shade300 = Color(0xFFA5B4FC);
  static const Color shade400 = Color(0xFF818CF8);
  static const Color shade500 = Color(0xFF6366F1);
  static const Color shade600 = Color(0xFF4F46E5);
  static const Color shade700 = Color(0xFF4338CA);
  static const Color shade900 = Color(0xFF312E81);
}

/// Slate Ink ramp: the surfaces and almost all text.
abstract final class PilotSlate {
  static const Color shade50 = Color(0xFFF8FAFC);
  static const Color shade100 = Color(0xFFF1F5F9);
  static const Color shade200 = Color(0xFFE2E8F0);
  static const Color shade300 = Color(0xFFCBD5E1);
  static const Color shade400 = Color(0xFF94A3B8);
  static const Color shade500 = Color(0xFF64748B);
  static const Color shade600 = Color(0xFF475569);
  static const Color shade800 = Color(0xFF1E293B);
  static const Color shade900 = Color(0xFF172033);
  static const Color shade950 = Color(0xFF0F172A);
}

/// Semantic surfaces and text per scheme. These are re-derived for dark mode
/// rather than reused verbatim, because a hex that clears AA on white does not
/// clear it on the dark canvas.
@immutable
class PilotPalette {
  const PilotPalette({
    required this.canvas,
    required this.paper,
    required this.raised,
    required this.sunken,
    required this.rule,
    required this.controlBorder,
    required this.text,
    required this.muted,
    required this.meta,
    required this.accent,
    required this.selection,
    required this.navigation,
    required this.onNavigation,
    required this.chartSeries,
  });

  final Color canvas;
  final Color paper;
  final Color raised;
  final Color sunken;
  final Color rule;
  final Color controlBorder;
  final Color text;
  final Color muted;
  final Color meta;
  final Color accent;
  final Color selection;
  final Color navigation;
  final Color onNavigation;
  final List<Color> chartSeries;

  static const PilotPalette light = PilotPalette(
    canvas: Color(0xFFF6F7FB),
    paper: Color(0xFFFFFFFF),
    raised: Color(0xFFFFFFFF),
    sunken: PilotSlate.shade50,
    rule: Color(0xFFE4E8F2),
    controlBorder: Color(0xFFC9D1E3),
    text: PilotSlate.shade950,
    muted: PilotSlate.shade600,
    meta: Color(0xFF54627A),
    accent: PilotBrand.shade700,
    selection: PilotBrand.shade50,
    navigation: PilotSlate.shade950,
    onNavigation: Color(0xFFFFFFFF),
    chartSeries: <Color>[
      PilotBrand.shade600,
      Color(0xFF0E7490),
      Color(0xFF15803D),
      Color(0xFF92400E),
      Color(0xFFB42318),
      PilotSlate.shade500,
    ],
  );

  static const PilotPalette dark = PilotPalette(
    canvas: Color(0xFF070B16),
    paper: PilotSlate.shade950,
    raised: Color(0xFF16213C),
    sunken: Color(0xFF0B1222),
    rule: Color(0xFF21304F),
    controlBorder: Color(0xFF31456B),
    text: PilotSlate.shade100,
    muted: Color(0xFFC3CEDF),
    meta: Color(0xFFAEBACE),
    accent: PilotBrand.shade300,
    selection: Color(0xFF1E2A4D),
    navigation: Color(0xFF0B1222),
    onNavigation: PilotSlate.shade100,
    chartSeries: <Color>[
      PilotBrand.shade300,
      Color(0xFF67E8F9),
      Color(0xFF4ADE80),
      Color(0xFFFBBF24),
      Color(0xFFFCA5A5),
      PilotSlate.shade400,
    ],
  );
}

/// Status tones, matching the `--wcp-tone-*` variables. A tone is only ever used
/// to say something about data, never as decoration, and never as the only
/// carrier of meaning (the label travels with it).
@immutable
class ToneColors {
  const ToneColors({required this.background, required this.foreground, required this.border});

  final Color background;
  final Color foreground;
  final Color border;

  static const ToneColors neutralLight =
      ToneColors(background: Color(0xFFF1F4F9), foreground: PilotSlate.shade600, border: Color(0xFFDCE2EE));
  static const ToneColors infoLight =
      ToneColors(background: Color(0xFFECF6F9), foreground: Color(0xFF0E7490), border: Color(0xFFBFDCE6));
  static const ToneColors successLight =
      ToneColors(background: Color(0xFFEEF8F1), foreground: Color(0xFF15803D), border: Color(0xFFBFDFC9));
  static const ToneColors warningLight =
      ToneColors(background: Color(0xFFFEF6E7), foreground: Color(0xFF92400E), border: Color(0xFFEFD9AF));
  static const ToneColors errorLight =
      ToneColors(background: Color(0xFFFEF1F0), foreground: Color(0xFFB42318), border: Color(0xFFF2C8C4));

  static const ToneColors neutralDark =
      ToneColors(background: Color(0xFF18213A), foreground: Color(0xFFC3CEDF), border: Color(0xFF2A3A5E));
  static const ToneColors infoDark =
      ToneColors(background: Color(0xFF0E2A33), foreground: Color(0xFF67E8F9), border: Color(0xFF1D4453));
  static const ToneColors successDark =
      ToneColors(background: Color(0xFF12291D), foreground: Color(0xFF4ADE80), border: Color(0xFF1D4630));
  static const ToneColors warningDark =
      ToneColors(background: Color(0xFF2E2511), foreground: Color(0xFFFBBF24), border: Color(0xFF4B3A17));
  static const ToneColors errorDark =
      ToneColors(background: Color(0xFF331B22), foreground: Color(0xFFFCA5A5), border: Color(0xFF5A2A2C));
}

@immutable
class PilotTones extends ThemeExtension<PilotTones> {
  const PilotTones({
    required this.neutral,
    required this.info,
    required this.success,
    required this.warning,
    required this.error,
  });

  final ToneColors neutral;
  final ToneColors info;
  final ToneColors success;
  final ToneColors warning;
  final ToneColors error;

  static const PilotTones light = PilotTones(
    neutral: ToneColors.neutralLight,
    info: ToneColors.infoLight,
    success: ToneColors.successLight,
    warning: ToneColors.warningLight,
    error: ToneColors.errorLight,
  );

  static const PilotTones dark = PilotTones(
    neutral: ToneColors.neutralDark,
    info: ToneColors.infoDark,
    success: ToneColors.successDark,
    warning: ToneColors.warningDark,
    error: ToneColors.errorDark,
  );

  ToneColors byName(String tone) {
    switch (tone) {
      case 'info':
        return info;
      case 'success':
        return success;
      case 'warning':
        return warning;
      case 'error':
        return error;
      default:
        return neutral;
    }
  }

  @override
  PilotTones copyWith({
    ToneColors? neutral,
    ToneColors? info,
    ToneColors? success,
    ToneColors? warning,
    ToneColors? error,
  }) =>
      PilotTones(
        neutral: neutral ?? this.neutral,
        info: info ?? this.info,
        success: success ?? this.success,
        warning: warning ?? this.warning,
        error: error ?? this.error,
      );

  @override
  PilotTones lerp(ThemeExtension<PilotTones>? other, double t) {
    if (other is! PilotTones) {
      return this;
    }
    return this;
  }
}

/// 4pt spacing rhythm.
abstract final class PilotSpace {
  static const double xxs = 2;
  static const double xs = 4;
  static const double sm = 8;
  static const double md = 12;
  static const double lg = 16;
  static const double xl = 20;
  static const double xxl = 24;
  static const double xxxl = 32;
}

/// One radius per component kind; two never mix inside one component.
abstract final class PilotRadius {
  static const double xs = 4;
  static const double sm = 6;
  static const double md = 8;
  static const double overlay = 10;
  static const double lg = 12;
  static const double pill = 999;
}

/// Type scale at 1:1. Nothing a user must read is set below 11.5 sp.
abstract final class PilotType {
  static const double h1 = 22;
  static const double h2 = 17;
  static const double h3 = 14.5;
  static const double label = 13.5;
  static const double body = 12.5;
  static const double meta = 11.5;
  static const double micro = 10.5;
  static const double figureXl = 26;
  static const double figure = 15;
  static const double touchTarget = 48;
}

/// Vertical gaps as const widgets, so a call site reads `PilotGaps.lg` instead of
/// inventing a number.
abstract final class PilotGaps {
  static const Widget xxs = SizedBox(height: PilotSpace.xxs);
  static const Widget xs = SizedBox(height: PilotSpace.xs);
  static const Widget sm = SizedBox(height: PilotSpace.sm);
  static const Widget md = SizedBox(height: PilotSpace.md);
  static const Widget lg = SizedBox(height: PilotSpace.lg);
  static const Widget xl = SizedBox(height: PilotSpace.xl);
  static const Widget xxl = SizedBox(height: PilotSpace.xxl);

  static const Widget inlineXs = SizedBox(width: PilotSpace.xs);
  static const Widget inlineSm = SizedBox(width: PilotSpace.sm);
  static const Widget inlineMd = SizedBox(width: PilotSpace.md);
}

/// The three waypoints the layout responds to.
abstract final class PilotBreakpoints {
  /// Below this width the pilot is a phone with two KPI columns.
  static const double tablet = 600;

  /// Two-column navigation rail instead of a bottom bar.
  static const double wide = 900;

  /// A very narrow phone (or a large text scale) drops to one KPI column.
  static const double narrow = 360;
}
