# app/

The Flutter app (Windows first; Android planned). It shows and edits; every rule (naming, LRC, export) lives in
the engine, which the app calls.

```
app/
├── lib/
│   ├── main.dart
│   ├── core/            theme.dart (sizes, palettes, light/dark), app_state.dart (mode, palette, language,
│   │                    saved in the preferences), i18n.dart + l10n_es.dart (texts), genres.dart
│   └── screens/         home.dart (genre selector), opera.dart (three panes 20 / 40 / 40), settings.dart
├── test/                ui_test.dart (screens in English and Spanish, light and dark), shared_data_test.dart
└── windows/             Flutter's Windows runner
```

## Look

Every size, space and colour is a constant in `lib/core/theme.dart`. Each palette has a light and a dark
version; the mode (System, Light, Dark) is chosen apart in Settings and is **System** by default, so the app
follows Windows.

## Texts

Texts are written in English in the code with `tr('...')`; the Spanish table is `lib/core/l10n_es.dart`. A text
missing from the table is shown in English.

## Run and test

```bash
cd app
flutter pub get
flutter analyze
flutter test
flutter run -d windows
```
