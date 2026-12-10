"""Text normalising shared by ingest and scoring.

Kept dependency free on purpose: a light stemmer, UK/US spelling folding,
stopwords tuned for learning objectives, and an abbreviation table that can
be extended with a user synonyms file.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")

STOPWORDS = set(
    """
a about above after again against all also am an and any are as at be because been before being below between both
but by can could did do does doing down during each few for from further had has have having he her here hers him his
how i if in into is it its itself just me more most my no nor not now of off on once only or other our out over own
same she should so some such than that the their them then there these they this those through to too under until up
very was we were what when where which while who whom why will with would you your yours via e g eg ie etc
within without whether upon onto across around per vs versus
""".split()
)

# Words that appear in almost every learning objective and say nothing about content.
LO_VERBS = set(
    """
describe describes explain explains outline outlines list lists understand understands understanding discuss discusses
identify identifies define defines recognise recognize recognises recognizes demonstrate demonstrates apply applies
compare compares contrast contrasts summarise summarize state states know knows knowledge appreciate appreciates
including include includes relevant key main principle principles role roles use using used able student students
session sessions end following basic basics common different type types importance important relation relationship
relate relates related consider considers considering awareness aware illustrate illustrates interpret interprets
evaluate evaluates analyse analyze assess assesses appraise review reviews give gives name names learning outcome
outcomes objective objectives lecture lectures plenary workshop overview introduction intro slide slides
choose chooses classify classifies distinguish distinguishes differentiate differentiates content contents lead leads
approach approaches course seen see difference differences place calculate calculates recognition recall show shows
example examples describing explaining main way ways feature features factor factors term terms
structure structures showing feel
""".split()
)

# A compact table of abbreviations common in medical teaching. Users extend it with --synonyms.
DEFAULT_ABBREVIATIONS = {
    "abg": "arterial blood gas",
    "aki": "acute kidney injury",
    "bp": "blood pressure",
    "cf": "cystic fibrosis",
    "ckd": "chronic kidney disease",
    "copd": "chronic obstructive pulmonary disease",
    "csf": "cerebrospinal fluid",
    "ct": "computed tomography",
    "cxr": "chest x-ray",
    "dvt": "deep vein thrombosis",
    "ecg": "electrocardiogram",
    "fbc": "full blood count",
    "gp": "general practitioner",
    "hb": "haemoglobin",
    "hiv": "human immunodeficiency virus",
    "ige": "immunoglobulin e",
    "igg": "immunoglobulin g",
    "mcv": "mean cell volume",
    "mhc": "major histocompatibility complex",
    "mi": "myocardial infarction",
    "mri": "magnetic resonance imaging",
    "nk": "natural killer",
    "pe": "pulmonary embolism",
    "sba": "single best answer",
    "uti": "urinary tract infection",
    "vte": "venous thromboembolism",
}

_SPELLING = [
    (re.compile(r"ae"), "e"),  # anaemia -> anemia, haem -> hem
    (re.compile(r"oe"), "e"),  # oesophagus -> esophagus
    (re.compile(r"(?<=[a-z]{3})our$"), "or"),  # tumour -> tumor
    (re.compile(r"(?<=[a-z]{3})tre$"), "ter"),  # centre -> center
]

_SUFFIXES = [
    "isations", "izations", "isation", "ization", "ations", "ation", "ically", "ical", "ities", "ity",
    "ments", "ment", "ness", "ings", "ing", "ies", "ied", "es", "ed", "ic", "al", "s",
]


_ISE_KEEP = ("wise", "rise", "cise", "mise", "vise", "guise", "tise", "noise", "poise", "raise", "praise", "cruise", "bruise")
_ISE_RE = re.compile(r"(?<=[a-z]{3})is(e|ed|es|ing|ation|ations)$")


def fold_spelling(word: str) -> str:
    for pattern, repl in _SPELLING:
        word = pattern.sub(repl, word)
    m = _ISE_RE.search(word)
    if m and not word[: m.start()].endswith(("w", "x")) and not any(
            (word[: m.start()] + "is" + "e").endswith(k) for k in _ISE_KEEP):
        word = word[: m.start()] + "iz" + m.group(1)
    return word


def stem(word: str) -> str:
    """Conservative suffix stripping. Numbers and short words are left alone."""
    if len(word) <= 3 or any(ch.isdigit() for ch in word):
        return word
    w = fold_spelling(word)
    for suf in _SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            base = w[: -len(suf)]
            if suf in ("ies", "ied"):
                base += "y"
            if suf == "s" and base.endswith("s"):  # "glass" keep
                return w
            w = base
            break
    if len(w) > 4 and w.endswith("e") and not w.endswith("ee"):
        w = w[:-1]  # valve and valves meet at "valv"
    return w


def fuzzy_key(token: str) -> str:
    """Six character prefix, so haemolysis and haemolytic meet."""
    return token[:6] if len(token) >= 7 and not token[0].isdigit() else token


_SPACED_RE = re.compile(r"(?:(?<=\s)|^)((?:[A-Za-z0-9] ){3,}[A-Za-z0-9])(?=\s|$|[.,;:])")


def fix_letter_spacing(text: str) -> str:
    """Join PDF text that came out as 'm e n i n g i t i s'.

    Words inside a spaced run are separated by two or more spaces in most
    exports, so split on those first, then drop the single spaces.
    """
    out_lines = []
    for line in text.splitlines():
        letters = re.findall(r"\S", line)
        singles = re.findall(r"(?<!\S)\S(?!\S)", line)
        if len(letters) >= 6 and len(singles) / max(len(letters), 1) > 0.7:
            parts = re.split(r"\s{2,}", line.strip())
            line = " ".join(p.replace(" ", "") for p in parts)
        else:
            line = _SPACED_RE.sub(lambda m: m.group(1).replace(" ", ""), line)
        out_lines.append(line)
    return "\n".join(out_lines)


def clean_text(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("\u2013", "-").replace("\u2014", "-")
    text = text.replace("\u2022", " ").replace("\uf0b7", " ").replace("\u25aa", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def raw_tokens(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower().replace("\u2019", "'"))


def tokens(text: str, drop_lo_verbs: bool = False) -> list[str]:
    return [s for s, _ in tokens_with_surface(text, drop_lo_verbs)]


def tokens_with_surface(text: str, drop_lo_verbs: bool = False) -> list[tuple[str, str]]:
    """(stem, the word as written) pairs, so reports can show real words."""
    out = []
    for t in raw_tokens(text):
        t = t.strip("'")
        if not t or t in STOPWORDS or (drop_lo_verbs and t in LO_VERBS):
            continue
        if len(t) == 1 and not t.isdigit():
            continue
        out.append((stem(t), t))
    return out


def load_synonyms(path: str | Path | None) -> dict[str, str]:
    table = dict(DEFAULT_ABBREVIATIONS)
    if not path:
        return table
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        short, long = (s.strip().lower() for s in line.split("=", 1))
        if short and long:
            table[short] = long
    return table


class SynonymIndex:
    """Abbreviation handling in stemmed space."""

    def __init__(self, table: dict[str, str]):
        self.short_to_long: dict[str, list[str]] = {}
        self.long_to_short: dict[tuple[str, ...], str] = {}
        for short, long in table.items():
            s = stem(short)
            seq = tuple(tokens(long))
            if not seq:
                continue
            self.short_to_long[s] = list(seq)
            self.long_to_short[seq] = s

    def expand_doc(self, toks: list[str]) -> list[str]:
        """Add the expansion of each abbreviation, and the abbreviation of each expansion."""
        extra = []
        for t in toks:
            if t in self.short_to_long:
                extra.extend(self.short_to_long[t])
        for seq, short in self.long_to_short.items():
            n = len(seq)
            for i in range(len(toks) - n + 1):
                if tuple(toks[i : i + n]) == seq:
                    extra.append(short)
                    break
        return toks + extra

    def concepts(self, toks: list[str], surface: list[str] | None = None) -> list[tuple[str, list[list[str]]]]:
        """Group query tokens into concepts with alternatives.

        Returns (label, alternatives) where each alternative is a token list.
        "arterial blood gas" and "abg" become one concept.
        """
        used = [False] * len(toks)
        concepts: list[tuple[str, list[list[str]]]] = []
        for seq, short in sorted(self.long_to_short.items(), key=lambda kv: -len(kv[0])):
            n = len(seq)
            for i in range(len(toks) - n + 1):
                if not any(used[i : i + n]) and tuple(toks[i : i + n]) == seq:
                    for j in range(i, i + n):
                        used[j] = True
                    label = " ".join(surface[i : i + n]) if surface else " ".join(seq)
                    concepts.append((label, [list(seq), [short]]))
        seen = set()
        for i, t in enumerate(toks):
            if used[i] or t in seen:
                continue
            seen.add(t)
            alts = [[t]]
            if t in self.short_to_long:
                alts.append(self.short_to_long[t])
            concepts.append((surface[i] if surface else t, alts))
        return concepts


NUMBER_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|mg|g|kg|ml|l|mmol|kpa|mmhg|days?|hours?|weeks?|years?|x\s*10|fl|pg|/)", re.I)
MECHANISM_WORDS = ("because", "leads to", "lead to", "causes", "caused by", "due to", "results in", "mechanism",
                   "pathway", "->", "therefore", "so that", "which then", "activates", "inhibits", "binds")
CLINICAL_WORDS = ("present", "symptom", "sign", "diagnos", "investigat", "treat", "manage", "first line",
                  "first-line", "examination", "red flag", "complication", "prognos", "dose", "referr", "case")


def depth_signals(text: str) -> dict[str, bool]:
    low = text.lower()
    return {
        "numbers": bool(NUMBER_RE.search(low)),
        "mechanism": any(w in low for w in MECHANISM_WORDS),
        "clinical": any(w in low for w in CLINICAL_WORDS),
    }


def idf(n_docs: int, df: int) -> float:
    return math.log(1 + (n_docs - df + 0.5) / (df + 0.5))
