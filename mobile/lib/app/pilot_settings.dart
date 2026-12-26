/// User-visible settings that are not business data: theme choice only.
library;

import 'package:flutter/material.dart';

class PilotSettings extends ChangeNotifier {
  PilotSettings({ThemeMode themeMode = ThemeMode.system}) : _themeMode = themeMode;

  ThemeMode _themeMode;

  ThemeMode get themeMode => _themeMode;

  void setThemeMode(ThemeMode mode) {
    if (_themeMode == mode) {
      return;
    }
    _themeMode = mode;
    notifyListeners();
  }

  /// Cycles light → dark → system, which is what the app-bar button does.
  void cycle() {
    switch (_themeMode) {
      case ThemeMode.system:
        setThemeMode(ThemeMode.light);
      case ThemeMode.light:
        setThemeMode(ThemeMode.dark);
      case ThemeMode.dark:
        setThemeMode(ThemeMode.system);
    }
  }

  String get label {
    switch (_themeMode) {
      case ThemeMode.light:
        return 'Light theme';
      case ThemeMode.dark:
        return 'Dark theme';
      case ThemeMode.system:
        return 'System theme';
    }
  }
}
