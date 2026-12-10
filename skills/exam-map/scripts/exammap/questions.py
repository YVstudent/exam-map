"""The question loop: brief a writer, check what it wrote against the slides, and grade answers.

1. `make_brief` picks the objectives worth practising (every objective in a tier 1 topic, and any thin
   objective that still has a slide behind it) and bundles each with the text of its best slides.
2. A writer turns the brief into questions: the student's own Claude (following references/writer.md),
   or a local model through `run_local` so slide text never leaves the machine.
3. A checker reviews each question with only its cited slides (references/checker.md).
4. `check` then applies hard rules nobody can talk round: the cited slides exist, the supporting quote
   is really on them, the keyed answer's words are there, the format is sound. Anything that fails is
   rejected with its reasons. Only kept questions reach the revision page.
"""
from __future__ import annotations

import base64
import difflib
import ipaddress
import json
import re
import socket
import urllib.parse
import urllib.request
from pathlib import Path

from .textproc import fuzzy_key, tokens

REFERENCES = Path(__file__).resolve().parents[2] / "references"
TYPES = ("sba", "vsa", "picture")
BANNED_OPTIONS = re.compile(r"\b(all|none|both) of the (above|options)\b|\bboth [a-e] and [a-e]\b", re.I)
MAX_SLIDES_PER_OBJECTIVE = 4


# ---------------------------------------------------------------- the brief

def _slide_lookup(index: dict) -> dict:
    out = {}
    for d in index["decks"]:
        for u in d["units"]:
            out[(d["name"], u["n"])] = (d, u)
    return out


def make_brief(plan: dict, index: dict, per_objective: int = 2) -> dict:
    slides = _slide_lookup(index)
    targets, skipped = [], []
    tier_of = {t["id"]: t["tier"] for t in plan["topics"]}
    for t in plan["weighed"]:
        tier = tier_of.get(t["id"], 3)
        for o in t["objectives"]:
            weak = o["coverage"] in ("Thin", "Missing")
            if tier != 1 and not weak:
                continue
            refs = [r for r in o.get("refs", []) if r.get("score", 0) > 0][:MAX_SLIDES_PER_OBJECTIVE]
            if not refs or o["coverage"] == "Missing":
                skipped.append({"topic": t["name"], "objective": o["id"], "text": o["text"],
                                "why": "No slide to ground a question on. Fill the gap first."})
                continue
            items, images = [], []
            for r in refs:
                d, u = slides.get((r["deck"], r["n"]), (None, None))
                if not u:
                    continue
                items.append({"deck": d["name"], "slide": u["n"], "title": u.get("title", ""),
                              "text": u.get("text", ""), "notes": u.get("notes", "")})
                images.extend(u.get("image_files", []))
            targets.append({"topic": t["id"], "topic_name": t["name"], "tier": tier, "objective": o["id"],
                            "text": o["text"], "coverage": o["coverage"], "count": per_objective,
                            "slides": items, "images": images})
    return {"version": 1, "exam": plan["exam"].get("name", ""), "targets": targets, "skipped": skipped}


def brief_markdown(brief: dict) -> str:
    rules = (REFERENCES / "writer.md").read_text(encoding="utf-8") if (REFERENCES / "writer.md").exists() else ""
    L = [f"# Question brief: {brief['exam']}", "", rules, "", "# Objectives and their slides", ""]
    for tg in brief["targets"]:
        L.append(f"## {tg['objective']} ({tg['topic_name']}, topic {tg['topic']}, tier {tg['tier']}, {tg['coverage']})")
        L.append(f"Objective: {tg['text']}")
        L.append(f"Write {tg['count']} question{'s' if tg['count'] != 1 else ''}.")
        if tg["images"]:
            L.append("Images you may use for a picture question: " + ", ".join(tg["images"]))
        for s in tg["slides"]:
            L.append(f"\n### {s['deck']}, slide {s['slide']}: {s['title']}\n{s['text']}")
            if s["notes"]:
                L.append(f"Speaker notes: {s['notes']}")
        L.append("")
    if brief["skipped"]:
        L.append("# Not briefed (no slide to ground a question)")
        L.extend(f"- {s['objective']}: {s['text']}" for s in brief["skipped"])
    return "\n".join(L)


# ---------------------------------------------------------------- hard checks

