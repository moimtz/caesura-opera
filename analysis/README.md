# analysis/

The heavy part: reading a scanned full score, following the recording on it, choosing the cuts and their names, and working out
the form of a piece. It has its own `.venv`. The engine runs it as a program for each job (`python -m caesura_analysis auto`),
as `shared/contracts/analysis_tasks.md` says; it prints its progress and ends.

```
analysis/
├── caesura_analysis/
│   ├── audio.py             ffprobe and chunked decoding through ffmpeg (no window)
│   ├── alignment.py         laying one piece of music along another
│   ├── evaluation/          references (operas cut by hand), metrics of the cuts, structure vs reference
│   ├── score/               from the picture to the notes: pages, layout, headers, symbols, repeats, OCR, lyrics, instruments,
│   │                        table of contents; headnet.py finds heads, rests, dots and flags with a small network
│   │                        (models/heads.onnx); values.py reads stems, beams, dots and triplets into written values;
│   │                        proofread.py corrects it by rules, wording.py mends the sung text, terms.py is the
│   │                        glossary, rhythm.py says how long each note lasts, musicxml.py writes it all, report.py
│   │                        shows it as a page, sound.py lets you hear it
│   │                        catalogue.py knows every symbol (shared/data/symbols.json over SMuFL): what it means, where it
│   │                        sits, what it is taken for; `python -m caesura_analysis catalogue` draws it as a page
│   ├── form/                from MusicXML to the form of a piece, wherever the file comes from: reader, similarity (the piece
│   │                        compared with itself), signs and evidence (reasons to divide), sonata, analyse (the tree), report
│   └── tasks/
│       ├── audio_cuts/      cuts from the sound alone
│       ├── score_cuts/      cuts with the score: follow (the recording on the score), words (what is heard), places, chooser
│       │                    (which are cuts, and when), reasons (why), ending (the exact moment), assemble (the names)
│       └── template_cuts/   the cuts of a recording copied to another one of the same work
├── omr/                     how the head network is made again, and the benchmarks that measure the reader (see omr/README.md)
└── tests/                   pytest
```

## Setup and tests (PowerShell)

It needs Python 3.12. Without installing a second Python on the PC, [uv](https://docs.astral.sh/uv/)
keeps a private one for this environment only (`winget install astral-sh.uv`, once):

```powershell
cd analysis
uv venv --python 3.12 --seed .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
```

## Reading a score

Tesseract OCR is needed (with the Italian and German languages); it is found on the PATH, in `CAESURA_TESSERACT`
or in `C:\\Program Files\\Tesseract-OCR`.

```powershell
.\.venv\Scripts\python.exe -m caesura_analysis structure ..\tests\don_giovanni.pdf
.\.venv\Scripts\python.exe -m caesura_analysis structure ..\tests\don_giovanni.pdf --reference ..\data\reference\don_giovanni.json
```

```powershell
# how the app reads some pages, what its rules correct in the whole score, and where a section may begin and why (an HTML page)
.\.venv\Scripts\python.exe -m caesura_analysis map ..\tests\don_giovanni.pdf --whole --pages 23-26,52
```

```powershell
# the score as MusicXML (pitches as they sound, written values read), what was read as sound, and the form of a piece
.\.venv\Scripts\python.exe -m caesura_analysis musicxml ..\tests\don_giovanni.pdf
.\.venv\Scripts\python.exe -m caesura_analysis musicxml ..\tests\rigoletto.pdf --pages 20-23 --out ..\data\analysis\rigoletto\passage.mxl
# every note read, named, over the page: a click marks it wrong or missing, and the page counts how many are right
.\.venv\Scripts\python.exe -m caesura_analysis check ..\tests\rigoletto.pdf --pages 180
# the values read in every bar, over the page: a click marks a bar wrong or right, and the page counts how many are right
.\.venv\Scripts\python.exe -m caesura_analysis check-rhythm ..\tests\rigoletto.pdf --pages 180-181
.\.venv\Scripts\python.exe -m caesura_analysis sound ..\data\analysis\don_giovanni\don_giovanni.mxl --bars 1-30 --tempo 60
.\.venv\Scripts\python.exe -m caesura_analysis form ..\data\analysis\don_giovanni\don_giovanni.mxl
```

## Measuring against operas cut by hand

```powershell
# a reference: the tracks of a work, in track order, and the true cuts between them (data/ is not in git)
.\.venv\Scripts\python.exe -m caesura_analysis reference "<library>\MOZART, Wolfgang Amadeus\Operas\Don Giovanni"
# how far a list of proposed cuts (seconds, JSON) is from it
.\.venv\Scripts\python.exe -m caesura_analysis evaluate ..\data\reference\don_giovanni.json cuts.json
```

The metrics: for every true cut, the distance to the nearest proposed cut (median, 95th percentile, share within
1 s and 3 s); and precision, recall and F at 0.5 s and 3 s (one proposed cut matches one true cut at most).

Each task adds its packages to `requirements.txt` in the phase that brings it.

## Related work

The score reader is compared with, and takes ideas from, [homr](https://github.com/liebharc/homr) (a network that reads one staff at
a time) and [PartiScan](https://github.com/flog426369/PartiScan) (full orchestral scores). Neither is part of this project: they
are run apart, only to measure. The test pages are engraved with [Verovio](https://www.verovio.org). The idea of finding heads as
the peaks of a map of centres comes from CenterNet (Zhou, Wang and Krähenbühl, "Objects as Points", 2019). The symbols are those of
[SMuFL](https://w3c-cg.github.io/smufl/latest/) (W3C Music Notation Community Group), grouped as the palettes of
[MuseScore Studio](https://musescore.org) group them.
