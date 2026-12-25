# The symbol-finding network

The score reader (`caesura_analysis/score/`) finds noteheads with a small U-Net, staff by staff (`score/headnet.py`). The
network gives one map of likely centres for each of 22 kinds of symbol (`gentrain.CLASSES`): black, half, whole and
breve heads, grace heads, sharps, flats and naturals, rests from whole to 32nd, augmentation dots, flags of one to three
strokes, tremolo strokes of one to three, and the 3 of triplets. The reader takes its black and grace heads; hollow
heads, accidentals and everything else are still read by rules, and the other maps are there for the rhythm. The model
is `caesura_analysis/score/models/heads.onnx` (about 1.6 MB). Without it, or without `onnxruntime`, the rules read the
heads as before. `CAESURA_HEADNET_MODEL` names another model file, to compare two.

## What it was trained on

First on random scores written for the purpose (`varkern.py`, and `rhythmkern.py` for hard rhythms, with breves and
staccato dots), not published music. Each score is engraved by
[Verovio](https://www.verovio.org) in one of four SIL Open Font License music fonts (Leipzig, Bravura, Gootville,
Leland), with tremolos added to some notes, then blurred, given noise, thinned or thickened and made black and white,
like a scan. The centre of each symbol is the centre of its glyph's box in the font.

`gentrain.py` can also wear the pages like old scans (uneven ink, white specks, dust) and write stray words near and over
the staves. A network trained that way was better on worn generated pages but not on real ones, so the model in the
reader is still the one trained without them.

Then it was trained further on real pages, half and half with those strips: bars of four public-domain opera scores
(old engraved editions: Don Giovanni, Le nozze di Figaro, Rigoletto, Gianni Schicchi), labelled by the reader itself and
only where it is sure, that is in bars whose reading adds up to their metre and was not copied from another staff
(`realstrips.py`). Their sharps, flats and naturals are not checked by that sum, so those maps learn nothing from these
strips, and neither do the rows of the staves above and below. The pages the rhythm is measured on are left out, and so
are the operas kept for the held-out test. On real pages this gave more bars that add up (56.5 % to 61.9 % on the
measured pages of those operas, 62.1 % to 64.0 % on seven operas it never saw) and a little less on generated pages.

## Making it again

The tools need their own environment (they are not part of the reader). With an NVIDIA graphics card, take torch from
the CUDA index instead (`cu126` still covers older cards):

```
uv venv --python 3.12 omr-venv
uv pip install --python omr-venv verovio resvg-py scipy numpy pillow
uv pip install --python omr-venv torch --index-url https://download.pytorch.org/whl/cpu
uv pip install --python omr-venv onnx onnxscript onnxruntime
```

Then, from `analysis/omr/`:

```
python gentrain.py pages 2000 900          # 900 random scores, up to 3 pages each, with the centre of every symbol
python strips.py pages strips              # each staff as a strip of 10 pixels a space (strips.npy, read from disk)
python trainnet.py strips heads 75 old.pt  # minutes; optionally from an older model's weights
python export.py heads.pt ../caesura_analysis/score/models/heads.onnx
python gentrain.py held 9000 20            # pages it has not seen
python valnet.py held ../caesura_analysis/score/models/heads.onnx     # found, false and how far off, by kind
```

And on real pages, labelled by the reader with the model above (from `analysis/`, with the reader's environment for
the first command and the training one for the second):

```
python omr/realstrips.py <scores folder> real          # bars that add up, as strips with their symbols
python omr/trainreal.py strips real heads2 40 heads.pt  # half synthetic, half real; minutes; from the model above
```

Windows of the strips are drawn balanced: most are placed on a symbol of a kind chosen at random, so that rare kinds
(breves, tremolos, whole rests) are seen as often as black heads. On a 2 GB laptop GPU, 75 minutes are about 4 700 steps.

## What it does well, and not yet

On held-out pages it finds 98 % or more of every kind but the one-stroke tremolo (94 %), within one pixel. Its false
finds are few, except for the 3 of triplets (the 3 of a time signature looks the same) and naturals. On engraved
benchmarks and on hand-checked pages of real scores it finds more heads than the first network, which knew only heads and
accidentals.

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
