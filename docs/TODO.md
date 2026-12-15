# Roadmap

One branch per phase. A phase is done when its condition holds.

| Phase | Branch | Deliverable | Done when |
|---|---|---|---|
| 0 | `main` | Skeleton: `app/`, `engine/`, `analysis/`, `shared/`, `docs/`; READMEs; CI | CI is green |
| 1 | `contracts` | `project.schema.json`, `api.md`, `analysis_tasks.md`, `lrc.md` + JSON cases | Reviewed |
| 2 | `naming` | Naming engine + opera conventions YAML + ID3 suggestions | `naming_cases.json` passes |
| 3 | `lrc` | Multilingual phrases → blocks → `.lrc` | `lrc_cases.json` passes (ensembles, solos, several languages) |
| 4 | `export` | Exporter + local API | An opera cut from Audacity labels, end to end through the API |
| 5 | `app-opera` | Genre selector, 20/40/40 screen, tree, waveform, manual mode, text editing, `.txt` import, export | Cutting an opera and writing its `.lrc` from the app alone |
| 6 | `lyrics-align` | Analysis task: voice separation + transcription + text → phrases | Mean error < 2 s per section |
| 7 | `score-text` | Task: OCR of the table of contents, headings, staff labels and the text under the vocal staves (also bilingual) | ≥ 90 % of sections right on a reference opera |
| 8 | `chroma-align` | Task: OMR of the full score (transposing instruments to sounding pitch) + chroma + multiscale DTW + fusion | Lower error on orchestral numbers |
| 9 | `review` | Confidence in the tree, Scan tab with score following | Reviewing an opera in < 10 min |
| 10 | `translate` | Optional translation task | Swappable, always marked `ai` |
| 11 | `genres` | A second genre (symphony or piano collection) | Its screen is enabled in the selector |

## Open questions

- Canonical form of keys (tonalities).
- Suffixes: do recitatives carry `- Recitativo`? Do duets name their characters?
- Which number does a secco recitative belong to (the previous or the next)?
- Output format (MP3 and bitrate, or FLAC).
- License.
- LRC thresholds (300 ms / 50 ms) and the "name only in the first block of a solo" rule.
- A "lyrics only" mode for tracks that are already cut.
