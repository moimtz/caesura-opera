# app/

The Flutter app (Windows first; Android planned). It shows and edits; every rule (naming, LRC, export) lives in
the engine, which the app calls.

```
app/
├── lib/
│   ├── main.dart
│   ├── core/            theme.dart (sizes, palettes, light/dark), app_state.dart (mode, palette, language,
│   │                    saved in the preferences), i18n.dart + l10n_es.dart (texts), genres.dart
│   │                    engine.dart (API client; starts the engine), player.dart (plays the input files),
│   │                    project.dart (reading the project JSON), opera_controller.dart (state of the opera screen)
│   ├── screens/         home.dart (genre selector), opera.dart (three resizable panes), settings.dart
│   └── widgets/         division_tree, audio_navigator, section_panel, work_panel, export and new project dialogs
├── test/                ui_test.dart, opera_test.dart (with a fake engine and player: fakes.dart), shared_data_test.dart
└── windows/             Flutter's Windows runner
```

## Look

Every size, space and colour is a constant in `lib/core/theme.dart`. Each palette has a light and a dark
version; the mode (System, Light, Dark) is chosen apart in Settings and is **System** by default, so the app
follows Windows.

## Texts

Texts are written in English in the code with `tr('...')`; the Spanish table is `lib/core/l10n_es.dart`. A text
missing from the table is shown in English.

## The engine

The opera screen needs the engine (`engine/`). The app starts it by itself when it is not running, from the
engine folder found next to the app (or the one chosen in Settings), with its `.venv`; the engine stops when the
app closes.

## Run and test

```bash
cd app
flutter pub get
flutter analyze
flutter test
flutter run -d windows
```
