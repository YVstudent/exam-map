#!/usr/bin/env python3
"""Exam map: turn slides, learning objectives and exam info into a ranked revision map.

Usage (each step writes JSON the next step reads; `run` does all of them):

  exam_map.py ingest SLIDES_DIR_OR_FILES... -o index.json
  exam_map.py score  --index index.json --objectives los.md -o coverage.json
  exam_map.py plan   --coverage coverage.json --exam exam.json --signals signals.json -o plan.json
  exam_map.py page   --plan plan.json -o revision.html
  exam_map.py report --plan plan.json -o map.md
  exam_map.py run    --materials SLIDES... --objectives los.md --exam exam.json \
                     --signals signals.json --out OUT_DIR

Only needs python-pptx and pypdfium2. OCR is used if Tesseract is installed.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from exammap import ingest, objectives, output, plan as planner, score  # noqa: E402
from exammap.textproc import SynonymIndex, load_synonyms  # noqa: E402


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8")) if path else {}


def _write_json(obj, path):
    Path(path).write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")


def do_score(index, objectives_path, synonyms_path):
    topics, derived = objectives.load(objectives_path, index)
    cov = score.score_all(index, topics, SynonymIndex(load_synonyms(synonyms_path)))
    cov["derived"] = derived
    cov["decks"] = len(index["decks"])
    cov["warnings"] = index.get("warnings", [])
    return cov


def do_plan(cov, exam, signals, today):
    p = planner.build(cov, exam, signals, today)
    p["meta"] = {"method": cov["method"], "units": cov["units_indexed"], "decks": cov.get("decks", 0),
                 "derived": cov.get("derived", False), "warnings": cov.get("warnings", []), "summary": cov["summary"]}
    return p


def summary_text(p) -> str:
    lines = [f"Coverage of objectives: " + ", ".join(f"{k} {v}" for k, v in p["meta"]["summary"].items())]
    for tier in (1, 2, 3):
        names = [f"{t['name']} ({t['coverage']} {t['score']})" for t in p["topics"] if t["tier"] == tier]
        lines.append(f"Tier {tier}: " + ("; ".join(names) or "none"))
    if p["ruled_out"]:
        lines.append("Ruled out: " + "; ".join(r["what"] for r in p["ruled_out"]))
    if p["cuts"]:
        lines.append("Cut for time: " + "; ".join(f"{c['topic']} {c['action']}" for c in p["cuts"]))
    lines.append(f"Time needed {p['needed']} min, available before the final day {p['capacity']} min")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("ingest", help="read slides and documents into index.json")
    a.add_argument("paths", nargs="+")
    a.add_argument("-o", "--out", default="index.json")
    a.add_argument("--ocr", choices=["auto", "on", "off"], default="auto")
    a.add_argument("--exclude", nargs="*", default=[], help="skip files whose name contains any of these")

    a = sub.add_parser("score", help="measure how well the slides cover each objective")
    a.add_argument("--index", required=True)
    a.add_argument("--objectives", help="Markdown, text or CSV; omit to derive from slide titles")
    a.add_argument("--synonyms", help="extra abbreviations, one 'abg = arterial blood gas' per line")
    a.add_argument("-o", "--out", default="coverage.json")

    a = sub.add_parser("plan", help="weight, tier and schedule topics")
    a.add_argument("--coverage", required=True)
    a.add_argument("--exam", required=True)
    a.add_argument("--signals")
    a.add_argument("--today", default=date.today().isoformat())
    a.add_argument("-o", "--out", default="plan.json")

    a = sub.add_parser("page", help="write the interactive revision page")
    a.add_argument("--plan", required=True)
    a.add_argument("--fill", help="JSON of objective id -> {label, url, note} for gaps, checked sources only")
    a.add_argument("-o", "--out", default="revision.html")

    a = sub.add_parser("report", help="write the Markdown map")
    a.add_argument("--plan", required=True)
    a.add_argument("--fill")
    a.add_argument("-o", "--out", default="map.md")

    a = sub.add_parser("run", help="all steps in one go")
    a.add_argument("--materials", nargs="+", required=True)
    a.add_argument("--objectives")
    a.add_argument("--synonyms")
    a.add_argument("--exam", required=True)
    a.add_argument("--signals")
    a.add_argument("--fill")
    a.add_argument("--today", default=date.today().isoformat())
    a.add_argument("--ocr", choices=["auto", "on", "off"], default="auto")
    a.add_argument("--exclude", nargs="*", default=[])
    a.add_argument("--out", default="exam-map-out")

    args = ap.parse_args(argv)

    if args.cmd == "ingest":
        idx = ingest.build_index(args.paths, args.ocr, args.exclude)
        ingest.save(idx, args.out)
        print(ingest.summarise(idx))
    elif args.cmd == "score":
        cov = do_score(_read_json(args.index), args.objectives, args.synonyms)
        _write_json(cov, args.out)
        print("Coverage: " + ", ".join(f"{k} {v}" for k, v in cov["summary"].items()))
    elif args.cmd == "plan":
        p = do_plan(_read_json(args.coverage), _read_json(args.exam), _read_json(args.signals), args.today)
        _write_json(p, args.out)
        print(summary_text(p))
    elif args.cmd == "page":
        output.write_page(_read_json(args.plan), args.out, _read_json(args.fill))
        print(f"Wrote {args.out}")
    elif args.cmd == "report":
        output.write_report(_read_json(args.plan), args.out, _read_json(args.fill))
        print(f"Wrote {args.out}")
    elif args.cmd == "run":
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        idx = ingest.build_index(args.materials, args.ocr, args.exclude)
        ingest.save(idx, out / "index.json")
        print(ingest.summarise(idx))
        cov = do_score(idx, args.objectives, args.synonyms)
        _write_json(cov, out / "coverage.json")
        p = do_plan(cov, _read_json(args.exam), _read_json(args.signals), args.today)
        _write_json(p, out / "plan.json")
        fill = _read_json(args.fill)
        output.write_page(p, out / "revision.html", fill)
        output.write_report(p, out / "map.md", fill)
        print(summary_text(p))
        print(f"Wrote {out / 'revision.html'} and {out / 'map.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
