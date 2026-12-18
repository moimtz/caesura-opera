# The head-finding network

The score reader (`caesura_analysis/score/`) finds black noteheads with a small U-Net, staff by staff
(`score/headnet.py`); hollow heads, accidentals and everything else are still read by rules. The model is
`caesura_analysis/score/models/heads.onnx` (about 1.5 MB). Without it, or without `onnxruntime`, the rules read the heads
as before.

## What it was trained on

Only random scores written for the purpose (`varkern.py`): no published music, so the weights carry no one's work. Each
score is engraved by [Verovio](https://www.verovio.org) in one of four SIL Open Font License music fonts (Leipzig, Bravura,
Gootville, Leland), then blurred, given noise, thinned or thickened and made black and white, like a scan.

## Making it again

The tools need their own environment (they are not part of the reader):

```
uv venv --python 3.12 omr-venv
uv pip install --python omr-venv verovio resvg-py scipy numpy pillow
uv pip install --python omr-venv torch --index-url https://download.pytorch.org/whl/cpu
uv pip install --python omr-venv onnx onnxscript onnxruntime
```

Then, from `analysis/omr/`:

```
python gentrain.py pages 2000 250          # 250 random scores, up to 3 pages each, with the truth of every head
python strips.py pages strips.npz          # each staff as a strip of 10 pixels a space
python trainnet.py strips.npz heads 120    # two hours on a laptop's processor
python export.py heads.pt ../caesura_analysis/score/models/heads.onnx
python valnet.py held-out-pages ../caesura_analysis/score/models/heads.onnx   # found, missed and false, by kind
```

`gentrain.py` with other seeds gives pages it has not seen, for `valnet.py`.

## What it does well, and not yet

On held-out pages it finds 96 % of black heads, and among stuck-together heads (seconds, dense chords) it is far better
than the rules. It is still weak on what it saw seldom: hollow heads and flats. Those are left to the rules for now.

## Benchmarks

`bench.py` engraves any score in Humdrum **kern with Verovio, degrades it like a scan, and writes the whole truth beside
the PDF: every head with its pitch (`<name>.json`), and every measure, note, chord and rest with its written value, dots,
tuplet, grace, onset in the bar and length in quarter notes (`<name>.rhythm.json`). Durations come from Verovio's MEI; a
measure whose voices do not add up to its metre is marked irregular and left out.

`rhythmkern.py` writes random scores that are hard in rhythm: eight metres, dotted and double-dotted values, triplets of
three sizes, rests of every length, whole-bar rests, ties across the barline, grace notes and two voices in one staff.

`valrhythm.py` measures the reader against those truths: notes found, length and onset right, rests read, bars wholly
right, and bars whose reading adds up to the metre with nothing made up. With `--sums` it takes only that last measure, on
any PDF: that is the one that needs no truth.

```
python rhythmkern.py rhythm-kern 0 20
python bench.py rhythm-kern/rhythm000.krn rhythm/rhythm000.pdf 0 3 30 0      # first page, pages, scale, seed
python valrhythm.py rhythm                                                    # with the reader's environment
python valrhythm.py --sums score.pdf 150 152
```

Published scores (for example the Haydn symphonies in Humdrum, whose licence does not allow sharing them) are engraved and
measured only on one's own machine; neither they nor their pages go in this repository.
