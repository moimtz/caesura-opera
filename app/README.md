# app/

The Flutter app (Windows first; Android planned). It shows and edits; every rule (naming, LRC, export) lives in
the engine, which the app calls.

```
app/
├── lib/
│   ├── main.dart
│   ├── core/            theme.dart (sizes, version), i18n.dart + l10n_es.dart (texts), genres.dart
│   └── screens/         home.dart (genre selector), opera.dart (three panes 20 / 40 / 40)
├── test/                ui_test.dart (screens in English and Spanish), shared_data_test.dart
└── windows/             Flutter's Windows runner
```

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
