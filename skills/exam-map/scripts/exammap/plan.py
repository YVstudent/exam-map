"""Weight topics by evidence, rank into tiers and fit them into the time left.

The tiering and scheduling rules here are mirrored line for line in the
revision page (page_template.html, `ExamMap.plan`), so the page can re-tier
when the student logs practice scores. tests/test_parity.py checks the two
agree.
"""
from __future__ import annotations

import math
from datetime import date, timedelta

from .score import topic_label

COVERAGE_RANK = {"Missing": 0, "Thin": 1, "Partial": 2, "Full": 3}
DIFF_RANK = {"hard": 0, "normal": 1, "easy": 2}
BASE_MINUTES = {1: 90, 2: 45, 3: 20}
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def rnd(x: float) -> int:
    """Round half up, the same as Math.round in the page."""
    return int(math.floor(x + 0.5))


def _as_list(m):
    return m if isinstance(m, list) else [m]


def matches(topic: dict, m) -> bool:
    for s in _as_list(m):
        s = str(s).lower()
        if s in topic["name"].lower():
            return True
        if any(s in (o["text"] + " " + o.get("code", "")).lower() for o in topic.get("objectives", [])):
            return True
    return False


def apply_out(topics: list[dict], signals: dict) -> tuple[list[dict], list[dict]]:
    """Drop topics or single objectives that staff ruled out."""
    ruled_out, kept = [], []
    for t in topics:
        rule = next((r for r in signals.get("out", []) if any(str(s).lower() in t["name"].lower() for s in _as_list(r["match"]))), None)
        if rule:
            ruled_out.append({"what": t["name"], "why": rule.get("source", "ruled out")})
            continue
        objs = []
        for o in t["objectives"]:
            r = next((r for r in signals.get("out", [])
                      if any(str(s).lower() in (o["text"] + " " + o.get("code", "")).lower() for s in _as_list(r["match"]))), None)
            if r:
                ruled_out.append({"what": o["text"], "why": r.get("source", "ruled out")})
            else:
                objs.append(o)
        if objs:
            t2 = dict(t)
            t2["objectives"] = objs
            t2["score"] = round(sum(o["score"] for o in objs) / len(objs))
            weak = sum(1 for o in objs if o["coverage"] in ("Thin", "Missing"))
            t2["weak"] = weak
            t2["coverage"] = topic_label(t2["score"], weak, len(objs))
            kept.append(t2)
        else:
            ruled_out.append({"what": t["name"], "why": "all of its objectives were ruled out"})
    return kept, ruled_out


def weigh(topics: list[dict], signals: dict) -> list[dict]:
    max_lo = max((len(t["objectives"]) for t in topics), default=1) or 1
    max_sl = max((t.get("slides", 0) for t in topics), default=1) or 1
    out = []
    for t in topics:
        w, basis, evidence = 0.0, [], False
        for e in signals.get("emphasis", []):
            if matches(t, e["match"]):
                if e.get("level", "high") == "high":
                    w += 3
                    basis.append(f"Staff signal: {e.get('source', 'emphasised')}")
                else:
                    w -= 2
                    basis.append(f"Staff signal, low: {e.get('source', 'played down')}")
                evidence = True
                break
        pp = sum(int(p.get("count", 1)) for p in signals.get("past_papers", []) if matches(t, p["match"]))
        if pp:
            w += min(pp, 3)
            srcs = sorted({p.get("source", "past paper") for p in signals.get("past_papers", []) if matches(t, p["match"])})
            basis.append(f"Past papers: {pp} question{'s' if pp != 1 else ''} ({', '.join(srcs)})")
            evidence = True
        n_lo = len(t["objectives"])
        w += 2 * n_lo / max_lo
        basis.append(f"{n_lo} learning objective{'s' if n_lo != 1 else ''}")
        w += 1 * t.get("slides", 0) / max_sl
        basis.append(f"{t.get('slides', 0)} matching slides")
        diff = "normal"
        for d in signals.get("difficulty", []):
            if matches(t, d["match"]):
                diff = d.get("level", "normal")
        practice = [p for p in signals.get("practice", [])
                    if ((p.get("topic_id") == t["id"]) if "topic_id" in p
                        else matches(t, p.get("topic", p.get("match", ""))))]
        out.append({**t, "weight": round(w, 2), "basis": basis, "guess": not evidence, "difficulty": diff,
                    "practice": [{"correct": p["correct"], "total": p["total"], "date": p.get("date", "")} for p in practice]})
    return out


