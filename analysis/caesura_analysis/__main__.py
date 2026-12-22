"""python -m caesura_analysis <command>

    reference <work folder>        the tracks cut by hand -> data/reference/<slug>.json
    evaluate <reference> <cuts>    how far the cuts of a JSON list (or {"cuts": [...]}) are from the reference
    crossval [references...]       audio cuts: train on all but one reference, measure on it, for each
    train [references...]          audio cuts: train on the references and keep the model (user data)
    adaptive [references...]       audio cuts as if the user had confirmed the first 30 % of each opera
    cuts <reference>               audio cuts proposed for a reference's audio (JSON on stdout)
    crossval-score, train-score [references...] --scores <folder>   automatic cuts with the full score: measured leaving
                                   one opera out, or trained and kept. The scores are <folder>/<reference name>.pdf;
                                   <reference name>.catalogue, beside the reference, is the answer of the catalogue
    auto --input <in.json> --output <out.json>   automatic cuts and names, as the app asks for them; tells its progress
    pages <score.pdf> [--pages 84,85]   pictures of pages for the app: {"count", "files"} as JSON
    template <reference> <audio...> [--out labels.txt]   the sections of a recording already cut, found in another one
                                   (several files are one after the other); Audacity labels, to import in the app
    structure <score.pdf> [--reference <ref.json>]   the structure read from a full score (and how it matches)
    check <score.pdf> --pages 150,151                 the notes read over the page, to mark the wrong ones by eye
    check-rhythm <score.pdf> --pages 150-154          the rhythm read in each bar, to mark the wrong bars by eye
    musicxml <score.pdf> [--pages 80-90] [--language it] [--out x.mxl]   the score (or a passage) as MusicXML (see score/musicxml.py)
    sound <score.mxl> [--bars 120-160] [--tempo 90]  what was read, as a WAV, to judge it by ear
    form <score.mxl|.musicxml> [--out x.html]        the form of a piece: its tree, with the reasons for each part
    map <score.pdf> [--pages 1-12,84] [--whole]      how the app reads the pages, what its rules correct and where they would
                                   cut: data/analysis/<score>/report.html
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _page_list(text: str) -> list[int]:
    """"1-12,84" -> 0-based pages."""
    chosen: list[int] = []
    for part in text.split(","):
        a, _, b = part.partition("-")
        chosen += list(range(int(a) - 1, int(b or a)))
    return chosen


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="caesura_analysis")
    sub = parser.add_subparsers(dest="command", required=True)
    ref = sub.add_parser("reference", help="make a reference from a work folder cut by hand")
    ref.add_argument("folder", type=Path)
    ev = sub.add_parser("evaluate", help="compare proposed cuts with a reference")
    ev.add_argument("reference", type=Path)
    ev.add_argument("cuts", type=Path)
    for name in ("crossval", "train", "adaptive"):
        p = sub.add_parser(name)
        p.add_argument("references", type=Path, nargs="*", help="default: every file in data/reference")
    for name in ("crossval-score", "train-score"):
        p = sub.add_parser(name)
        p.add_argument("references", type=Path, nargs="*", help="default: those in data/reference with a score")
        p.add_argument("--scores", type=Path, required=True)
    au = sub.add_parser("auto")
    au.add_argument("--input", type=Path, required=True)
    au.add_argument("--output", type=Path, required=True)
    pg = sub.add_parser("pages")
    pg.add_argument("pdf", type=Path)
    pg.add_argument("--pages", default="")
    te = sub.add_parser("template")
    te.add_argument("reference", type=Path)
    te.add_argument("audio", type=Path, nargs="+")
    te.add_argument("--out", type=Path)
    st = sub.add_parser("structure")
    st.add_argument("pdf", type=Path)
    st.add_argument("--reference", type=Path)
    mp = sub.add_parser("map")
    mp.add_argument("pdf", type=Path)
    mp.add_argument("--pages", default="1-12", help="1-based pages: 1-12,84,90-92")
    mp.add_argument("--whole", action="store_true", help="read all the pages, so that the rules see what comes before; show the chosen ones")
    mp.add_argument("--language", default="it", help="the sung one")
    ck = sub.add_parser("check")
    ck.add_argument("pdf", type=Path)
    ck.add_argument("--pages", required=True, help="1-based pages: 150,151")
    ck.add_argument("--language", default="it", help="the sung one")
    cr = sub.add_parser("check-rhythm")
    cr.add_argument("pdf", type=Path)
    cr.add_argument("--pages", required=True, help="1-based pages, in order: 150-154")
    cr.add_argument("--language", default="it", help="the sung one")
    mx = sub.add_parser("musicxml")
    mx.add_argument("pdf", type=Path)
    mx.add_argument("--language", default="it", help="the sung one")
    mx.add_argument("--out", type=Path)
    mx.add_argument("--pages", default="", help="1-based pages, to try a passage: 80-90,120")
    ca = sub.add_parser("catalogue", help="the page of every musical symbol the reader knows")
    ca.add_argument("--out", type=Path)
    so = sub.add_parser("sound")
    so.add_argument("score", type=Path)
    so.add_argument("--bars", default="", help="from 1: 120-160")
    so.add_argument("--tempo", type=float, default=90.0, help="quarter notes in a minute")
    so.add_argument("--out", type=Path)
    fo = sub.add_parser("form")
    fo.add_argument("score", type=Path)
    fo.add_argument("--out", type=Path)
    cu = sub.add_parser("cuts")
    cu.add_argument("reference", type=Path)
    args = parser.parse_args(argv)

    if args.command == "pages":  # before anything heavy is loaded: the app is waiting for the page
        from caesura_analysis.score import pages

        count = pages.page_count(str(args.pdf))
        asked = [int(p) for p in args.pages.split(",") if p]
        print(json.dumps({"count": count, "files": {p: str(pages.render(str(args.pdf), p - 1)) for p in asked if 0 < p <= count}}))
        return 0

    from caesura_analysis import REPO_ROOT
    from caesura_analysis.evaluation import metrics, reference

    if args.command == "reference":
        r = reference.build(args.folder)
        path = reference.save(r)
        acts = sorted({s["act"] for s in r["sections"]})
        print(f"{path}: {len(r['sections'])} sections, {len(acts)} acts, {r['duration'] / 60:.1f} min")
    elif args.command in ("crossval", "train", "adaptive"):
        from caesura_analysis.tasks.audio_cuts import train as audio_train

        paths = args.references or sorted(reference.REFERENCE_DIR.glob("*.json"))
        refs = [reference.load(p) for p in paths]
        if args.command in ("crossval", "adaptive"):
            keys = ["opera", "true_cuts", "proposed_cuts", "median_error", "within_1s", "within_3s", "precision@3.0",
                    "recall@3.0", "f@3.0", "f@0.5"]
            rows = audio_train.crossval(refs) if args.command == "crossval" else audio_train.crossval_adaptive(refs)
            print("  ".join(f"{k:>13}" for k in keys))
            for r in rows:
                print("  ".join(f"{r[k]:>13.3f}" if isinstance(r[k], float) else f"{str(r[k])[:13]:>13}" for k in keys))
        else:
            model = audio_train.train(refs)
            model.save(audio_train.model_path())
            print(f"model trained on {', '.join(model.trained_on)} -> {audio_train.model_path()} (threshold {model.threshold:.2f})")
    elif args.command == "template":
        _template(args)
    elif args.command == "auto":
        return _auto(args)
    elif args.command in ("crossval-score", "train-score"):
        _score_model(args)
    elif args.command == "cuts":
        from caesura_analysis.tasks.audio_cuts import run as audio_cuts

        print(json.dumps(audio_cuts({"files": reference.load(args.reference)["files"]}), indent=1))
    elif args.command == "map":
        from caesura_analysis.score import languages, music, pages, report

        languages.use(args.language)

        chosen = _page_list(args.pages)
        pdf = str(args.pdf)
        if args.whole:
            whole = music.map_pages(pdf, list(range(pages.page_count(pdf))), notes="heads")
            chosen_maps = [m for m in whole if m.page in set(chosen)]
            print(report.write(pdf, chosen_maps, args.pdf.stem, whole=whole))
        else:
            print(report.write(pdf, music.map_pages(pdf, chosen, notes=True), args.pdf.stem))
    elif args.command == "check":
        from caesura_analysis.score import check, languages, music

        languages.use(args.language)
        print(check.write(str(args.pdf), music.map_pages(str(args.pdf), _page_list(args.pages), notes="heads"), args.pdf.stem))
    elif args.command == "check-rhythm":
        from caesura_analysis.score import languages, music, rhythmcheck

        languages.use(args.language)
        maps = music.map_pages(str(args.pdf), _page_list(args.pages), notes="heads")
        print(rhythmcheck.write(str(args.pdf), maps, args.pdf.stem))
    elif args.command == "musicxml":
        from caesura_analysis.tasks.score_cuts import auto

        print(auto.musicxml_of(str(args.pdf), args.out or REPO_ROOT / "data" / "analysis" / args.pdf.stem / f"{args.pdf.stem}.mxl",
                               args.language, only=_page_list(args.pages) if args.pages else None))
    elif args.command == "catalogue":
        from caesura_analysis.score import catalogue

        print(catalogue.write(args.out or REPO_ROOT / "data" / "analysis" / "catalogue.html"))
    elif args.command == "sound":
        from caesura_analysis.score import sound

        first, _, last = args.bars.partition("-")
        out = args.out or REPO_ROOT / "data" / "analysis" / args.score.stem / f"sound{'-' + args.bars if args.bars else ''}.wav"
        print(sound.write(args.score, out, int(first or 1), int(last or first or 10 ** 6), args.tempo))
    elif args.command == "form":
        from caesura_analysis.form import analyse, reader
        from caesura_analysis.form import report as form_report

        piece = reader.read(args.score)
        root = analyse.analyse(piece)
        out = args.out or REPO_ROOT / "data" / "analysis" / args.score.stem / "form.html"
        form_report.write(piece, root, out)
        out.with_suffix(".json").write_text(json.dumps(root.to_json(), ensure_ascii=False, indent=1), encoding="utf-8")
        print("\n".join(analyse.lines(root)))
        print(out)
    elif args.command == "structure":
        from caesura_analysis.score import structure
        from caesura_analysis.evaluation.structure import compare

        s = structure.run(str(args.pdf))
        if args.reference:
            r = compare(s, reference.load(args.reference))
            print(json.dumps({k: v for k, v in r.items()}, ensure_ascii=False, indent=1))
        else:
            print(json.dumps(s, ensure_ascii=False, indent=1))
    elif args.command == "evaluate":
        r = reference.load(args.reference)
        data = json.loads(args.cuts.read_text(encoding="utf-8"))
        proposed = data["cuts"] if isinstance(data, dict) else data
        for key, value in metrics.evaluate(reference.cuts(r), [float(c) for c in proposed]).items():
            print(f"{key:<16} {value:.3f}" if isinstance(value, float) else f"{key:<16} {value}")
    return 0


def _auto(args: argparse.Namespace) -> int:
    """One line of JSON for each step, so that the engine can show it."""
    from caesura_analysis.tasks.score_cuts import run

    def report(share: float, message: str) -> None:
        print(json.dumps({"progress": round(share, 4), "message": message}), flush=True)

    try:
        result = run(json.loads(args.input.read_text(encoding="utf-8")), report)
    except (FileNotFoundError, ValueError, RuntimeError) as e:
        print(json.dumps({"error": str(e)}), flush=True)
        return 1
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    report(1.0, "done")
    return 0


def _score_model(args: argparse.Namespace) -> None:
    from caesura_analysis.evaluation import reference
    from caesura_analysis.tasks.score_cuts import auto

    paths = [p for p in (args.references or sorted(reference.REFERENCE_DIR.glob("*.json")))
             if (args.scores / f"{p.stem}.pdf").exists()]
    refs = [reference.load(p) for p in paths]
    scores = []
    for path, ref in zip(paths, refs):
        print(f"reading {ref['title']}...", flush=True)
        known = path.with_suffix(".catalogue")  # what MusicBrainz says of it, if it was kept
        works = json.loads(known.read_text(encoding="utf-8")) if known.exists() else []
        scores.append(auto.read_score(str(args.scores / f"{path.stem}.pdf"), lambda share, message: None, ref.get("language", "it"), works))
    if args.command == "crossval-score":
        for row in auto.crossval(refs, scores):
            print(f"{row['opera'][:24]:<24} true {row['true_cuts']:>3}  proposed {row['proposed_cuts']:>3}  precision "
                  f"{row['precision@3.0']:.2f}  recall {row['recall@3.0']:.2f}  F@3 {row['f@3.0']:.2f}  F@0.5 {row['f@0.5']:.2f}")
    else:
        model = auto.train(refs, scores)
        model.save(auto.model_path())
        print(f"learnt from {', '.join(model.trained_on)} -> {auto.model_path()}")


def _template(args: argparse.Namespace) -> None:
    from caesura_analysis import REPO_ROOT
    from caesura_analysis.audio import probe
    from caesura_analysis.evaluation import reference
    from caesura_analysis.tasks.template_cuts import run
    from caesura_analysis.tasks.template_cuts.transfer import DOUBT

    files = [{"path": str(p), "duration": probe(p).duration} for p in args.audio]
    result = run({"template": reference.load(args.reference), "files": files})
    found = [s for s in result["sections"] if s["found"]]
    for s in result["sections"]:
        if s["found"]:
            minutes, seconds = divmod(s["start"], 60)
            doubt = "  ?" if s["confidence"] < DOUBT else ""
            print(f"{int(minutes):>4}:{seconds:05.2f}  {s['confidence']:.2f}{doubt:<3} {s['title']}")
        else:
            print(f"{'not found':>10}        {s['title']}")
    for e in result["extra"]:
        print(f"not in the template: {e['start'] / 60:.1f}-{e['end'] / 60:.1f} min")
    print(f"{len(found)} of {len(result['sections'])} sections; pitch moved by {result['shift']} semitones")
    out = args.out or REPO_ROOT / "data" / "template" / f"{args.audio[0].stem}.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(f"{s['start']:.6f}\t{s['end']:.6f}\t{s['title']}\n" for s in found), encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    sys.exit(main())
