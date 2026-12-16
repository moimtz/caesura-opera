"""python -m caesura_analysis <command>

    reference <work folder>        the tracks cut by hand -> data/reference/<slug>.json
    evaluate <reference> <cuts>    how far the cuts of a JSON list (or {"cuts": [...]}) are from the reference
    crossval [references...]       audio cuts: train on all but one reference, measure on it, for each
    train [references...]          audio cuts: train on the references and keep the model (user data)
    adaptive [references...]       audio cuts as if the user had confirmed the first 30 % of each opera
    cuts <reference>               audio cuts proposed for a reference's audio (JSON on stdout)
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
    elif args.command == "cuts":
        from caesura_analysis.tasks.audio_cuts import run as audio_cuts

        print(json.dumps(audio_cuts({"files": reference.load(args.reference)["files"]}), indent=1))
    elif args.command == "map":
        from caesura_analysis.score import layout, ocr, report

        chosen: list[int] = []
        for part in args.pages.split(","):
            a, _, b = part.partition("-")
            chosen += list(range(int(a) - 1, int(b or a)))
        words = ocr.words_many(str(args.pdf), chosen, langs="ita+deu", psm=11)
        maps = [layout.build(str(args.pdf), p, words=words[p]) for p in chosen]
        layout.in_order(maps)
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


if __name__ == "__main__":
    sys.exit(main())
