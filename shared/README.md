# shared/

What more than one part of the project uses. Nothing here runs on its own.

```
shared/
├── contracts/             how the parts talk to each other
│   ├── api.md                 the engine's local HTTP API (used by the app), 127.0.0.1:8780
│   ├── analysis_tasks.md      what the engine asks of the analysis, and what it answers
│   ├── project.schema.json    the work project (project.json): every value with source and confidence
│   ├── project_example.json   a small valid project (Don Giovanni), checked against the schema by the tests
│   ├── lrc.md                 the rules of the .lrc files
│   ├── lrc_cases.json         LRC cases shared by the Python and the Dart tests
│   └── naming_cases.json      names, tags, tracks and people taken from operas cut by hand
└── data/
    ├── rules.json             what corrects a score that was read, and what divides a piece, each rule with its weight
    ├── terms.json             what the words around the music mean: tempos, characters, players, stage
    ├── languages.json         the languages that can be sung: their usual words and what Tesseract calls them
    ├── instruments.json       the instruments, with the names that scores give them
    ├── genres.json            the genres of the selector and which are active
    └── conventions/           <genre>.<lang>.yaml: naming and tagging rules (opera.it.yaml, and de, en, es, fr; English for any other)
```

## How the parts find it

- **Python** (`engine`, `analysis`): each package's `__init__.py` defines `CONTRACTS_DIR` and `DATA_DIR` from
  the repository root.
- **Dart** (the app): files that the app needs at run time are copied into `app/lib/core/` as constants, and a
  test (`app/test/shared_data_test.dart`) checks that the copy is equal to the file here. Python is the reference.
