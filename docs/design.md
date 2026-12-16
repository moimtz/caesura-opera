# Design

How it works inside: the decisions and the data model. The user-facing summary is in the root README.

## Terms

| Concept | Code |
|---|---|
| The whole work | `Work` |
| Major division (act, tableau, part) | `Act` |
| Numbered division of the score | `Number` |
| Each track inside a number (aria, recitative, duet…) | `Section` |
| Kind of section | `SectionKind` |
| First meaningful phrase of a section | `incipit` |
| Tempo marking of an inner movement (finales) | `tempo_marking` |
| One line sung by one character, with start, end and text in one or more languages | `Phrase` |
| Snapshot of the active voices in the `.lrc` | `Block` |

## Output

Only two things are written to the library:

1. one audio file per section, in the folder tree of the conventions, with the tags the user accepted;
2. one `.lrc` per audio file, next to it and with the same base name, in the languages chosen at export.

The editing state lives in the **work project**: one file, `<name>.csra`, with everything inside, so it can be moved alone: an
SQLite database with `project.json` (validated by `shared/contracts/project.schema.json`), the cover, the bars of the score in
time, the recording and the score. An edit writes only the part that changed. Pictures of the audio are cached apart, in the user's cache
folder, keyed by the audio's hashes. The project is never exported.

## Provenance

Every value carries `source` (`score_ocr`, `omr`, `whisper`, `file`, `ai`, `manual`…) and `confidence`. Manual
edits always win: re-running an analysis never overwrites them.

## Alignment

- Audio fingerprints do not work between a score and a performance (timbre, tuning, tempo and orchestration
  change). The score and the recording are aligned with chromagrams and multiscale DTW over the whole work.
- The input is the **full orchestral score**, not a vocal score: its chroma holds all the harmony that sounds,
  so it matches the recording much better, especially in orchestral numbers.
- Notes come from optical music recognition; OCR is for text and structure. A full score makes OMR harder (many
  staves per system, transposing instruments, C clefs, divisi, `col Basso`), but the chroma only needs a robust
  subset (strings, bass and voices) and tolerates noise. Transposing instruments are brought to sounding pitch.
- The staff labels at the start of each system tell vocal staves from instruments. OCR reads text only under the
  vocal staves; a reduced system (voices + continuo) points to a secco recitative.
- Full scores run to 300–600 pages: they are processed page by page with a cache, and the table of contents lets
  the analysis start with what matters.
- Secco recitatives are aligned by their words: voice separation → transcription with word timings → fuzzy
  matching with the text. This also yields the timed phrases of the `.lrc`.
- Each cut is snapped to the nearest silence, applause or attack (±2 s); in *attacca* passages, to the attack.

## Languages

Each phrase keeps its text per language, each with its source. Translations come, in order of preference, from a
bilingual score (second line of text under the voice), an imported translation file, or an optional AI
translator (always marked `ai`). The export picks one or more languages and their order.

## LRC

A block is written only when the set of active voices changes (names and texts of every active voice) or when the
text of a voice that stays active changes (texts only). Events within 50 ms are one change, states of 150 ms or
less are omitted, and silence is not a change. The exact rules and their test
cases are in `shared/contracts/lrc.md` and `lrc_cases.json`.

## Parts

`app` (Flutter) shows and edits; `engine` (light Python) holds every rule: project, naming, LRC, export, local
API; `analysis` (heavy Python with PyTorch) runs the models as registered tasks, one job at a time. They meet
only through `shared/contracts/` and `shared/data/`.
