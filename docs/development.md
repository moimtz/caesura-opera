# Development

For whoever changes the code. The layout is in the root `README.md`, and each part has its own README:
[app](../app/README.md), [engine](../engine/README.md), [analysis](../analysis/README.md),
[shared](../shared/README.md).

## Where each change goes

- **Rules** (naming, LRC, export): in `engine/`. The app only calls them.
- **Contracts between parts**: in `shared/contracts/`. If you change an engine route or an analysis task, update
  `api.md` or `analysis_tasks.md`. If a rule has a port in the app, add its cases to the shared `*_cases.json`,
  which both the Python and the Dart tests read.
- **Conventions** (folder and file names, tags): in `shared/data/conventions/`, not in code.
- **App texts**: in English in the code, with `tr('...')`; the Spanish translation goes in
  `app/lib/core/l10n_es.dart`.

## Tests

All of them must pass before a release; CI runs them on every push.

| Part | How (Git Bash) |
|---|---|
| Engine | in `engine`, with its `.venv` active: `python -m pytest -q` |
| Analysis | in `analysis`, with its `.venv` active: `python -m pytest -q` |
| App | in `app`: `flutter analyze` and `flutter test` |

## Branches and versions

- One branch per phase of the roadmap (`docs/TODO.md`), with a simple name (`contracts`, `naming`, `lrc`…).
- Versions follow semantic versioning: new features = minor, only fixes = patch. The version must be the same in
  `app/pubspec.yaml`, `kAppVersion` (`app/lib/core/theme.dart`), `engine/pyproject.toml`,
  `caesura_engine.__version__` and `caesura_analysis.__version__`.
- The changes of each version are described in `docs/changes/<version>.md`.

## Test data

Commercial recordings never go to the repository (`data/` and audio files are ignored). CI uses synthetic
excerpts or freely licensed recordings.
