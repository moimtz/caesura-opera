import 'dart:ui' show PlatformDispatcher;

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'i18n.dart';
import 'score.dart';
import 'theme.dart';

/// State of the whole app that outlives a screen: the look (mode and palette) and the interface language.
/// Saved in the user's preferences (keys 'theme', 'palette', 'ui_lang').
class AppState extends ChangeNotifier {
  SharedPreferences? _prefs;

  /// System (follows Windows), Light or Dark. System by default.
  ThemeMode themeMode = ThemeMode.system;
  AppPalette palette = defaultPalette;

  /// Folders: the engine (empty = found next to the app), the library (its people make the authority list
  /// of names) and the usual export destination.
  String engineFolder = '';
  String libraryFolder = '';
  String exportFolder = '';

  /// How the score goes with the recording.
  ScoreFollow scoreFollow = ScoreFollow.bar;

  Future<void> init() async {
    final prefs = _prefs = await SharedPreferences.getInstance();
    themeMode = ThemeMode.values.firstWhere((m) => m.name == prefs.getString('theme'), orElse: () => ThemeMode.system);
    palette = paletteById(prefs.getString('palette'));
    engineFolder = prefs.getString('engine_folder') ?? '';
    libraryFolder = prefs.getString('library_folder') ?? '';
    exportFolder = prefs.getString('export_folder') ?? '';
    scoreFollow = ScoreFollow.values.firstWhere((f) => f.name == prefs.getString('score_follow'), orElse: () => ScoreFollow.bar);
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

  Future<void> setScoreFollow(ScoreFollow f) async {
    scoreFollow = f;
    notifyListeners();
    await _prefs?.setString('score_follow', f.name);
  }

  Future<void> setFolder(String key, String path) async {
    switch (key) {
      case 'engine_folder':
        engineFolder = path;
      case 'library_folder':
        libraryFolder = path;
      case 'export_folder':
        exportFolder = path;
      default:
        throw ArgumentError(key);
    }
    notifyListeners();
    await _prefs?.setString(key, path);
  }

  Future<void> setLanguage(String code) async {
    setUiLang(code);
    notifyListeners();
    await _prefs?.setString('ui_lang', uiLang);
  }
}
