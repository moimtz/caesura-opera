# Roadmap

A phase is done when its condition holds. First the **sectioner** (cutting and naming the tracks), then the
**lyrics** (the `.lrc` files). Work stays on `main` until the app works; branches come later, for polishing.

| Phase | Branch | Deliverable | Done when |
|---|---|---|---|
| 0 | `main` | Skeleton: `app/`, `engine/`, `analysis/`, `shared/`, `docs/`; READMEs; CI | CI is green |
| 1 | `contracts` | `project.schema.json`, `api.md`, `analysis_tasks.md`, `lrc.md` + JSON cases | Reviewed |
| 2 | `naming` | Naming engine + opera conventions YAML + tag rules | `naming_cases.json` passes |
| **Sectioner** | | | |
| 3 | `export` | Work project (create, load, save), audio timeline, cuts from Audacity labels, export with ffmpeg + tags + cover, command line | An opera cut from Audacity labels, end to end from the command line |
| 4 | `api` | Local API of the engine (`api.md`), audio overview and spectrogram tiles | The app's calls answered by the engine |
| 5 | `app-opera` | Opera screen: tree, audio navigator (spectrogram), manual cuts, naming preview, tags, export dialog | Cutting an opera from the app alone |
| 6 | `score-structure` | Task: table of contents, number headings and staff labels of the full score → acts, numbers, sections (no times yet) | ≥ 90 % of sections right on a reference opera |
| 7 | `chroma-align` | Tasks: OMR of the full score (sounding pitch) + chroma + multiscale DTW → cut times; `boundary_snap` | Median cut error < 1 s on the reference operas |
| 8 | `review` | Confidence in the tree, Scan tab with score following | Reviewing an opera's cuts in < 10 min |
| **Lyrics** | | | |
| 9 | `lrc` | Multilingual phrases → blocks → `.lrc` (done early in the engine) | `lrc_cases.json` passes |
| 10 | `score-text` | Task: sung text under the vocal staves (also bilingual) | ≥ 90 % of lines right on a reference opera |
| 11 | `lyrics-align` | Task: voice separation + transcription + text → timed phrases; lyrics editor in the app | Mean phrase error < 1 s |
| 12 | `translate` | Optional translation task | Swappable, always marked `ai` |
| 13 | `genres` | A second genre (symphony or piano collection) | Its screen is enabled in the selector |

## Open questions

- Canonical form of keys (tonalities).
- Output format (MP3 and bitrate, or FLAC).
- License.
- LRC thresholds (300 ms / 50 ms) and the "name only in the first block of a solo" rule.
- A "lyrics only" mode for tracks that are already cut.
