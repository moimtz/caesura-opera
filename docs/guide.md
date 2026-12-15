# Guide

Install from scratch and use, step by step. (v0.1.0: only the skeleton runs; this guide grows with each phase.)

## What you need

- Windows 11 and Git Bash.
- Python 3.12 or newer for the engine, and a Python that PyTorch supports (3.12 or 3.13) for the analysis.
- ffmpeg and ffprobe on the `PATH` (from phase 4, for export).
- Flutter (stable) to build the app.

## Install

```bash
git clone <repository URL> caesura-opera
cd caesura-opera

cd engine && python -m venv .venv && source .venv/Scripts/activate && pip install -e ".[dev]" && deactivate
cd ../analysis && py -3.12 -m venv .venv && source .venv/Scripts/activate && pip install -r requirements.txt && deactivate
cd ../app && flutter pub get
```

## Use (the app)

```powershell
cd app
flutter run -d windows
```

The app starts the engine by itself (it needs `engine\.venv`). In **Settings** choose the music library (for the
names of people) and the usual export destination.

1. **Opera → New project**: the audio files of the work (several files play one after the other), title,
   composer, cover and, optionally, the full score. Or **Open project** (a `.caesura` folder).
2. **Manual cuts** makes one section of the whole work; then cut it while listening:
   - **space** play / pause, **← →** 5 s back / forward, **[ ]** previous / next cut;
   - **M** (or *Cut here*) cuts the section under the cursor at the cursor;
   - in the spectrogram, drag the coloured lines of the selected section to move its cuts; click to move the
     cursor; the bar above it is the whole work (click to jump).
   Or **Import labels** from Audacity (they replace the sections).
3. In the tree, right-click a section to join it with the next one or to start a new act there.
4. **Section** tab: number, kind, incipit, tempo marking, singers, or a manual title. The final name and path are
   shown on top, with warnings.
5. **Work** tab: title, composer, conductor and orchestra (the wand button gives the library's form of a name),
   album (suggested), naming options and the cast.
6. **Export**: destination, MP3 or FLAC, cover, what to do with existing files; **Preview** shows the tree, then
   **Export** writes it with a progress bar.

## Cut an opera from the console

Until the app's opera screen is ready, the engine cuts a work from **Audacity labels**. In Audacity, open the
recording (several files one after the other are fine), add a label at each cut and name it as the track should
be called, then *File > Export > Labels*:

- a region label (with an end) is one track; a point label lasts until the next label;
- a label named `Atto II` (or `Act 2`) starts that act; it is not a track;
- the text is the title, with its punctuation: `IV. Madamina, il catalogo è questo - Aria di Leporello`.
  Consecutive tracks with the same Roman prefix belong to the same number.

Then, in a terminal (Git Bash) in the `engine` folder with its `.venv` active:

```bash
python -m caesura_engine new "D:/Work/Don Giovanni.caesura" "D:/Rips/DG-1.flac" "D:/Rips/DG-2.flac" \
    --cover "D:/Rips/cover.jpg" --title "Don Giovanni" --composer "MOZART, Wolfgang Amadeus"
python -m caesura_engine labels "D:/Work/Don Giovanni.caesura" "D:/Work/DG labels.txt"
python -m caesura_engine tags "D:/Work/Don Giovanni.caesura" --artist "KARAJAN, Herbert von" --orchestra "Berliner Philharmoniker"
python -m caesura_engine export "D:/Work/Don Giovanni.caesura" "D:/Library" --dry-run   # only shows the tree
python -m caesura_engine export "D:/Work/Don Giovanni.caesura" "D:/Library"             # writes it
```

`export` writes MP3 at 320 kb/s by default (`--format flac`, `--bitrate 256`), with the tags of the conventions,
the cover embedded and copied as `cover.jpg` next to the acts. It never overwrites a file unless told:
`--if-exists overwrite` or `--if-exists skip`.