def _norm(s: str) -> str:
    s = s.lower().replace("’", "'")
    s = re.sub(r"[^a-z0-9%./+-]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _quote_on_slide(quote: str, text: str) -> bool:
    q, t = _norm(quote), _norm(text)
    if len(q.split()) < 3:
        return False
    if q in t:
        return True
    words, qn = t.split(), len(q.split())
    best = 0.0
    for i in range(0, max(1, len(words) - qn + 1)):
        window = " ".join(words[i:i + qn + 2])
        best = max(best, difflib.SequenceMatcher(None, q, window).ratio())
        if best >= 0.92:
            return True
    return False


def _words_on_slide(answer: str, slide_tokens: set) -> float:
    toks = tokens(answer)
    if not toks:
        return 0.0
    hit = sum(1 for t in toks if t in slide_tokens or fuzzy_key(t) in slide_tokens)
    return hit / len(toks)


def answer_text(q: dict) -> str:
    if q.get("type") == "sba":
        try:
            return q["options"][int(q["answer"])]
        except Exception:
            return ""
    if q.get("type") == "vsa":
        a = q.get("answers") or []
        return a[0] if a else ""
    return ""


def check(questions: list[dict], index: dict, plan: dict, images_dir: str | Path | None = None,
          require_review: bool = False) -> dict:
    slides = _slide_lookup(index)
    topic_ids = {t["id"] for t in plan["weighed"]}
    objective_topic = {o["id"]: t["id"] for t in plan["weighed"] for o in t["objectives"]}
    image_files = {f for d in index["decks"] for u in d["units"] for f in u.get("image_files", [])}
    kept, rejected, seen_stems = [], [], []
    for n, q in enumerate(questions, start=1):
        q = dict(q)
        q.setdefault("id", f"q{n}")
        errs = []
        typ = q.get("type")
        if typ not in TYPES:
            errs.append(f"type must be one of {', '.join(TYPES)}")
        if q.get("topic") not in topic_ids:
            if objective_topic.get(q.get("objective")):
                q["topic"] = objective_topic[q["objective"]]
            else:
                errs.append("topic is not one of this exam's topics")
        stem = (q.get("stem") or "").strip()
        if len(stem) < 12:
            errs.append("stem is missing or too short")
        if "—" in json.dumps(q, ensure_ascii=False):
            errs.append("contains an em dash")
        if typ == "sba":
            opts = q.get("options") or []
            if not 4 <= len(opts) <= 5:
                errs.append("an sba needs 4 or 5 options")
            if len({_norm(o) for o in opts}) != len(opts):
                errs.append("two options are the same")
            if any(BANNED_OPTIONS.search(o) for o in opts):
                errs.append("uses 'all/none of the above' or a combined option")
            if not isinstance(q.get("answer"), int) or not 0 <= q["answer"] < len(opts):
                errs.append("answer must be the index of one option")
        elif typ == "vsa":
            ans = q.get("answers") or []
            if not ans or not all(isinstance(a, str) and 1 <= len(a.split()) <= 4 for a in ans):
                errs.append("a vsa needs accepted answers of 1 to 4 words")
        elif typ == "picture":
            hs = q.get("hotspot") or {}
            try:
                x, y, w, h = (float(hs[k]) for k in ("x", "y", "w", "h"))
                if not (0 <= x and 0 <= y and w > 0 and h > 0 and x + w <= 100.5 and y + h <= 100.5):
                    errs.append("hotspot box is outside the image")
                elif w * h > 2500:
                    errs.append("hotspot covers more than a quarter of the image")
            except Exception:
                errs.append("hotspot needs x, y, w, h in percent")
            if q.get("image") not in image_files:
                errs.append("image is not one of the slide images")
        cites = q.get("cites") or []
        cited = []
        for c in cites:
            hit = slides.get((c.get("deck"), int(c.get("slide", -1)) if str(c.get("slide", "")).lstrip("-").isdigit() else -1))
            if hit:
                cited.append(hit)
            else:
                errs.append(f"cited slide not found: {c.get('deck')} {c.get('slide')}")
        if not cites:
            errs.append("no cited slide")
        cited_text = " ".join(f"{u.get('title', '')} {u.get('text', '')} {u.get('notes', '')}" for _, u in cited)
        if cited:
            if not _quote_on_slide(q.get("support", ""), cited_text):
                errs.append("the support quote is not on the cited slides")
            ans = answer_text(q)
            if ans:
                cited_tokens = set(tokens(cited_text))
                cited_tokens |= {fuzzy_key(t) for t in cited_tokens}
                if _words_on_slide(ans, cited_tokens) < 0.6:
                    errs.append("the keyed answer is not on the cited slides")
        if not (q.get("explanation") or "").strip():
            errs.append("no explanation")
        rev = q.get("review")
        if isinstance(rev, dict) and rev.get("ok") is False:
            errs.append("the checker review rejected it: " + "; ".join(rev.get("problems", []))[:200])
        elif require_review and not isinstance(rev, dict):
            errs.append("no checker review")
        for prev in seen_stems:
            if difflib.SequenceMatcher(None, _norm(stem), prev).ratio() > 0.9:
                errs.append("near duplicate of an earlier question")
                break
        if errs:
            rejected.append({**q, "errors": errs})
        else:
            seen_stems.append(_norm(stem))
            kept.append(q)
    images = {}
    if images_dir:
        for q in kept:
            if q.get("type") == "picture" and q["image"] not in images:
                p = Path(images_dir) / q["image"]
                if p.exists():
                    mime = "image/jpeg" if p.suffix.lower() in (".jpg", ".jpeg") else "image/png"
                    images[q["image"]] = f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()
    return {"version": 1, "kept": kept, "rejected": rejected, "images": images,
            "summary": {"written": len(questions), "kept": len(kept), "rejected": len(rejected)}}


# ---------------------------------------------------------------- local model mode

def _is_local(url: str) -> bool:
    host = urllib.parse.urlparse(url).hostname or ""
    if host in ("localhost",) or host.endswith(".local"):
        return True
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(host, None)}
    except OSError:
        return False
    return all(ipaddress.ip_address(a).is_private or ipaddress.ip_address(a).is_loopback for a in addrs)


