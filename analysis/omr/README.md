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
