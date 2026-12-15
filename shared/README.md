# shared/

What more than one part of the project uses. Nothing here runs on its own.

```
shared/
├── contracts/             how the parts talk to each other (phase 1)
│   ├── api.md                 the engine's local HTTP API (used by the app)
│   ├── analysis_tasks.md      the analysis service's HTTP API (used by the engine)
│   ├── project.schema.json    the work project (project.json)
│   ├── lrc.md                 the rules of the .lrc files
│   ├── lrc_cases.json         LRC cases shared by the Python and the Dart tests
│   └── naming_cases.json      naming cases shared by the Python and the Dart tests
└── data/
    ├── genres.json            the genres of the selector and which are active
    └── conventions/           <genre>.<lang>.yaml: naming and tagging rules
```

## How the parts find it

- **Python** (`engine`, `analysis`): each package's `__init__.py` defines `CONTRACTS_DIR` and `DATA_DIR` from
  the repository root.
- **Dart** (the app): files that the app needs at run time are copied into `app/lib/core/` as constants, and a
  test (`app/test/shared_data_test.dart`) checks that the copy is equal to the file here. Python is the reference.
