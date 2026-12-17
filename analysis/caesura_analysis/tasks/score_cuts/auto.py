"""The whole way from a recording and its score to named sections, and the training of its choosers."""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from caesura_analysis.evaluation import metrics, reference
from caesura_analysis.score import changes, doublebars, languages, music, musicxml, pages, proofread, repeats, structure
from caesura_analysis.tasks.audio_cuts import candidates, features
from caesura_analysis.tasks.audio_cuts import train as audio_train
from caesura_analysis.tasks.audio_cuts.ranker import Model
from caesura_analysis.tasks.score_cuts import assemble, chooser, dry, ending, events, follow, known, places, shown, voice, words

Report = Callable[[float, str], None]


def model_path() -> Path:
    return audio_train.model_path().with_name("score_cuts.pkl")


def read_score(pdf: str, report: Report, language: str = "it", works: list[dict[str, Any]] | None = None) -> events.Score:
    """What the score says. `works`: what a catalogue knows of the opera, if anything."""
    languages.use(language)
    chosen = list(range(pages.page_count(pdf)))
    maps = music.map_pages(pdf, chosen, notes="heads",
                           progress=lambda done, total: report(0.95 * done / total, f"score page {done} of {total}"))
    report(0.96, "reading the index")
    doubles = doublebars.find(pdf, maps)
    signs = changes.find(pdf, maps, doubles)
    proofread.proofread(events.from_the_music(maps), doubles, signs)
    score = events.read(maps, doubles, structure.run(pdf))
    score.announced = {(page, c.system, c.x) for page, own in signs.items() for c in own if c.courtesy}
    score.meters = events.new_meters(maps, score.bars, doubles, signs)
    known.add(score, works or [])
    return score


def musicxml_of(pdf: str, out: Path, language: str = "it", report: Report = lambda share, message: None,
                only: list[int] | None = None) -> Path:
    """The score of a PDF as MusicXML, with its bars in the pages beside it. `only`: some pages (0-based), to try a passage."""
    languages.use(language)
    maps = music.map_pages(pdf, only if only is not None else list(range(pages.page_count(pdf))), notes="heads",
                           progress=lambda done, total: report(0.95 * done / total, f"score page {done} of {total}"))
    maps = events.from_the_music(maps)
    doubles = doublebars.find(pdf, maps)
    signs = changes.find(pdf, maps, doubles)
    proofread.proofread(maps, doubles, signs)
    front = structure.run(pdf)
    cast = assemble.cast_of(events.read(maps, doubles, front))
    root, where = musicxml.build(maps, doubles, signs, front["work"]["title"] or Path(pdf).stem.replace("_", " ").title(),
                                 front["work"]["composer"], language, lambda label: assemble.singer_of(label, cast),
                                 repeats.find(pdf, maps))
    return musicxml.write(root, where, out)


def listen(score: events.Score, files: list[dict[str, Any]], language: str, report: Callable[[float], None] = lambda share: None):
    """What the sung words say of the place in the score; nothing without the recogniser, or if it fails."""
    if not voice.available() or not score.sung:
        return None
    try:
        return words.evidence(score.sung, voice.hear(files, [(0.0, sum(float(f["duration"]) for f in files))], language, report=report))
    except (OSError, RuntimeError, ValueError) as e:  # its model could not be fetched, or it does not know the language
        print(f"without the words: {e}", file=sys.stderr)
        return None


def follow_on(score: events.Score, frames: features.Frames, heard=None, said=None) -> tuple[follow.Walk, int]:
    """The walk of the recording on the score, at the pitch that fits best (an old tuning, a speed change). `heard`: how much it
    sounds like a dry recitative; `said`: where the words are."""
    rows = follow.score_rows(score.bars)
    entries = score.entries * follow.COLUMNS
    dry_rows = score.secco.repeat(follow.COLUMNS) if heard is not None else None
    best, shift = follow.walk(rows, follow.audio_rows(frames), entries, dry_rows=dry_rows, dry_heard=heard, words=said), 0
    if best.likeness.mean() < 0.4:  # it does not sound like the score: perhaps a semitone away
        for other in (-1, 1):
            tried = follow.walk(rows, follow.audio_rows(frames, other), entries, dry_rows=dry_rows, dry_heard=heard, words=said)
            if tried.likeness.mean() > 1.1 * best.likeness.mean():
                best, shift = tried, other
    return best, shift


def look(score: events.Score, files: list[dict[str, Any]], ear: object = None, said=None):
    """The recording on the score: (walk, shift, places, what is known of them, their points of the sound, the sound)."""
    frames = features.compute(files)
    heard = dry.hear(ear, frames)
    walk, shift = follow_on(score, frames, heard, said)
    found, table = places.find(score, walk, frames, shift, heard)
    return walk, shift, found, table, places.pairs(found, table, candidates.find(frames), heard), frames


