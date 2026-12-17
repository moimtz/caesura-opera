# Analysis service contract

The analysis (`analysis/`) has its own Python with heavy libraries. The engine does not import it: it runs it as a program
(`engine/caesura_engine/analysis.py`) for each job, one at a time, so its memory is freed at the end and a stopped job leaves
nothing behind. The program reads a JSON, tells its progress line by line, and writes another JSON. Both are on the same PC, so
files are given by their **path**. What takes long (pages read, sound described) is kept in the user's cache folder.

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

### `score_cuts`

Automatic cuts. The recording is followed bar by bar on its full score, and the places to cut are chosen with what is heard
and what the score says there (number, heading, tempo, key, who sings). Without a score only the sound is used.

| Payload | Result |
|---|---|
| `{"files": [{"path": "...", "duration": 10822.3}], "score": {"path": "..."} \| null, "language": "it", "catalogue": [...]}` | `{"acts": [{"index": 1, "numbers": [{"label": "IV", "heading": "N. 4. Aria", "sections": [{"kind": "aria", "incipit": "...", "tempo_marking": null, "singers": ["Leporello"], "start": 1690.2, "end": 2010.0, "confidence": 0.8, "page": 84, "system": 1, "why": [{"rule": "double_meter", "share": 0.66}]}]}]}], "cast": ["Leporello"], "used_score": true, "bars": [[0.0, 23, 0.24, 0.12, 0.31, 0.50]]}` |
| the same with `"follow": true` | only `{"bars": [...]}`: the recording is followed, nothing is cut |

`language`: the sung one; the score is read and its words heard in it (`shared/data/languages.json`, or any Tesseract code).

`catalogue`: what MusicBrainz knows of the opera, asked by the engine, or nothing: `[{"id", "title", "parts": [{"act": 1, "number":
"4", "kind": "Aria", "incipit": "Madamina, il catalogo è questo", "singers": ["Leporello"]}]}]`. The parts are sought in the sung
text, in order. They stand in for the table of contents when the score has none, and tell how words and names are spelt.

The words that are sung are heard with Whisper (`score_cuts/voice.py`) and sought in the text of the score, to correct the place
that the harmony gives. Without it the harmony goes alone. About a tenth of the length of the recording, once for each one.

`bars`: `[time, page, left, top, right, bottom]` of each bar, in order; pages from 1, sides as shares of the page. `time` is null in
the bars that were not heard.

`why`: the rules that speak for the cut (`score_cuts/reasons.py`), the ones that count most first, and the share of the places like
that which were cuts in the operas the app learnt from. Empty when only the trees chose it, and without a score.

Before anything is decided the score is proofread (`score/proofread.py`): clefs and keys that cannot be so are corrected by rules,
each with the weight it was measured to have (`shared/data/rules.json`).

A cut goes where the applause ends; without applause, just after the last chord has died away, inside the pause.

The engine runs it as a program of its own (`python -m caesura_analysis auto --input in.json --output out.json`), which prints a
line of JSON for each step: `{"progress": 0.35, "message": "score page 150 of 431"}`, or `{"error": "..."}`.

`python -m caesura_analysis pages <score.pdf> --pages 84,85` draws pages for the app (300 dpi, straightened, kept in the cache)
and prints `{"count": 496, "files": {"84": "<png>", "85": "<png>"}}`.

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
