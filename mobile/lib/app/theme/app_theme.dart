/// Light and dark themes built from the pilot's design tokens.
library;

import 'package:flutter/material.dart';

import 'design_tokens.dart';

abstract final class PilotTheme {
  static ThemeData light() => _build(PilotPalette.light, PilotTones.light, Brightness.light);

  static ThemeData dark() => _build(PilotPalette.dark, PilotTones.dark, Brightness.dark);

  static PilotPalette paletteOf(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark ? PilotPalette.dark : PilotPalette.light;

  static PilotTones tonesOf(BuildContext context) =>
      Theme.of(context).extension<PilotTones>() ?? PilotTones.light;

  static ThemeData _build(PilotPalette palette, PilotTones tones, Brightness brightness) {
    final base = ThemeData(
      useMaterial3: true,
      brightness: brightness,
      // Built from one seed and then corrected with the design tokens, so the
      // pilot never depends on a version-specific `ColorScheme.fromSeed`
      // parameter list.
      colorScheme: ColorScheme.fromSeed(
        seedColor: PilotBrand.shade600,
        brightness: brightness,
      ).copyWith(
        primary: palette.accent,
        surface: palette.paper,
        error: tones.error.foreground,
      ),
      scaffoldBackgroundColor: palette.canvas,
      canvasColor: palette.canvas,
      dividerColor: palette.rule,
      splashFactory: NoSplash.splashFactory,
      visualDensity: VisualDensity.standard,
      materialTapTargetSize: MaterialTapTargetSize.padded,
    );

    final textTheme = base.textTheme.copyWith(
      headlineSmall: base.textTheme.headlineSmall?.copyWith(
        fontSize: PilotType.h1,
        fontWeight: FontWeight.w700,
        color: palette.text,
      ),
      titleLarge: base.textTheme.titleLarge?.copyWith(
        fontSize: PilotType.h2,
        fontWeight: FontWeight.w700,
        color: palette.text,
      ),
      titleMedium: base.textTheme.titleMedium?.copyWith(
        fontSize: PilotType.h3,
        fontWeight: FontWeight.w600,
        color: palette.text,
      ),
      bodyLarge: base.textTheme.bodyLarge?.copyWith(fontSize: PilotType.label, color: palette.text),
      bodyMedium: base.textTheme.bodyMedium?.copyWith(fontSize: PilotType.body, color: palette.text),
      bodySmall: base.textTheme.bodySmall?.copyWith(fontSize: PilotType.meta, color: palette.muted),
      labelSmall: base.textTheme.labelSmall?.copyWith(fontSize: PilotType.micro, color: palette.meta),
      labelLarge: base.textTheme.labelLarge?.copyWith(fontSize: PilotType.label, color: palette.text),
    );

    return base.copyWith(
      textTheme: textTheme,
      extensions: <ThemeExtension<dynamic>>[tones],
      appBarTheme: AppBarTheme(
        backgroundColor: palette.navigation,
        foregroundColor: palette.onNavigation,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: TextStyle(
          fontSize: PilotType.h3,
          fontWeight: FontWeight.w600,
          color: palette.onNavigation,
        ),
      ),
      dividerTheme: DividerThemeData(color: palette.rule, thickness: 1, space: 1),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: palette.paper,
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: PilotSpace.md,
          vertical: PilotSpace.md,
        ),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(PilotRadius.sm),
          borderSide: BorderSide(color: palette.controlBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(PilotRadius.sm),
          borderSide: BorderSide(color: palette.controlBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(PilotRadius.sm),
          borderSide: BorderSide(color: palette.accent, width: 1.5),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(PilotRadius.sm),
          borderSide: BorderSide(color: tones.error.foreground),
        ),
        labelStyle: TextStyle(fontSize: PilotType.label, color: palette.muted),
        hintStyle: TextStyle(fontSize: PilotType.label, color: palette.meta),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          minimumSize: const Size(0, PilotType.touchTarget),
          backgroundColor: palette.accent,
          foregroundColor: brightness == Brightness.dark ? PilotPalette.dark.canvas : Colors.white,
          textStyle: const TextStyle(fontSize: PilotType.label, fontWeight: FontWeight.w600),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(PilotRadius.sm)),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          minimumSize: const Size(0, PilotType.touchTarget),
          foregroundColor: palette.accent,
          side: BorderSide(color: palette.controlBorder),
          textStyle: const TextStyle(fontSize: PilotType.label, fontWeight: FontWeight.w600),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(PilotRadius.sm)),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          minimumSize: const Size(0, PilotType.touchTarget),
          foregroundColor: palette.accent,
          textStyle: const TextStyle(fontSize: PilotType.label, fontWeight: FontWeight.w600),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(PilotRadius.sm)),
        ),
      ),
      chipTheme: base.chipTheme.copyWith(
        backgroundColor: palette.sunken,
        selectedColor: palette.selection,
        side: BorderSide(color: palette.rule),
        labelStyle: TextStyle(fontSize: PilotType.label, color: palette.text),
        padding: const EdgeInsets.symmetric(horizontal: PilotSpace.sm, vertical: PilotSpace.xs),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(PilotRadius.pill)),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: palette.paper,
        surfaceTintColor: Colors.transparent,
        indicatorColor: palette.selection,
        labelTextStyle: WidgetStateProperty.all(
          TextStyle(fontSize: PilotType.meta, fontWeight: FontWeight.w600, color: palette.text),
        ),
        iconTheme: WidgetStateProperty.resolveWith((Set<WidgetState> states) {
          final selected = states.contains(WidgetState.selected);
          return IconThemeData(size: 22, color: selected ? palette.accent : palette.muted);
        }),
        height: 68,
      ),
      navigationRailTheme: NavigationRailThemeData(
        backgroundColor: palette.navigation,
        indicatorColor: palette.selection,
        selectedIconTheme: IconThemeData(color: palette.onNavigation),
        unselectedIconTheme: IconThemeData(color: palette.meta),
        selectedLabelTextStyle: TextStyle(
          fontSize: PilotType.meta,
          fontWeight: FontWeight.w700,
          color: palette.onNavigation,
        ),
        unselectedLabelTextStyle: TextStyle(
          fontSize: PilotType.meta,
          color: palette.meta,
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: palette.text,
        contentTextStyle: TextStyle(fontSize: PilotType.label, color: palette.paper),
        behavior: SnackBarBehavior.floating,
      ),
      progressIndicatorTheme: ProgressIndicatorThemeData(color: palette.accent),
      listTileTheme: ListTileThemeData(
        iconColor: palette.muted,
        textColor: palette.text,
        minVerticalPadding: PilotSpace.sm,
      ),
      bottomSheetTheme: BottomSheetThemeData(
        backgroundColor: palette.paper,
        surfaceTintColor: Colors.transparent,
        shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(PilotRadius.lg)),
        ),
      ),
      tooltipTheme: TooltipThemeData(
        textStyle: TextStyle(fontSize: PilotType.meta, color: palette.paper),
        decoration: BoxDecoration(
          color: palette.text,
          borderRadius: BorderRadius.circular(PilotRadius.xs),
        ),
      ),
    );
  }
}