# ---------------------------------------------------------------- mirrored in the page


def practice_pct(t: dict):
    ps = [p for p in t.get("practice", []) if p.get("total", 0) >= 3]
    if not ps:
        return None
    last = ps[-1]
    return 100.0 * last["correct"] / last["total"]


def priority(t: dict) -> float:
    p = t["weight"]
    pct = practice_pct(t)
    if pct is not None:
        if pct < 50:
            p += 2
        elif pct < 70:
            p += 1
        elif pct >= 85:
            p -= 1
    return p


def tier_topics(topics: list[dict]) -> list[dict]:
    ranked = sorted(topics, key=lambda t: (-priority(t), t["name"]))
    n = len(ranked)
    c1, c2 = math.ceil(n / 3), math.ceil(2 * n / 3)
    out = []
    for i, t in enumerate(ranked):
        tier = 1 if i < c1 else 2 if i < c2 else 3
        pct = practice_pct(t)
        strong = pct is not None and pct >= 85
        if strong and tier == 1:
            tier = 2
        out.append({**t, "priority": priority(t), "tier": tier, "strong": strong})
    out.sort(key=lambda t: (t["tier"], COVERAGE_RANK.get(t["coverage"], 2), DIFF_RANK.get(t["difficulty"], 1),
                            -t["priority"], t["name"]))
    return out


def topic_minutes(t: dict, done: dict) -> int:
    m = BASE_MINUTES[t["tier"]]
    if t["coverage"] in ("Thin", "Missing"):
        m *= 1.25
    pct = practice_pct(t)
    if pct is not None and pct < 50:
        m *= 1.25
    m -= done.get(t["id"], 0)
    return max(0, int(5 * rnd(m / 5)))


def _parse(d: str) -> date:
    y, m, dd = (int(x) for x in d.split("-"))
    return date(y, m, dd)


def day_settings(exam: dict, d: date) -> dict:
    iso = d.isoformat()
    days = exam.get("days", {})
    base = {"start": "09:00", "hours": 2}
    base.update(exam.get("default_day", {}))
    wk = WEEKDAYS[d.weekday()]
    if wk in days:
        base.update(days[wk])
    if iso in days:
        base.update(days[iso])
    return base


def _add_minutes(hhmm: str, mins: int) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    t = h * 60 + m + mins
    return f"{(t // 60) % 24:02d}:{t % 60:02d}"


