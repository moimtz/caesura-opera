import 'dart:ui' show PlatformDispatcher;

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'i18n.dart';
import 'theme.dart';

/// State of the whole app that outlives a screen: the look (mode and palette) and the interface language.
/// Saved in the user's preferences (keys 'theme', 'palette', 'ui_lang').
class AppState extends ChangeNotifier {
  SharedPreferences? _prefs;

  /// System (follows Windows), Light or Dark. System by default.
  ThemeMode themeMode = ThemeMode.system;
  AppPalette palette = defaultPalette;

  Future<void> init() async {
    final prefs = _prefs = await SharedPreferences.getInstance();
    themeMode = ThemeMode.values.firstWhere((m) => m.name == prefs.getString('theme'), orElse: () => ThemeMode.system);
    palette = paletteById(prefs.getString('palette'));
    // the first time, the system's language when the app has it, else English
    setUiLang(prefs.getString('ui_lang') ?? PlatformDispatcher.instance.locale.languageCode);
    notifyListeners();
  }

  Future<void> setTheme(ThemeMode m) async {
    themeMode = m;
    notifyListeners();
    await _prefs?.setString('theme', m.name);
  }

  Future<void> setPalette(AppPalette p) async {
    palette = p;
    notifyListeners();
    await _prefs?.setString('palette', p.id);
  }

  Future<void> setLanguage(String code) async {
    setUiLang(code);
    notifyListeners();
    await _prefs?.setString('ui_lang', uiLang);
  }
}