def exact(cuts: list[chooser.Cut], frames: features.Frames) -> list[chooser.Cut]:
    """The cuts at their exact moment: where the applause ends or, without it, when the last chord has died away."""
    sound = ending.hear(frames)
    out: list[chooser.Cut] = []
    for cut in sorted((replace(c, time=ending.moment(sound, c.time)) for c in cuts), key=lambda c: c.time):
        if out and cut.time - out[-1].time < chooser.APART:  # two places at the two sides of the same applause
            if (cut.place.certain, cut.sure) > (out[-1].place.certain, out[-1].sure):
                out[-1] = cut
        else:
            out.append(cut)
    return out


def show(inputs: dict[str, Any], report: Report) -> dict[str, Any]:
    """Only where the recording is in the score at each moment, without cutting anything."""
    report(0.0, "listening")
    frames = features.compute(inputs["files"])
    language = inputs.get("language") or "it"
    score = read_score(inputs["score"]["path"], lambda share, message: report(0.05 + 0.55 * share, message), language,
                       inputs.get("catalogue"))
    if not score.bars:
        raise ValueError("the score has no pages of music that can be read")
    said = listen(score, inputs["files"], language, lambda share: report(0.6 + 0.3 * share, "listening to the words"))
    report(0.9, "following the score")
    path = model_path()
    heard = dry.hear(chooser.Chooser.load(path).ear, frames) if path.exists() else None
    walk, _ = follow_on(score, frames, heard, said)
    return {"bars": shown.bars(score, walk)}


def auto(inputs: dict[str, Any], report: Report) -> dict[str, Any]:
    files = inputs["files"]
    pdf = (inputs.get("score") or {}).get("path")
    report(0.0, "listening")
    features.compute(files)
    if not pdf:
        return _by_sound(files, report)
    path = model_path()
    if not path.exists():
        raise FileNotFoundError("the app has not learnt to cut with a score yet: run  python -m caesura_analysis train-score  "
                                "with operas cut by hand")
    model = chooser.Chooser.load(path)
    language = inputs.get("language") or "it"
    score = read_score(pdf, lambda share, message: report(0.05 + 0.55 * share, message), language, inputs.get("catalogue"))
    if not score.bars:
        raise ValueError("the score has no pages of music that can be read")
    said = listen(score, files, language, lambda share: report(0.6 + 0.3 * share, "listening to the words"))
    report(0.9, "following the score")
    walk, shift, found, table, near, frames = look(score, files, model.ear, said)
    report(0.97, "choosing")
    cuts = exact(model.cuts(found, table, near), frames)
    result = assemble.sections(score, walk, cuts, frames.duration, language)
    return {**result, "used_score": True, "likeness": round(float(walk.likeness.mean()), 3), "shift": shift,
            "bars": shown.bars(score, walk)}


def _by_sound(files: list[dict[str, Any]], report: Report) -> dict[str, Any]:
    """Without a score: the places that sound like a cut, without names."""
    path = audio_train.model_path()
    if not path.exists():
        raise FileNotFoundError("the app has not learnt to cut yet: run  python -m caesura_analysis train  with operas cut by hand")
    model = Model.load(path)
    frames = features.compute(files)
    report(0.9, "choosing")
    cuts = [(t, s) for t, s in audio_train.pick(model, candidates.find(frames), frames.duration) if t > 1.0]
    starts = [0.0, *[t for t, _ in cuts]]
    sure = [1.0, *[s for _, s in cuts]]
    sections = [{"kind": "other", "incipit": "", "tempo_marking": None, "singers": [], "start": round(a, 3), "end": round(b, 3),
                 "confidence": round(s, 2)} for a, b, s in zip(starts, [*starts[1:], frames.duration], sure)]
    return {"acts": [{"index": 1, "numbers": [{"label": None, "heading": None, "sections": [s]} for s in sections]}],
            "cast": [], "used_score": False}


# ------------------------------------------------------------------------------------------------ training

def ear_of(refs: list[dict[str, Any]]):
    return dry.learn(refs, [features.compute(r["files"]) for r in refs])


def example(ref: dict[str, Any], score: events.Score, others: list[dict[str, Any]]) -> chooser.Example:
    """An opera as an example. Its recitatives are heard with what the others teach, as in an opera never heard."""
    _, _, found, table, near, _ = look(score, ref["files"], ear_of(others) if others else None, listen(score, ref["files"], ref.get("language", "it")))
    return chooser.Example(found, table, near, reference.cuts(ref))


def train(refs: list[dict[str, Any]], scores: list[events.Score]) -> chooser.Chooser:
    examples = [example(r, s, [o for o in refs if o is not r]) for r, s in zip(refs, scores)]
    return chooser.learn(examples, [r["title"] for r in refs], ear_of(refs))


def crossval(refs: list[dict[str, Any]], scores: list[events.Score]) -> list[dict[str, Any]]:
    """Each opera cut by what was learnt from the others."""
    out = []
    for ref, score in zip(refs, scores):
        rest = [(r, s) for r, s in zip(refs, scores) if r is not ref]
        model = train([r for r, _ in rest], [s for _, s in rest])
        own = example(ref, score, [r for r, _ in rest])
        cuts = [c.time for c in exact(model.cuts(own.places, own.table, own.pairs), features.compute(ref["files"]))]
        out.append({"opera": ref["title"], **metrics.evaluate(own.true, cuts)})
    return out
