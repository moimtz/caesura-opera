# Analysis service contract

The engine (`engine/caesura_engine/analysis_client.py`) talks to the analysis service
(`analysis/caesura_analysis/service/`) over HTTP. Both run on the same PC. The service listens only on
`127.0.0.1:8781` (`CAESURA_ANALYSIS_PORT`). Bodies are JSON (64 KB at most). Files are not sent: a request carries
the **path** of a file that both programs can read, and its SHA-256, which keys the service's cache.

The service runs **one job at a time** from a queue, because the CPU and the GPU are shared. Each task loads its
models with its first job and frees them after some idle minutes.

## Routes

### `GET /health`

```json
{"ready": true, "loaded": ["lyrics_align"], "error": null, "queue": 0,
 "tasks": ["score_structure", "score_text", "omr", "chroma_align", "lyrics_align", "boundary_snap", "translate"],
 "device": {"mode": "auto", "device": "cuda:0", "reason": "GPU free", "gpu": {"name": "...", "free_gb": 5.1}}}
```

### `GET /tasks`

`{"tasks": [{"name": "lyrics_align", "description": "...", "gpu_memory_gb": 3.0, "runs_on_cpu": true}]}`

### `POST /tasks/<task>`

The task's payload (below) plus an optional `meta` object, returned unchanged with the job.

- **202** `{"job": "<16 hex chars>"}`.
- **404** unknown task; **400** a `path` that does not exist or a body that is not valid JSON; **503** the
  service could not start.

### `GET /jobs/<id>`

```json
{"id": "...", "task": "chroma_align", "status": "running", "position": 0, "progress": 0.35,
 "message": "DTW, level 2 of 3", "meta": {}}
```

- `status`: `queued`, `running`, `done`, `error` or `cancelled`; `position` 1 = next, 0 = running or finished.
- When finished: `result` or `error`, `seconds`, `device`.
- Finished jobs are forgotten after an hour (then 404).

### `DELETE /jobs/<id>`

Cancels a queued job, or asks a running one to stop at its next checkpoint. **200**.

## Shared shapes

- `Value`: `{"value": ..., "confidence": 0–1, "detail": "..."}`. The engine adds `source` (the task's name)
  when it merges the result into the project.
- `ScoreRef`: `{"page": 112, "system": 2, "staff": 7}` (1-based).
- `Audio`: `{"files": [{"path": "...", "sha256": "...", "offset": 0.0}]}` — the work timeline.
- `Score`: `{"path": "...", "sha256": "...", "format": "pdf" | "musicxml"}` — the **full orchestral score**.

## Tasks

### `score_structure`

The work's structure read from the full score's front matter, as a musician would: the title page (title and
composer as printed), the cast list, and the table of contents. Music pages (with staves) are skipped. OCR:
Tesseract (`ita+deu`), cached per page.

| Payload | Result |
|---|---|
| `{"score": Score}` | see below |

```json
{"work": {"title": "Don Giovanni", "composer": "Wolfgango MOZART"},
 "cast": [{"name": "Donna Anna", "lrc_label": "D. ANNA", "printed": "D. Anna"}],
 "toc_pages": [21, 22],
 "acts": [{"index": 1, "numbers": [{"label": "IV", "heading": "Aria di Lep.", "sections": [
   {"kind": "aria", "incipit": "Madamina, il catalogo è questo", "tempo_marking": null,
    "characters": ["Leporello"], "translation": "Meine Gnäd'ge, darin hab' ich verzeichnet",
    "printed_page": 62, "pdf_page": 82, "confidence": 0.95}]}]}]}
```

- Recitatives are kept in the number they follow, as the table of contents prints them; a number read twice in a
  row gets the next letter (10b, 8c), since OCR misses the small letters.
- `pdf_page` is the printed page plus the offset found from the first music page (to be checked on the pages).
- The appendix (Anhang, Appendice) is left out.

### `score_text`

The sung text under the vocal staves (identified by their labels), also the second language of a bilingual
edition.

| Payload | Result |
|---|---|
| `{"score": Score, "cast": [...], "pages": [12, 40] \| null}` | `{"lines": [{"character": "donna_anna", "text": {"it": Value, "de": Value}, "score_ref": ScoreRef}]}` in score order |

### `omr`

Optical music recognition of the full score, with transposing instruments brought to sounding pitch.

| Payload | Result |
|---|---|
| `{"score": Score, "pages": [12, 40] \| null}` | `{"musicxml": "<path in the service cache>", "measures": [{"page": 12, "system": 1, "measure": 1}], "warnings": [...]}` |

### `chroma_align`

Score–audio synchronisation (chromagrams + multiscale DTW) over the whole work.

| Payload | Result |
|---|---|
| `{"audio": Audio, "musicxml": "<path>", "anchors": [{"measure": 1, "time": 0.0}]}` | `{"map": [{"measure": 1, "time": 0.0, "confidence": 0.9}], "section_starts": [{"score_ref": ScoreRef, "time": Value}]}` |

`anchors` are optional cuts already fixed by the user (`source: manual`), which the alignment must respect.

### `template_cuts`

The sections of a recording already cut, found in another recording of the same work (audio to audio; no score).
What exists in only one of them (applause, a number left out) is skipped.

| Payload | Result |
|---|---|
| `{"template": {"files": [...], "sections": [{"title": "...", "start": 0.0, "end": 61.2}]}, "files": [{"path": "...", "duration": 10822.3}]}` | `{"sections": [{"title": "...", "found": true, "start": 3.1, "end": 70.4, "confidence": 0.93, "share": 0.97}], "extra": [{"start": 668.0, "end": 689.0}], "shift": 0}` |

`share`: how much of the section sounds in the new recording (under 0.3 it is not found). Confidence under 0.4 should
be looked at. `extra`: long stretches of the new recording with no place in the template. `shift`: semitones the new recording was
moved to match it.

### `lyrics_align`

Voice separation, transcription with word timings and fuzzy matching with the known text.

| Payload | Result |
|---|---|
| `{"audio": Audio, "start": 120.0, "end": 410.5, "language": "it", "lines": [{"character": "...", "text": "..."}]}` | `{"phrases": [{"character": "...", "start": Value, "end": Value, "text": "...", "matched": 0.93}], "voice_stem": "<path in the service cache>"}` |

### `boundary_snap`

Moves each proposed cut to the nearest silence, applause or attack (within `window` seconds; at the attack in
*attacca* passages).

| Payload | Result |
|---|---|
| `{"audio": Audio, "cuts": [{"time": 410.5, "attacca": false}], "window": 2.0}` | `{"cuts": [{"time": Value, "reason": "silence" \| "applause" \| "attack"}]}` |

### `translate` (optional)

| Payload | Result |
|---|---|
| `{"from": "it", "to": "es", "lines": ["..."], "engine": "local" \| "<name>"}` | `{"lines": [Value]}` — always stored with `source: ai` |

## Adding a task

1. Write `analysis/caesura_analysis/tasks/<name>/` and register it (`caesura_analysis.tasks.register`).
2. Document its payload and result here.
3. In the engine, add the merge of its result into the project (manual values always win).
