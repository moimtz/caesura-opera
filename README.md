# caesura-opera

A score-guided audio sectioner, opera first.

Give it a long recording of a whole work (1–4 hours), its **full orchestral score** (a scanned PDF or MusicXML) and,
optionally, the libretto, a translation and a cover. It proposes where each section starts and ends (overture,
recitatives, arias, ensembles, the tempo movements of a finale), lets you correct every cut and every line of
text, and exports:

- **one audio file per section**, in a tidy folder tree, with suggested ID3 tags that you confirm;
- **one `.lrc` per audio file**, next to it, showing who sings what in real time (ensembles included), in one or
  several languages.

Nothing else is written to your library: the editing state lives in a separate work project.

> **Status (December 2026, v0.1.0):** project skeleton. The three parts build and test, the app opens the
> genre selector and the empty opera screen. See [Roadmap](#roadmap).

---

## Table of contents

- [How it works](#how-it-works)
- [Design principles](#design-principles)
- [Repository layout](#repository-layout)
- [Getting started](#getting-started)
- [Roadmap](#roadmap)

---

## How it works

1. **Structure from the score.** The table of contents and the headings of the full score give the acts, the
   numbers and their sections, with their kind (aria, recitative, duet, chorus, finale movements…). The staff
   labels at the start of each system tell the vocal staves from the instruments; OCR reads the text under the
   vocal staves only (also a second language, when printed); optical music recognition reads the notes, with
   transposing instruments brought to sounding pitch.
2. **Alignment with the recording.** Score and audio are turned into chromagrams and aligned with multiscale
   dynamic time warping over the whole work. A full score holds all the harmony that sounds, so its chroma is
   close to the recording's. Secco recitatives, where harmony says little, are aligned by their
   words: the voice is separated from the orchestra, transcribed with word timings, and matched to the text.
3. **Cuts.** Each boundary is snapped to the nearest silence, applause or attack. Every cut keeps its confidence,
   so the review starts with the doubtful ones.
4. **Review.** A three-pane screen (tree of divisions / spectrogram, audio and lyrics / score text) where cuts are
   dragged, phrases edited and texts imported.
5. **Export.** File names and tags follow conventions kept as data (`shared/data/conventions/`), not code.

## Design principles

- **Local and free.** Specialised local models (Whisper, Demucs, OCR/OMR); no paid services. An LLM or
  translator is optional and swappable, and its output is always marked as such.
- **Manual edits always win.** Every value records its `source` and `confidence`; re-running an analysis never
  overwrites what you corrected.
- **Modular.** Each part has its own folder, its own environment and its own README. The parts meet only through
  the contracts in `shared/contracts/` and the data in `shared/data/`, so one can change without touching the
  others. Shared test cases (`*_cases.json`) are run by both the Python and the Dart tests.

## Repository layout

```
.
├── README.md                    ← you are here
├── app/                         THE APP (Flutter, Windows; Android planned)       → app/README.md
│   └── lib/                     core/ (theme, i18n, genres), screens/ (one per genre)
│
├── engine/                      THE ENGINE (light Python)                         → engine/README.md
│   ├── caesura_engine/          python -m caesura_engine <command>
│   │   ├── project/             the work project, with provenance of every value
│   │   ├── naming/              section + conventions → file name and suggested tags
│   │   ├── lyrics/              phrases → blocks → LRC, languages
│   │   ├── export/              ffmpeg + tags + folder tree
│   │   └── genres/              one module per genre (opera first)
│   └── tests/                   pytest
│
├── analysis/                    THE ANALYSIS SERVICE (heavy Python, PyTorch)      → analysis/README.md
│   ├── caesura_analysis/
│   │   ├── service/             HTTP + one-job queue + task registry + CPU/GPU
│   │   └── tasks/               one folder per task (score structure, OCR, OMR, alignment, lyrics…)
│   └── tests/                   pytest
│
├── shared/                      WHAT SEVERAL PARTS USE                            → shared/README.md
│   ├── contracts/               the APIs between parts, the project schema, the LRC rules and their cases
│   └── data/                    genres.json, conventions/<genre>.<lang>.yaml
│
└── docs/
    ├── guide.md                 install and use, step by step
    ├── design.md                how it works inside: decisions and data model
    ├── development.md           changing the code: where things go, tests, releases
    ├── TODO.md                  public roadmap
    └── changes/                 what changed in each version
```

`engine` and `analysis` are separate processes because the analysis needs PyTorch (and a Python it supports),
while the engine stays light.

## Getting started

See [docs/guide.md](docs/guide.md). In short (Git Bash, from the repository root):

```bash
# engine
cd engine && python -m venv .venv && source .venv/Scripts/activate && pip install -e ".[dev]" && python -m pytest -q
# analysis (a Python that PyTorch supports)
cd ../analysis && py -3.12 -m venv .venv && source .venv/Scripts/activate && pip install -r requirements.txt && python -m pytest -q
# app
cd ../app && flutter pub get && flutter test && flutter run -d windows
```

## Roadmap

One branch per phase; details in [docs/TODO.md](docs/TODO.md).

| Phase | Branch | Deliverable |
|---|---|---|
| 0 | `main` | Skeleton, READMEs, CI |
| 1 | `contracts` | Project schema, APIs, LRC rules and their cases |
| 2 | `naming` | Naming engine, opera conventions, tag suggestions |
| 3 | `lrc` | Multilingual phrases → blocks → `.lrc` |
| 4 | `export` | Exporter and local API |
| 5 | `app-opera` | The opera screen, manual mode, text editing, export |
| 6 | `lyrics-align` | Voice separation + transcription + text → phrases |
| 7 | `score-text` | OCR of the table of contents, headings, staff labels and sung text |
| 8 | `chroma-align` | OMR of the full score + chromagrams + multiscale DTW |
| 9 | `review` | Confidence in the tree, score following |
| 10 | `translate` | Optional translation task |
| 11 | `genres` | A second genre |
