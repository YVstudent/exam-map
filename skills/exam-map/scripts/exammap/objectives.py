"""Read learning objectives into topics.

Accepted input:
- Markdown or text: `#`/`##` headings name topics; each bullet, numbered or
  coded line under a heading is one objective. A leading session code such as
  `1.2`, `LSRC 3.1` or `[2.7]` is kept as the objective's code.
- CSV with a header row containing `objective` (or `outcome`) and optionally
  `topic` and `code`.
- No file: objectives are derived from slide titles (one topic per deck), and
  the map says it is weaker for it.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

CODE_RE = re.compile(r"^\s*(?:\[)?((?:LSRC|LO|SLO|Session)?\s*\d+(?:\.\d+){0,3}[a-z]?)(?:\])?\s*[:.)\-]\s+", re.I)
BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)]|[a-z][.)])\s+")
GENERIC_TITLES = {"learning outcomes", "learning objectives", "objectives", "outcomes", "summary", "questions",
                  "any questions", "references", "further reading", "contents", "overview", "introduction", "thank you"}


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().rstrip(".;")


def parse_text(text: str) -> list[dict]:
    topics: list[dict] = []
    current = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        h = re.match(r"^\s*#{1,6}\s+(.*)", line)
        if h:
            current = {"name": _clean(h.group(1)), "objectives": []}
            topics.append(current)
            continue
        body = BULLET_RE.sub("", line)
        code = ""
        m = CODE_RE.match(body)
        if m:
            code = re.sub(r"\s+", " ", m.group(1)).strip()
            body = body[m.end():]
        body = _clean(body)
        if len(body) < 8:
            continue
        if current is None:
            current = {"name": "Objectives", "objectives": []}
            topics.append(current)
        current["objectives"].append({"text": body, "code": code})
    return [t for t in topics if t["objectives"]]


def parse_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    by_topic: dict[str, dict] = {}
    for r in rows:
        low = {k.lower().strip(): (v or "").strip() for k, v in r.items() if k}
        text = low.get("objective") or low.get("outcome") or low.get("lo") or ""
        if not text:
            continue
        name = low.get("topic") or low.get("session") or "Objectives"
        by_topic.setdefault(name, {"name": name, "objectives": []})["objectives"].append(
            {"text": _clean(text), "code": low.get("code", "")})
    return list(by_topic.values())


def derive_from_index(index: dict) -> list[dict]:
    topics = []
    for d in index["decks"]:
        seen, objs = set(), []
        for u in d["units"]:
            t = _clean(u.get("title", ""))
            if len(t) < 4 or t.lower() in GENERIC_TITLES or t.lower() in seen:
                continue
            seen.add(t.lower())
            objs.append({"text": t, "code": ""})
        if objs:
            topics.append({"name": d["name"], "objectives": objs})
    return topics


def load(path: str | None, index: dict) -> tuple[list[dict], bool]:
    """Return (topics, derived). Each topic and objective gets a stable id."""
    derived = False
    if path:
        p = Path(path)
        topics = parse_csv(p) if p.suffix.lower() == ".csv" else parse_text(p.read_text(encoding="utf-8"))
    else:
        topics, derived = derive_from_index(index), True
    n = 0
    for ti, t in enumerate(topics, start=1):
        t["id"] = f"T{ti}"
        for o in t["objectives"]:
            n += 1
            o["id"] = f"L{n}"
    return topics, derived
