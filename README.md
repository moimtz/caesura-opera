# caesura-opera

A score-guided audio sectioner, opera first.

Give it a long recording of a whole work (1–4 hours), its **full orchestral score** (a scanned PDF) and,
optionally, the libretto, a translation and a cover. It proposes where each section starts and ends (overture,
recitatives, arias, ensembles, the tempo movements of a finale), lets you correct every cut and every line of
text, and exports:

- **one audio file per section**, in a tidy folder tree, with suggested ID3 tags that you confirm;
- **one `.lrc` per audio file**, next to it, showing who sings what in real time (ensembles included), in one or
  several languages.

Nothing else is written to your library: the editing state lives in a separate work project.

> **Status (December 2026, v0.1.0, in progress):** in the app, cut an opera by hand while listening, or let it propose the
> cuts and their names from the full score and review them; correct them on the score itself, which follows the recording;
> name, tag and export. It does not find every cut (see [How well it works](#how-well-it-works)). The lyrics come next.
> See [Roadmap](#roadmap).

---

## Table of contents

- [How it works](#how-it-works)
- [How well it works](#how-well-it-works)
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
   transposing instruments brought to sounding pitch. Then it is proofread by rules: a key holds until another is
   printed, the violas do not play in the tenor clef. If MusicBrainz knows the opera, its parts help too.
2. **Alignment with the recording.** Score and audio are turned into chromagrams, and the recording is followed on the
   score bar by bar (dynamic programming over the whole work; it may wait for applause and jump over what is not played).
   A full score holds all the harmony that sounds, so its chroma is close to the recording's. Where harmony says little,
   as in secco recitatives, the words decide: they are recognised in the recording and sought in the text of the score.
3. **Cuts.** Sections can only begin where the score changes: a number, a double barline, another tempo... Which of those
   places are cuts, and at which second, is learnt from operas cut by hand. A cut goes where the applause ends or,
   without it, when the last chord has died away. Every cut keeps its confidence and the reasons for it.
4. **Review.** A three-pane screen (tree of divisions / spectrogram, audio and lyrics / score text) where cuts are
   dragged, phrases edited and texts imported.
5. **Export.** File names and tags follow conventions kept as data (`shared/data/conventions/`), not code.

## How well it works

Measured on three operas cut by hand, each one with what was learnt from the other two. A cut is right when it is within
three seconds of the one made by hand.

| | proposed cuts that are right | cuts found | F |
|---|---|---|---|
| *Don Giovanni* | 75 % | 65 % | 0.70 |
| *Le nozze di Figaro* | 67 % | 67 % | 0.67 |
| *Rigoletto* | 33 % | 47 % | 0.39 |

The form of a piece can also be worked out from a MusicXML score alone (`python -m caesura_analysis form`). In 16 movements of
Mozart's string quartets that were kept apart while it was made, it finds the bar where the recapitulation begins in 15
(annotations by [Algomus](https://gitlab.com/algomus.fr/algomus-data)).

## Design principles

- **Local and free.** Local models (Whisper, Tesseract, an OMR of its own); no paid services. Only the title and the
  composer leave the computer, to ask MusicBrainz for the parts of the opera.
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
├── analysis/                    THE ANALYSIS (heavy Python, a program for each job) → analysis/README.md
│   ├── caesura_analysis/
│   │   ├── score/               reading and proofreading a full score; MusicXML
│   │   ├── form/                understanding the form of a piece from MusicXML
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

`engine` and `analysis` are separate because the analysis needs heavy libraries (and a Python they support), while the engine
stays light. The engine runs the analysis as a program for each job, so its memory is free again when the job ends.

## Getting started

See [docs/guide.md](docs/guide.md). In short (Git Bash, from the repository root):

```bash
# engine
cd engine && python -m venv .venv && source .venv/Scripts/activate && pip install -e ".[dev]" && python -m pytest -q
# analysis (Python 3.12)
cd ../analysis && py -3.12 -m venv .venv && source .venv/Scripts/activate && pip install -r requirements.txt && python -m pytest -q
# app
cd ../app && flutter pub get && flutter test && flutter run -d windows
```

## Roadmap

The sectioner first, then the lyrics; details in [docs/TODO.md](docs/TODO.md).

| Phase | Branch | Deliverable |
|---|---|---|
| 0–2 | `main` | Skeleton, CI, contracts, naming engine |
| 3 | `export` | Work project, cuts from Audacity labels, export with tags |
| 4 | `api` | Local API of the engine |
| 5 | `app-opera` | The opera screen: manual cuts, naming, tags, export |
| 6 | `score-structure` | Structure from the full score |
| 7 | `chroma-align` | Automatic cuts: OMR + chromagrams + multiscale DTW |
| 8 | `review` | Confidence in the tree, score following |
| 9–11 | `lyrics` | `.lrc` writer, sung text from the score, timed phrases |
| 12 | `translate` | Optional translation task |
| 13 | `genres` | A second genre |
