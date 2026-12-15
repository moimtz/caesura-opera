# Engine API

The app (`app/lib/core/api.dart`) talks to the engine (`engine/caesura_engine/api/`) over HTTP. Both run on the
same PC: the engine listens only on `127.0.0.1:8780` (`CAESURA_ENGINE_PORT`). Bodies are JSON unless said
otherwise. Files are not uploaded: a request carries the **path** of a file that both programs can read.

The engine owns every rule (project, naming, LRC, export); the app only shows and edits. Heavy analyses are
relayed to the analysis service (`analysis_tasks.md`); the app never calls that service directly.

## Conventions

- Times are seconds (float) on the work timeline, as in `project.schema.json`.
- Errors: `{"error": "<code>", "message": "<English text>"}` with 400 (bad request), 404 (unknown id),
  409 (revision conflict) or 503 (the analysis service is not available). The app translates `<code>`.
- A project is identified by the path of its folder (`<name>.caesura`), URL-encoded as `<project>`.

## Health

### `GET /health`

```json
{"version": "0.1.0", "ffmpeg": true, "analysis": {"reachable": true, "tasks": ["score_structure", "..."]}}
```

## Projects

### `POST /projects`

Creates a project from its inputs; the engine hashes the files, reads the audio durations and the audio's own
tags, and writes `project.json` with the starting values (`source: default` or `tags`).

```json
{"folder": "D:/Work/Don Giovanni.caesura", "genre": "opera", "language": "it",
 "audio": ["D:/Rips/DG-1.flac", "D:/Rips/DG-2.flac"], "score": "D:/Scores/DG full score.pdf",
 "libretto": null, "translations": [], "cover": "D:/Rips/cover.jpg"}
```

**201** the project (as in `project.schema.json`).

### `GET /projects/<project>`

**200** the project.

### `PUT /projects/<project>`

The whole project as edited by the app, with the `revision` it was read at. Every value the user changed must
carry `source: manual`. **200** the saved project with its new `revision`; **409** when someone (an analysis
result) saved in between: the app reloads and re-applies its change.

### `POST /projects/<project>/import-text`

`{"path": "...txt", "role": "libretto" | "translation", "language": "es"}`: reads the text, aligns it with the
phrases (one line per phrase, blank lines between sections) and stores it with `source: file`. **200** the
project.

## Audio views

### `GET /projects/<project>/audio`

The work's audio as one stream (`audio/wav` or the original format), with `Range` support, for playback.

### `GET /projects/<project>/audio/overview`

RMS energy of the whole work for the overview bar: `{"hop": 0.5, "rms": [0.01, 0.2, ...]}` (one value per `hop`
seconds, 0–1).

### `GET /projects/<project>/audio/tiles/<layer>/<zoom>/<index>.png`

One image tile of a view of the audio, cached by the audio's hash.

- `layer`: `spectrogram` (log-frequency, C1–C8), `waveform`, `chroma`, `voice` (spectrogram of the separated
  voice, once `lyrics_align` ran).
- `zoom`: seconds per tile (`2`, `8`, `30`, `120`); `index`: tile number from the start of the work.
- Each tile is 512 px wide; the height is fixed per layer.

## Naming, tags and lyrics

### `GET /projects/<project>/naming`

The final names of every section, in order: `[{"section": "<id>", "title": "...", "path": "...",
"track": 11, "warnings": ["..."]}]`. Paths are relative to the export destination.

### `GET /projects/<project>/tags/suggestions`

`{"album": {"value": "...", "source": "...", "confidence": 0.9}, "artist": {...}, "composer": {...},
"genre": {...}}`: suggestions for `WorkTags` (D17). Nothing is saved until the app sends the accepted values in
a `PUT`.

### `GET /people?q=<text>`

Names from the authority list (built from the library folder in the engine's settings): `{"people":
["KARAJAN, Herbert von", ...], "proposal": "KARAJAN, Herbert von"}`. `proposal` is the `SURNAME, Name` form of
`q` when it is not in the list.

### `GET /projects/<project>/sections/<id>/lrc?languages=it,es`

The section's `.lrc` text (`text/plain; charset=utf-8`), exactly as the export writes it (`lrc.md`).

## Export

### `POST /projects/<project>/export`

The `ExportOptions` of the schema plus `"dry_run": true | false`.

- With `dry_run`, nothing is written: **200** `{"files": [{"path": "...", "exists": true, "action": "ask"}],
  "warnings": [...]}` (the preview tree).
- Without it: **202** `{"job": "<id>"}`; the files are written by a job (below).

## Analyses and jobs

### `POST /projects/<project>/analyze`

`{"tasks": ["score_structure", "score_text", "chroma_align", "lyrics_align", "boundary_snap"]}`: queues the
analyses in that order. The engine sends each one to the analysis service and merges its result into the
project, **never overwriting a value with `source: manual`**. **202** `{"job": "<id>"}`.

### `GET /jobs/<id>`

```json
{"id": "...", "kind": "analyze", "status": "running", "step": "chroma_align", "progress": 0.42,
 "message": "Aligning Atto II", "error": null}
```

`status`: `queued`, `running`, `done`, `error` or `cancelled`. `progress` is 0–1 for the whole job.

### `DELETE /jobs/<id>`

Cancels a job: **200** when cancelled or already finished.