def schedule(topics: list[dict], exam: dict, today: str, done: dict | None = None) -> dict:
    done = done or {}
    sitting = int(exam.get("max_sitting_minutes", exam.get("block_minutes", 90)))
    exam_day = _parse(exam["date"])
    start = max(_parse(exam.get("start", today)), _parse(today))
    days = []
    d = start
    while d < exam_day:
        s = day_settings(exam, d)
        if not s.get("off"):
            days.append({"date": d.isoformat(), "start": s["start"], "minutes": int(rnd(float(s["hours"]) * 60))})
        d += timedelta(days=1)

    tiered = tier_topics(topics)
    need = {t["id"]: topic_minutes(t, done) for t in tiered}
    queue = [t for t in tiered if need[t["id"]] > 0]
    final = days[-1] if len(days) >= 2 else None
    study_days = days[:-1] if final else days
    capacity = sum(x["minutes"] for x in study_days)
    cuts = []

    def total():
        return sum(need[t["id"]] for t in queue)

    while queue and total() > capacity:
        t3 = [t for t in queue if t["tier"] == 3]
        t2 = [t for t in queue if t["tier"] == 2]
        if t3:
            victim = t3[-1]
            queue.remove(victim)
            cuts.append({"topic": victim["name"], "tier": 3, "action": "cut"})
        elif any(need[t["id"]] > 30 for t in t2):
            for t in t2:
                if need[t["id"]] > 30:
                    need[t["id"]] = 30
                    cuts.append({"topic": t["name"], "tier": 2, "action": "shortened to 30 min"})
        elif t2:
            victim = t2[-1]
            queue.remove(victim)
            cuts.append({"topic": victim["name"], "tier": 2, "action": "cut"})
        else:
            scale = capacity / total() if total() else 0
            for t in queue:
                need[t["id"]] = max(15, int(5 * math.floor(need[t["id"]] * scale / 5)))
            cuts.append({"topic": "All tier 1 topics", "tier": 1, "action": "shortened to fit"})
            if total() > capacity:
                while queue and total() > capacity:
                    victim = queue.pop()
                    cuts.append({"topic": victim["name"], "tier": 1, "action": "cut"})
            break

    out_days = []
    qi = 0
    left = {t["id"]: need[t["id"]] for t in queue}
    for day in study_days:
        blocks, used = [], 0
        while qi < len(queue) and used < day["minutes"]:
            t = queue[qi]
            room = day["minutes"] - used
            m = min(sitting, left[t["id"]], room)
            if 0 < left[t["id"]] - m < 15 and left[t["id"]] <= room:
                m = left[t["id"]]  # no short leftover block
            if m < 15 and left[t["id"]] > m:
                break
            blocks.append({"kind": "topic", "topic": t["id"], "name": t["name"], "tier": t["tier"], "minutes": m,
                           "time": _add_minutes(day["start"], used)})
            used += m
            left[t["id"]] -= m
            if left[t["id"]] <= 0:
                qi += 1
        out_days.append({**day, "blocks": blocks})

    if final:
        blocks = []
        mix = min(60, 5 * (final["minutes"] // 10) if final["minutes"] >= 40 else final["minutes"])
        blocks.append({"kind": "practice", "topic": None, "name": "Mixed practice questions, all tiers", "tier": 0,
                       "minutes": mix, "time": final["start"]})
        used = mix
        weakest = sorted([t for t in tiered if t["tier"] == 1],
                         key=lambda t: ((practice_pct(t) if practice_pct(t) is not None else 101), t["score"], t["name"]))
        for t in weakest[:3]:
            m = min(20, final["minutes"] - used)
            if m < 10:
                break
            blocks.append({"kind": "review", "topic": t["id"], "name": t["name"], "tier": 1, "minutes": m,
                           "time": _add_minutes(final["start"], used)})
            used += m
        out_days.append({**final, "blocks": blocks})

    ed = int(exam.get("exam_day_minutes", 0))
    if ed > 0:
        s = day_settings(exam, exam_day)
        weakest = sorted([t for t in tiered if t["tier"] == 1], key=lambda t: (t["score"], t["name"]))[:2]
        out_days.append({"date": exam_day.isoformat(), "start": s["start"], "minutes": ed, "blocks": [
            {"kind": "review", "topic": None, "name": "Quick recall only, nothing new: " + ", ".join(t["name"] for t in weakest),
             "tier": 0, "minutes": ed, "time": s["start"]}]})

    unplaced = [t["name"] for t in queue if left.get(t["id"], 0) > 0]
    return {"days": out_days, "topics": tiered, "cuts": cuts, "unplaced": unplaced,
            "capacity": capacity, "needed": sum(need[t["id"]] for t in tiered)}


def build(coverage: dict, exam: dict, signals: dict, today: str) -> dict:
    kept, ruled_out = apply_out(coverage["topics"], signals)
    weighed = weigh(kept, signals)
    plan = schedule(weighed, exam, today)
    return {"exam": exam, "today": today, "ruled_out": ruled_out, "weighed": weighed, **plan}


def to_12h(hhmm: str) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {suffix}"
