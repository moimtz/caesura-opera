"""python -m caesura_analysis <command>

    reference <work folder>        the tracks cut by hand -> data/reference/<slug>.json
    evaluate <reference> <cuts>    how far the cuts of a JSON list (or {"cuts": [...]}) are from the reference
    crossval [references...]       audio cuts: train on all but one reference, measure on it, for each
    train [references...]          audio cuts: train on the references and keep the model (user data)
    adaptive [references...]       audio cuts as if the user had confirmed the first 30 % of each opera
    cuts <reference>               audio cuts proposed for a reference's audio (JSON on stdout)
    template <reference> <audio...> [--out labels.txt]   the sections of a recording already cut, found in another one
                                   (several files are one after the other); Audacity labels, to import in the app
    structure <score.pdf> [--reference <ref.json>]   the structure read from a full score (and how it matches)
    map <score.pdf> [--pages 1-12,84]                how the app reads the pages: data/analysis/<score>/report.html
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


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
    cu = sub.add_parser("cuts")
    cu.add_argument("reference", type=Path)
    args = parser.parse_args(argv)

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
    elif args.command == "cuts":
        from caesura_analysis.tasks.audio_cuts import run as audio_cuts

        print(json.dumps(audio_cuts({"files": reference.load(args.reference)["files"]}), indent=1))
    elif args.command == "map":
        from caesura_analysis.score import music, report

        chosen: list[int] = []
        for part in args.pages.split(","):
            a, _, b = part.partition("-")
            chosen += list(range(int(a) - 1, int(b or a)))
        maps = music.map_pages(str(args.pdf), chosen, notes=True)
        print(report.write(str(args.pdf), maps, args.pdf.stem))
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
