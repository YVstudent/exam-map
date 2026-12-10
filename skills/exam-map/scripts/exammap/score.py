"""Match each learning objective to slides and measure how well it is covered.

Method (deterministic, offline, explainable):
1. Every slide or page is a document. Title words count twice, speaker notes
   count once. Abbreviations are expanded both ways (ABG <-> arterial blood gas).
2. Okapi BM25 ranks slides for each objective. A shared session code between
   an objective and a deck name gives a small boost.
3. Evidence = the top slide plus any slide scoring at least 35% of it (max 8).
4. Coverage is measured, not guessed:
   - recall: share of the objective's content words found in the evidence,
     weighted by rarity (rare words like "spectrin" matter more than "blood"),
   - support: how many slides substantially cover it,
   - depth: whether the evidence has numbers, mechanism and clinical links.
   These give a 0 to 100 score and a label: Full, Partial, Thin or Missing.
   Missing words are listed, so the student sees what the slides lack.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from .textproc import SynonymIndex, depth_signals, fuzzy_key, idf, tokens, tokens_with_surface

K1, B = 1.2, 0.75
EVIDENCE_RATIO = 0.35
MAX_EVIDENCE = 8
CODE_BOOST = 1.25
WINDOW = 2  # neighbouring slides either side that count as one stretch of teaching

BANDS = {"Missing": (0, 29), "Thin": (30, 59), "Partial": (60, 84), "Full": (85, 100)}
THRESHOLDS = {"missing_recall": 0.3, "thin_recall": 0.6, "never_recall": 0.9, "full_recall": 0.75, "full_support": 2, "full_depth": 2,
              "thin_chars": 300}


class SlideIndex:
    def __init__(self, index: dict, syn: SynonymIndex):
        self.syn = syn
        self.units = []  # (deck, unit)
        self.deck_units: dict[str, list[int]] = {}
        self.title_tokens: list[list[str]] = []
        self.deck_tokens: dict[str, set] = {}
        self.docs: list[Counter] = []
        self.sets: list[set] = []
        self.lengths: list[int] = []
        for d in index["decks"]:
            dt = syn.expand_doc(tokens(re.sub(r"[_-]+", " ", d["name"])))
            self.deck_tokens[d["id"]] = set(dt) | {fuzzy_key(t) for t in dt}
            for u in d["units"]:
                toks = tokens(u.get("title", "")) * 2 + tokens(u.get("text", "")) + tokens(u.get("notes", ""))
                toks = syn.expand_doc(toks)
                c = Counter(toks)
                self.deck_units.setdefault(d["id"], []).append(len(self.units))
                self.title_tokens.append(syn.expand_doc(tokens(u.get("title", ""))))
                self.units.append((d, u))
                self.docs.append(c)
                self.sets.append(set(c) | {fuzzy_key(t) for t in c})
                self.lengths.append(len(toks))
        self.n = len(self.docs)
        self.avgdl = (sum(self.lengths) / self.n) if self.n else 1.0
        df: Counter = Counter()
        for c in self.docs:
            df.update(c.keys())
        self.idf = {t: idf(self.n, f) for t, f in df.items()}
        self.max_idf = idf(self.n, 0) if self.n else 1.0

    def token_idf(self, t: str) -> float:
        return self.idf.get(t, self.max_idf)

    def bm25(self, query: list[str]) -> list[float]:
        scores = [0.0] * self.n
        qc = Counter(query)
        for t, qtf in qc.items():
            w = self.idf.get(t)
            if w is None:
                continue
            for i, c in enumerate(self.docs):
                f = c.get(t)
                if not f:
                    continue
                denom = f + K1 * (1 - B + B * self.lengths[i] / self.avgdl)
                scores[i] += w * f * (K1 + 1) / denom * (1 + 0.2 * (qtf - 1))
        return scores


def _codes(text: str) -> set[str]:
    return set(re.findall(r"\b\d+\.\d+\b", text))


def _compress(nums: list[int]) -> str:
    nums = sorted(set(nums))
    parts, start, prev = [], None, None
    for n in nums:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            parts.append(f"{start}" if start == prev else f"{start}-{prev}")
            start = prev = n
    if start is not None:
        parts.append(f"{start}" if start == prev else f"{start}-{prev}")
    return ", ".join(parts)


def format_refs(refs: list[dict], limit_decks: int = 3) -> str:
    """refs: [{deck, kind, n}] -> 'Deck A slides 3-5, 9; Deck B p. 2'"""
    by_deck: dict[str, dict] = {}
    for r in refs:
        e = by_deck.setdefault(r["deck"], {"kind": r["kind"], "ns": []})
        e["ns"].append(r["n"])
    out = []
    for name, e in list(by_deck.items())[:limit_decks]:
        word = {"pptx": "slide", "pdf": "p."}.get(e["kind"], "section")
        plural = word + ("s" if word in ("slide", "section") and len(set(e["ns"])) > 1 else "")
        out.append(f"{name} {plural} {_compress(e['ns'])}")
    return "; ".join(out)


def score_objective(si: SlideIndex, text: str, code: str = "") -> dict:
    pairs = tokens_with_surface(text, drop_lo_verbs=True)
    qtoks = [p[0] for p in pairs]
    concepts = si.syn.concepts(qtoks, [p[1] for p in pairs])
    query = [t for _, alts in concepts for alt in alts for t in alt]
    scores = si.bm25(query) if query else [0.0] * si.n
    codes = _codes(code + " " + text)
    if codes:
        for i, (d, _u) in enumerate(si.units):
            if codes & _codes(d["name"] + " " + d["file"]):
                scores[i] *= CODE_BOOST
    order = sorted(range(si.n), key=lambda i: -scores[i])
    top = scores[order[0]] if order else 0.0
    candidates = [i for i in order[:MAX_EVIDENCE] if top > 0 and scores[i] >= EVIDENCE_RATIO * top]

    # Coverage must sit together: score the best window of neighbouring slides in one deck,
    # so words scattered across unrelated decks do not count as coverage.
    weights = []
    for label, alts in concepts:
        weights.append(max(si.token_idf(t) for alt in alts for t in alt))
    w_all = sum(weights) or 1.0

    def window_of(i):
        d, u = si.units[i]
        return [j for j in si.deck_units[d["id"]] if abs(si.units[j][1]["n"] - u["n"]) <= WINDOW]

    wins = [window_of(i) for i in candidates]
    wscores = [sum(scores[j] for j in w) for w in wins]
    max_ws = max(wscores, default=0.0) or 1.0
    best = None
    for i, win, ws in zip(candidates, wins, wscores):
        toks: set = set(si.deck_tokens[si.units[i][0]["id"]])  # a deck called "ECG basics" is about ECGs
        for j in win:
            toks |= si.sets[j]
        hits = [any(all(t in toks or fuzzy_key(t) in toks for t in alt) for alt in alts) for _, alts in concepts]
        rec = sum(w for w, h in zip(weights, hits) if h) / w_all
        # a slide titled with the objective's words is where it is taught
        ttoks = set()
        for j in win:
            ttoks |= set(si.title_tokens[j])
        trec = sum(w for w, (_, alts) in zip(weights, concepts) if any(all(t in ttoks for t in alt) for alt in alts)) / w_all
        key = (0.75 * rec + 0.15 * ws / max_ws + 0.10 * trec, rec)
        if best is None or key > best[0]:
            best = (key, i, win, hits)
    if best is None:
        recall, window, hits = 0.0, [], [False] * len(concepts)
    else:
        (_, recall), _i, window, hits = best
    found = [c[0] for c, h in zip(concepts, hits) if h]
    missing = [c[0] for c, h in zip(concepts, hits) if not h]
    evidence = sorted([j for j in window if scores[j] > 0], key=lambda j: -scores[j])
    wtop = scores[evidence[0]] if evidence else 0.0
    strong = [j for j in evidence if scores[j] >= 0.4 * wtop]
    support = len(strong)
    ev_text = " ".join((si.units[i][1].get("title", "") + " " + si.units[i][1].get("text", "") + " "
                        + si.units[i][1].get("notes", "")) for i in evidence)
    sig = depth_signals(ev_text)
    depth = sum(sig.values())
    # other strong matches elsewhere are still useful as references
    others = [i for i in candidates if i not in window][:3]
    evidence_refs = evidence + others

    # Words of the objective that appear nowhere in the material are the strongest sign of a gap:
    # either it is not taught in these slides, or it is taught under another name.
    never = [c[0] for c, h in zip(concepts, hits) if not h and all(all(t not in si.idf for t in alt) for alt in c[1])]

    T = THRESHOLDS
    if not evidence or recall < T["missing_recall"]:
        label = "Missing"
    elif (recall < T["thin_recall"] or (never and recall < T["never_recall"])
          or (support <= 1 and len(ev_text) < T["thin_chars"])):
        label = "Thin"
    elif recall >= T["full_recall"] and support >= T["full_support"] and depth >= T["full_depth"]:
        label = "Full"
    else:
        label = "Partial"
    raw = 0 if not evidence else round(100 * (0.65 * recall + 0.2 * min(support, 3) / 3 + 0.15 * depth / 3))
    lo, hi = BANDS[label]
    pct = max(lo, min(hi, raw))  # the number always agrees with the label

    refs = [{"deck": si.units[i][0]["name"], "kind": si.units[i][0]["kind"], "n": si.units[i][1]["n"],
             "title": si.units[i][1].get("title", "")[:80], "score": round(scores[i], 2)} for i in evidence_refs]
    caution = ""
    if never and label != "Full":
        caution = (", ".join(never) + (" is" if len(never) == 1 else " are") + " not in any of your files at all."
                   " Check whether it is taught under another name before treating it as a gap.")
    if label in ("Thin", "Missing") and not caution:
        near: dict[str, list[int]] = {}
        for i in candidates:
            for j in window_of(i):
                if "no_text" in si.units[j][1]["flags"]:
                    near.setdefault(si.units[j][0]["name"], []).append(si.units[j][1]["n"])
        if near:
            parts = [f"{name} slide{'s' if len(set(ns)) > 1 else ''} {_compress(ns)}" for name, ns in near.items()]
            caution = ("Image-only slides with no readable text sit next to the best matches ("
                       + "; ".join(parts) + "), so this may be under-counted. Check them by eye.")
    return {
        "coverage": label, "score": pct, "recall": round(recall, 2), "support": support, "depth": sig,
        "found": found, "missing": missing, "never": never, "refs": refs, "refs_text": format_refs(refs), "caution": caution,
    }


def topic_label(pct: float, weak: int, n: int) -> str:
    """A topic is only as covered as its objectives: weak ones pull it down."""
    if pct < 25:
        return "Missing"
    if n and weak / n >= 0.5:
        return "Thin"
    if weak or pct < 70:
        return "Partial"
    return "Full"


def score_all(index: dict, topics: list[dict], syn: SynonymIndex) -> dict:
    si = SlideIndex(index, syn)
    out_topics = []
    for t in topics:
        objs, units = [], set()
        for o in t["objectives"]:
            r = score_objective(si, o["text"], o.get("code", ""))
            objs.append({**o, **r})
            units.update((ref["deck"], ref["n"]) for ref in r["refs"])
        pct = sum(o["score"] for o in objs) / len(objs) if objs else 0
        refs = []
        for o in objs:
            refs.extend(r for r in o["refs"] if r["score"] > 0)
        # topic-level sources: the decks that carry most of the matches, not stray hits elsewhere
        deck_counts = Counter(r["deck"] for r in refs)
        main = {dk for dk, c in deck_counts.items() if c >= 0.25 * max(deck_counts.values(), default=0)}
        refs = [r for r in refs if r["deck"] in main]
        # keep the strongest slides only, so the plan points somewhere specific
        best: dict = {}
        for r in refs:
            k = (r["deck"], r["n"])
            if k not in best or r["score"] > best[k]["score"]:
                best[k] = r
        refs = sorted(sorted(best.values(), key=lambda r: -r["score"])[:8], key=lambda r: (r["deck"], r["n"]))
        weak = [o for o in objs if o["coverage"] in ("Thin", "Missing")]
        out_topics.append({
            "id": t["id"], "name": t["name"], "objectives": objs, "score": round(pct),
            "coverage": topic_label(pct, len(weak), len(objs)), "weak": len(weak), "slides": len(units),
            "refs_text": format_refs(refs),
        })
    counts = Counter(o["coverage"] for t in out_topics for o in t["objectives"])
    return {
        "method": "BM25 slide ranking with idf-weighted term recall (no embeddings, runs offline)",
        "units_indexed": si.n,
        "summary": {k: counts.get(k, 0) for k in ("Full", "Partial", "Thin", "Missing")},
        "topics": out_topics,
    }


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else math.nan
