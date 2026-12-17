# Guide

Install from scratch and use, step by step. (v0.1.0: only the skeleton runs; this guide grows with each phase.)

## What you need

- Windows 11 and Git Bash.
- Python 3.12 or newer for the engine, and 3.12 for the analysis.
- Tesseract OCR, with the languages of your scores.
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

1. **Opera → New project**: choose the audio files (several files play one after the other). Their tags and
   cover fill the dialog and can be edited. Grey text in a box is a suggestion, and **Tab** takes it; while
   typing, completions from the library (people, orchestras, works), the cast or the tempo markings show
   under the box, and Tab takes them too. The project is one file, `<title>.csra`, next to the audio (click its
   name at the bottom to keep it elsewhere), with the recording, the score and the cover inside: it can be moved to another
   computer alone. **Open project** opens a `.csra`.
   Choose the language it is **sung in**: the score is read and the sections are named in it (it can be changed later, in Tags).
   With a **full score** (PDF), the app reads it and follows the recording on it by itself: 10 to 20 minutes the first
   time that a score is read, about a minute after that. It also looks the opera up in
   MusicBrainz (sending only its title and composer) and listens to the words, about six minutes for each hour of music. The rest can be used meanwhile.
   Click the cover to choose another one. The album and the track numbers are made later by themselves.
2. **Manual cuts** makes one section of the whole work; then cut it while listening. The audio is navigated as in
   Audacity:

   | Key / mouse | Action |
   |---|---|
   | space | play / pause |
   | S | stop and go back to where the playback began |
   | ← → | cursor 5 s back / forward |
   | Home / End | cursor to the start / end of the work |
   | [ ] | previous / next cut |
   | M | cut the section under the cursor at the cursor |
   | wheel | scroll left / right |
   | Ctrl + wheel, Ctrl+1 / Ctrl+3 | zoom in / out around the mouse |
   | Ctrl+E / Ctrl+F | fit the selected section / the whole work |

   The bar above shows the whole work and frames the part in view (click to jump, drag to move the view). Drag the
   lines of the selected section (green: start, red: end), or the chips with their times under them, to move its
   cuts. Enter or Esc leaves a text box, so the keys work on the audio again.
   The view starts fitted to the whole work and never zooms or jumps by itself when cutting.
   Or **Import labels** from Audacity (they replace the sections).
   **Automatic cuts** proposes the cuts and their names from the recording and its score. Check them: it does not find them all.
   Select a section to see why it was cut there.

   The **Score** tab shows the page of the cursor. Its buttons choose how it follows: a line inside the bar, the bar, only the
   page, or nothing. A click on a bar moves the cursor there. With the **pencil**, the lines of the cuts are dragged on the page,
   and a click on a bar says that it sounds at the cursor, cuts there, or adds and removes barlines (the right button does it
   at any time).
3. In the tree, right-click a section to join it with the next one or to start a new act there.
4. Under the audio: the final name and path of the selected section, then its number, kind, incipit, tempo
   marking, singers and title. The title is written by itself from the other fields; changed by hand, it stays (empty it to have
   it written again).
5. **Tags** tab: cover, title, composer, performer, orchestra, album and genre.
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
python -m caesura_engine new "D:/Work/Don Giovanni.csra" "D:/Rips/DG-1.flac" "D:/Rips/DG-2.flac" \
    --cover "D:/Rips/cover.jpg" --title "Don Giovanni" --composer "MOZART, Wolfgang Amadeus"
python -m caesura_engine labels "D:/Work/Don Giovanni.csra" "D:/Work/DG labels.txt"
python -m caesura_engine tags "D:/Work/Don Giovanni.csra" --artist "KARAJAN, Herbert von" --orchestra "Berliner Philharmoniker"
python -m caesura_engine export "D:/Work/Don Giovanni.csra" "D:/Library" --dry-run   # only shows the tree
python -m caesura_engine export "D:/Work/Don Giovanni.csra" "D:/Library"             # writes it
```

`export` writes MP3 at 320 kb/s by default (`--format flac`, `--bitrate 256`), with the tags of the conventions,
the cover embedded and copied as `cover.jpg` next to the acts. It never overwrites a file unless told:
`--if-exists overwrite` or `--if-exists skip`.
