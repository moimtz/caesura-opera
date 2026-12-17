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
- A project is one file, `<name>.csra`, with everything inside: an SQLite database with `project.json`, the cover, the bars of
  the score in time, the recording and the score as they were given (of a video, only its sound). The paths of the project
  are those of the original files while they are where they were; else the engine takes them out of the project into the
  cache, and answers with those paths. The first projects (ZIP files without the recording) are converted when they are opened.
  It is opened (or created) once
  per engine run; the answer gives its `<id>` (12 hex characters, from the file's path), used in every other route.
- Pictures of the audio (overview, tiles) are cached in the user's cache folder (`%LOCALAPPDATA%\\caesura-opera\\cache`),
  keyed by the audio's hashes, not in the project. After the engine restarts, the app opens it again.

The engine is started by the app when it is not running, without a console window:
`pythonw.exe -m caesura_engine serve --parent <app pid> --log <engine>/logs/engine.log`. The app calls
`POST /shutdown` when it closes; with `--parent` the engine also stops by itself if the app ends abruptly. If the
engine stops answering during use, the app starts it again and reopens the project.

### `POST /shutdown`

**200** `{"stopping": true}`; the engine exits a moment later.

### `POST /inspect`

What audio files already say, before a project exists (the New project dialog): `{"audio": [paths], "library":
"<library root>"}` → `{"values": {title, composer, artist, orchestra, album}, "suggestions": {composer, artist}
(their library form, when different), "duration": seconds, "files": n, "cover": "<path of the cover>" | null}`.
The cover is the picture inside the first file, else a `cover.jpg` / `folder.jpg` next to it.

## Health

### `GET /health`

```json
{"version": "0.1.0", "ffmpeg": true, "analysis": {"installed": true}}
```

## Projects

### `POST /projects`

Creates a project from its inputs; the engine hashes the files, reads the audio durations and the audio's own
tags, and writes `project.json` with the starting values (`source: default` or `tags`).

```json
{"path": "D:/Work/Don Giovanni.csra", "genre": "opera", "language": "it",
 "audio": ["D:/Rips/DG-1.flac", "D:/Rips/DG-2.flac"], "score": "D:/Scores/DG full score.pdf",
 "libretto": null, "translations": [], "cover": "D:/Rips/cover.jpg"}
```

The body may also carry `artist` and `orchestra`; the cover is stored inside the project file.

**201** `{"id": "<id>", "project": {...}}` (the project as in `project.schema.json`).

### `POST /projects/open`

`{"path": "D:/Work/Don Giovanni.csra"}` → **200** `{"id": "<id>", "project": {...}}`; **404** when the file does not
exist.

### `GET /projects/<id>`

**200** the project.

### `PUT /projects/<id>`

The whole project as edited by the app, with the `revision` it was read at. Every value the user changed must
carry `source: manual`. **200** the saved project with its new `revision`; **409** when someone (an analysis
result) saved in between: the app reloads and re-applies its change.

### `POST /projects/<id>/edit`

One edit of the cuts or fields, with the `revision` the app edited; the engine applies it (every value it sets
gets `source: manual`), saves and answers with the new project. **400** `bad_edit` with a reason (the app shows
it); **409** when the revision is old.

| `op` | Fields | Effect |
|---|---|---|
| `start_manual` | | A project without sections gets one: the whole work, in act I |
| `split` | `section`, `time` | Cuts the section at `time`; the second part is a new section of the same number |
| `merge_next` | `section` | Joins the section with the next one of its act |
| `move_cut` | `section`, `edge` (`start` \| `end`), `time` | Moves a cut; a neighbour touching it moves too |
| `set_number` | `section`, `label` | Its number ('IV', 'Xb' or none); consecutive sections with the same label form one number |
| `new_act` | `section` | This section and the next ones of its act start the next act |
| `set_section` | `section`, `fields` | `kind`, `incipit`, `tempo_marking`, `title`, `characters` |
| `set_work` | `fields` | `title`, `composer`, `language` (the sung one); tags `album`, `artist`, `orchestra`, `genre` (empty = back to the suggestion); `naming`, `export` options |
| `set_singers` | `section`, `names` | The singers by name; a new name joins the cast |
| `set_cast` | `cast` | The whole cast in order: `[{name, possessive?, lrc_label?}]` (ids are made from the names) |

With `"snap": true`, the `time` of `split` and `move_cut` goes to the pause beside it (1.5 s to each side), if there is one:
for the cuts made on the score, whose bars are timed to half a second.

Sections are never shorter than half a second.

### `POST /projects/<id>/cover`

`{"path": "<image>"}` stores the image inside the project file as its cover; `{"path": null}` removes it.
**200** the project. `GET /projects/<id>/cover` answers the image (404 without a cover).

### `GET /complete?kind=<kind>&q=<text>&library=<library root>`

Completions of what the user types: `{"matches": [...]}`, best first. `kind`: `people`, `orchestras`, `works`
(what the library already spells: person folders and tags, the orchestra in album tags, work folders), `tempos`,
`genres`. For `people`, a name that is not in the library gets its `SURNAME, Name` form.

### `POST /projects/<id>/labels`

`{"path": "D:/Work/DG labels.txt"}`: replaces the sections with those of an Audacity label file (rules in
`engine/caesura_engine/project/labels.py`). **200** the project.

### `POST /projects/<id>/import-text`

`{"path": "...txt", "role": "libretto" | "translation", "language": "es"}`: reads the text, aligns it with the
phrases (one line per phrase, blank lines between sections) and stores it with `source: file`. **200** the
project.

## Audio views

Playback: the app plays the input files itself (same PC), one after the other, using their `offset`.

### `GET /projects/<id>/audio/overview`

RMS energy of the whole work for the overview bar: `{"hop": 0.5, "rms": [0.01, 0.2, ...]}` (one value per `hop`
seconds, 0–1).

### `GET /projects/<id>/audio/playable`

`{"files": ["<path>", ...]}`: the files that the app plays, one for each input. They are the same files, except for the formats
that the player of Windows does not open (Opus, Vorbis): those are converted without loss to the cache the first time, about a
minute for an opera.

### `GET /projects/<id>/audio/tiles/<layer>/<zoom>/<index>.png`

One image tile of a view of the audio, cached by the audio's hash.

- `layer`: `spectrogram` (log-frequency, C1–C8) or `waveform`.
- `zoom`: seconds per tile (`2`, `8`, `30`, `120`, `600`, `2400`; the last ones show a whole act or work); `index`:
  tile number from the start of the work.
- Each tile is 512 px wide; the spectrogram is 168 rows (C1–C8, a quarter tone each), the waveform 128.
- Planned: `chroma` and `voice` (spectrogram of the separated voice, after `lyrics_align`).

## Naming, tags and lyrics

### `GET /projects/<id>/naming`

The final names of every section, in order: `[{"section": "<id>", "title": "...", "path": "...",
"track": 11, "warnings": ["..."]}]`. Paths are relative to the export destination.

### `GET /projects/<id>/tags/suggestions`

`{"album": {"value": "...", "source": "...", "confidence": 0.9}, "artist": {...}, "composer": {...},
"genre": {...}}`: suggestions for `WorkTags` (D17). Nothing is saved until the app sends the accepted values in
a `PUT`.

### `GET /people?q=<text>`

Names from the authority list (built from the library folder in the engine's settings): `{"people":
["KARAJAN, Herbert von", ...], "proposal": "KARAJAN, Herbert von"}`. `proposal` is the `SURNAME, Name` form of
`q` when it is not in the list.

### `GET /projects/<id>/sections/<id>/lrc?languages=it,es`

The section's `.lrc` text (`text/plain; charset=utf-8`), exactly as the export writes it (`lrc.md`).

## Export

### `POST /projects/<id>/export`

`{"destination": "...", "options": {ExportOptions}, "dry_run": true | false, "decisions": {"<section>": "overwrite" | "skip"}}`.

- With `dry_run`, nothing is written: **200** `{"files": [{"path": "...", "exists": true, "action": "ask"}],
  "warnings": [...]}` (the preview tree).
- Without it: **202** `{"job": "<id>"}`; the files are written by a job (below). Files that already exist need a
  decision (or `if_exists` in the options), else **400** `files_exist`.

## The score

### `GET /projects/<id>/score`

`{"pages": 496, "edits": 2, "bars": [[time, page, left, top, right, bottom, corrected], ...]}`: every bar in order, and when it
sounds (pages from 1, sides as shares of the page; `time` is null if it was not heard, `corrected` is 1 if its time was set by
hand). `bars` is empty until the recording has been followed on this score (by the automatic cuts or by `follow`); it is kept in
the project file. **404** `no_score` or `score_missing` (the PDF was moved).

### `POST /projects/<id>/score`

`{"path": "<PDF>"}` sets the score. **200** the project.

### `POST /projects/<id>/score/bars`

Corrects a bar, found by a point of its page: `{"op": ..., "page": 84, "x": 0.4, "y": 0.2}`. **200** `{"bars": [...], "edits": n}`;
**400** `bad_edit` with a reason. The corrections are kept apart from the bars and outlive a new analysis of the same score.

| `op` | Effect |
|---|---|
| `time` (with `time`) | The bar begins at that moment; those near it move with it, less the further they are |
| `split` | There is a barline at that point |
| `join` | There is no barline between that bar and the next one of its system |
| `undo`, `clear` | Takes away the last correction, or all |

### `GET /projects/<id>/score/pages/<n>.png`

The picture of a page. The next ones are drawn at the same time, so that turning the page is immediate.

### The catalogue

Before it follows or cuts, the engine asks MusicBrainz for the parts of the opera (title and composer are all that is sent) and
keeps the answer in the project. It asks again only if the title or the composer change. Without the network, or without the
opera, everything goes on as before. `CAESURA_OFFLINE=1` forbids it.

### `POST /projects/<id>/follow`

Finds the bar that sounds at each moment without touching the cuts or the revision: **202** `{"job": "..."}`. **409** `busy`. The
app asks for it by itself when a project with a score is created. The automatic cuts stop it and take its place.

## Analyses and jobs

### `POST /projects/<id>/auto`

Automatic cuts and names (`score_cuts` in `analysis_tasks.md`), as a job.

`{"score": "<PDF>" | null, "replace": false}` -> **202** `{"job": "..."}`. `score` is kept in the project, so it is sent once.
While it works, `message` tells the step (`score page 150 of 431`). At the end the project has the new sections, each value with
its source and confidence (the start of a section also `why` it is cut there), and the job's `result` is `{"sections": 74, "used_score": true}`.

- **400** `has_cuts`: there are cuts made by hand and `replace` is false. **400** `bad_input`: the score is not a PDF.
- **409** `busy`: one at a time.

### `GET /jobs/<id>`

```json
{"id": "...", "kind": "analyze", "status": "running", "step": "chroma_align", "progress": 0.42,
 "message": "Aligning Atto II", "error": null}
```

`status`: `queued`, `running`, `done`, `error` or `cancelled`. `progress` is 0–1 for the whole job.

### `DELETE /jobs/<id>`

Cancels a job: **200** when cancelled or already finished.
