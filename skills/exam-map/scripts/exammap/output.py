"""Write the revision page (HTML) and the skimmable map (Markdown)."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .plan import to_12h

TEMPLATE = Path(__file__).with_name("page_template.html")
FONTS = Path(__file__).with_name("fonts")
FONT_FACES = [  # (family, file, style): self-hosted so the page works offline; SIL OFL, licences in fonts/
    ("Piazzolla", "piazzolla-latin-wght-normal.woff2", "normal"),
    ("Piazzolla", "piazzolla-latin-wght-italic.woff2", "italic"),
    ("Bricolage Grotesque", "bricolage-grotesque-latin-wght-normal.woff2", "normal"),
]


def font_css() -> str:
    import base64

    out = []
    for family, name, style in FONT_FACES:
        f = FONTS / name
        if not f.exists():
            continue
        b64 = base64.b64encode(f.read_bytes()).decode("ascii")
        out.append(f"@font-face{{font-family:'{family}';font-style:{style};font-weight:100 900;font-display:swap;"
                   f"src:url(data:font/woff2;base64,{b64}) format('woff2')}}")
    return "\n".join(out)
LO_KEYS = ("id", "text", "code", "coverage", "score", "missing", "refs_text", "caution")


Q_KEYS = ("id", "topic", "objective", "type", "stem", "options", "answer", "answers", "image", "hotspot",
          "explanation", "cites")


def page_data(plan: dict, fill: dict | None = None, bank: dict | None = None) -> dict:
    topics = []
    for t in plan["weighed"]:
        topics.append({
            "id": t["id"], "name": t["name"], "coverage": t["coverage"], "score": t["score"],
            "weight": t["weight"], "basis": t["basis"], "guess": t["guess"], "difficulty": t["difficulty"],
            "practice": t.get("practice", []), "refs_text": t.get("refs_text", ""),
            "objectives": [{k: o.get(k) for k in LO_KEYS} for o in t["objectives"]],
        })
    meta = plan.get("meta", {})
    return {
        "exam": plan["exam"], "topics": topics, "ruled_out": plan["ruled_out"], "fill": fill or {},
        "method": meta.get("method", ""), "units": meta.get("units", 0), "decks": meta.get("decks", 0),
        "derived": meta.get("derived", False), "warnings": meta.get("warnings", []), "built": plan["today"],
        "questions": [{k: q[k] for k in Q_KEYS if k in q} for q in (bank or {}).get("kept", [])],
        "images": (bank or {}).get("images", {}),
    }


def write_page(plan: dict, path: str | Path, fill: dict | None = None, bank: dict | None = None) -> None:
    data = json.dumps(page_data(plan, fill, bank), ensure_ascii=False).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*__FONTS__*/", font_css()).replace("/*__DATA__*/", data)
    html = html.replace("<title>Exam map</title>", f"<title>{_esc(plan['exam'].get('name', 'Exam'))} map</title>")
    Path(path).write_text(html, encoding="utf-8")


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _nice(iso: str) -> str:
    d = date.fromisoformat(iso)
    return d.strftime("%a ") + str(d.day) + d.strftime(" %b")


def _mins(m: int) -> str:
    if m < 60:
        return f"{m} min"
    h, r = divmod(m, 60)
    return f"{h} hr" + (f" {r} min" if r else "")


def write_report(plan: dict, path: str | Path, fill: dict | None = None) -> str:
    e, fill = plan["exam"], fill or {}
    days_left = (date.fromisoformat(e["date"]) - date.fromisoformat(plan["today"])).days
    by_id = {t["id"]: t for t in plan["topics"]}
    L = [f"# {e.get('name', 'Exam')} map", ""]
    line = f"{_nice(e['date'])}" + (f", {to_12h(e['time'])}" if e.get("time") else "")
    if e.get("questions"):
        line += f", about {e['questions']} questions"
    if e.get("minutes"):
        line += f" in {_mins(int(e['minutes']))}"
    if e.get("format"):
        line += f" ({e['format']})"
    L += [f"**The exam:** {line}. **{days_left} days left.**", ""]

    L += ["## Start here", ""]
    first, seen = [], set()
    for b in (b for d in plan["days"] for b in d["blocks"]):
        key = b["topic"] or b["name"]
        if key not in seen and len(first) < 3:
            seen.add(key)
            first.append(b)
    for i, b in enumerate(first, 1):
        t = by_id.get(b["topic"])
        L.append(f"{i}. **{b['name']}**, {_mins(b['minutes'])}" + (f". Slides: {t['refs_text']}" if t and t.get("refs_text") else ""))
    L.append("")

    L += ["## Topics by tier", "", "| Tier | Topic | Coverage | Source slides | Weak objectives |", "|---|---|---|---|---|"]
    for t in plan["topics"]:
        weak = [o for o in t["objectives"] if o["coverage"] in ("Thin", "Missing")]
        weak_txt = "; ".join(o["text"][:60] for o in weak[:2]) + (f" (+{len(weak) - 2})" if len(weak) > 2 else "")
        L.append(f"| {t['tier']} | {t['name']} | {t['coverage']} ({t['score']}) | {t.get('refs_text', '') or 'none'} | {weak_txt or 'none'} |")
    L.append("")

    L += ["## Gaps", ""]
    gaps = [(t, o) for t in plan["topics"] for o in t["objectives"] if o["coverage"] in ("Thin", "Missing")]
    gaps.sort(key=lambda g: (g[0]["tier"], g[1]["score"]))
    if not gaps:
        L.append("None: every objective is covered on the slides.")
    for t, o in gaps:
        f = fill.get(o["id"], {})
        fill_txt = ""
        if f:
            fill_txt = " Fill from: " + (f"[{f.get('label', f['url'])}]({f['url']})" if f.get("url") else f.get("label", ""))
        miss = ", ".join(o["missing"][:6])
        L.append(f"- **{t['name']}** (tier {t['tier']}, {o['coverage']}): {o['text']}." + (f" Not on the slides: {miss}." if miss else "") + fill_txt)
    L.append("")

    L += ["## Day by day", ""]
    for d in plan["days"]:
        L.append(f"**{_nice(d['date'])}**")
        for b in d["blocks"]:
            t = by_id.get(b["topic"])
            src = f" ({t['refs_text']})" if t and t.get("refs_text") and b["kind"] == "topic" else ""
            L.append(f"- {to_12h(b['time'])}, {_mins(b['minutes'])}: {b['name']}{src}")
        if not d["blocks"]:
            L.append("- Free")
        L.append("")
    if plan["cuts"]:
        L.append("**Not enough time, so:** " + "; ".join(f"{c['topic']} {c['action']}" for c in plan["cuts"]) + ".")
        L.append("")

    L += ["## Ruled out and guesses", ""]
    for r in plan["ruled_out"]:
        L.append(f"- Ruled out: {r['what']} ({r['why']})")
    guesses = [t["name"] for t in plan["topics"] if t["guess"]]
    if guesses:
        L.append(f"- Weight is a guess (no staff signal or past paper) for: {', '.join(guesses)}.")
    meta = plan.get("meta", {})
    L.append(f"- Coverage method: {meta.get('method', '')}; {meta.get('units', 0)} slides and pages read from {meta.get('decks', 0)} files.")
    if meta.get("derived"):
        L.append("- No learning objectives were given, so they came from slide titles. The map is weaker for it.")
    for w in meta.get("warnings", []):
        L.append(f"- {w}")
    text = "\n".join(L).rstrip() + "\n"
    Path(path).write_text(text, encoding="utf-8")
    return text