def _chat(endpoint: str, model: str, system: str, user: str, timeout: int = 600) -> str:
    """OpenAI-compatible chat call (Ollama, llama.cpp server, LM Studio, vLLM all speak it)."""
    url = endpoint.rstrip("/") + "/chat/completions"
    body = json.dumps({"model": model, "temperature": 0.2, "stream": False,
                       "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def _json_from(text: str):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        return json.loads(m.group(0)) if m else None


def run_local(brief: dict, endpoint: str, model: str, allow_remote: bool = False, log=print) -> dict:
    if not allow_remote and not _is_local(endpoint):
        raise SystemExit(f"{endpoint} is not on this machine or your local network. Local mode keeps slide text "
                         "on your machine; pass --allow-remote only if you mean to send it there.")
    writer = (REFERENCES / "writer.md").read_text(encoding="utf-8")
    checker = (REFERENCES / "checker.md").read_text(encoding="utf-8")
    questions, skipped = [], []
    for tg in brief["targets"]:
        one = {**brief, "targets": [tg], "skipped": []}
        user = brief_markdown(one).split("# Objectives and their slides", 1)[-1]
        try:
            out = _json_from(_chat(endpoint, model, writer, user)) or {}
        except Exception as exc:
            log(f"{tg['objective']}: writer failed ({exc})")
            continue
        skipped.extend(out.get("skipped", []))
        for q in out.get("questions", []):
            q.setdefault("topic", tg["topic"])
            q.setdefault("objective", tg["objective"])
            cited = "\n\n".join(f"{s['deck']}, slide {s['slide']}: {s['title']}\n{s['text']}\n{s['notes']}"
                                for s in tg["slides"])
            try:
                rev = _json_from(_chat(endpoint, model, checker,
                                       f"Slides:\n{cited}\n\nQuestion:\n{json.dumps(q, ensure_ascii=False)}")) or {}
                q["review"] = {"by": f"local:{model}", "ok": bool(rev.get("ok")), "problems": rev.get("problems", [])}
            except Exception as exc:
                q["review"] = {"by": f"local:{model}", "ok": False, "problems": [f"checker failed: {exc}"]}
            questions.append(q)
        log(f"{tg['objective']}: {len(out.get('questions', []))} written")
    return {"version": 1, "generated_by": f"local:{model}", "questions": questions, "skipped": skipped}


# ---------------------------------------------------------------- answers from the page

def progress_to_signals(progress: dict, signals: dict, bank: list[dict], today: str) -> dict:
    """Fold an exported progress file (logged scores and answered questions) into signals.practice."""
    out = dict(signals)
    practice = list(signals.get("practice", []))
    for tid, entries in (progress.get("practice") or {}).items():
        for e in entries:
            practice.append({"topic_id": tid, "correct": e["correct"], "total": e["total"], "date": e.get("date", today)})
    by_topic: dict[str, list[bool]] = {}
    qtopic = {q["id"]: q["topic"] for q in bank}
    for qid, tries in (progress.get("answers") or {}).items():
        if qid in qtopic and tries:
            by_topic.setdefault(qtopic[qid], []).append(bool(tries[-1].get("correct")))
    for tid, results in by_topic.items():
        if len(results) >= 3:
            practice.append({"topic_id": tid, "correct": sum(results), "total": len(results), "date": today,
                             "source": "practice questions"})
    out["practice"] = practice
    return out
