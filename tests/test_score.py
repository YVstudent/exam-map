import unittest

from exammap import objectives, score
from exammap.textproc import SynonymIndex, load_synonyms


def index(decks):
    out = {"decks": []}
    for di, (name, kind, slides) in enumerate(decks, start=1):
        units = []
        for n, (title, text) in enumerate(slides, start=1):
            units.append({"n": n, "label": f"slide {n}", "title": title, "text": text, "notes": "", "images": 0,
                          "flags": [] if (title or text) else ["no_text"]})
        out["decks"].append({"id": f"d{di}", "name": name, "file": name + ".pptx", "kind": kind, "units": units})
    return out


IDX = index([
    ("Blood gases (3.4)", "pptx", [
        ("Normal values", "pH 7.35 to 7.45. pCO2 4.7 to 6 kPa. HCO3 22 to 26 mmol/L."),
        ("Respiratory acidosis", "Raised pCO2 lowers pH because CO2 forms carbonic acid. Causes: COPD, opioids."),
        ("Compensation", "The kidneys retain bicarbonate over days to bring the pH back towards normal."),
        ("", ""),
    ]),
    ("Haemophilia", "pptx", [
        ("Haemophilia A", "Factor VIII deficiency, X-linked recessive, bleeding into joints. Treat with recombinant factor VIII."),
        ("Haemophilia B", "Factor IX deficiency. Investigation: prolonged APTT, normal PT."),
    ]),
])


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.si = score.SlideIndex(IDX, SynonymIndex(load_synonyms(None)))

    def test_well_covered_objective(self):
        r = score.score_objective(self.si, "Explain respiratory acidosis and its compensation")
        self.assertIn(r["coverage"], ("Full", "Partial"))
        self.assertTrue(r["refs_text"].startswith("Blood gases (3.4) slides"))
        self.assertGreaterEqual(r["score"], 60)

    def test_absent_objective_is_missing_with_reason(self):
        r = score.score_objective(self.si, "Describe the cerebellar pontine angle tumours")
        self.assertEqual(r["coverage"], "Missing")
        self.assertIn("not in any of your files", r["caution"])

    def test_scattered_words_do_not_count(self):
        # every word exists somewhere, but never together
        r = score.score_objective(self.si, "Describe joints acidosis bicarbonate recessive")
        self.assertNotEqual(r["coverage"], "Full")

    def test_abbreviation_matches_expansion(self):
        r = score.score_objective(self.si, "Interpret an ABG showing raised pCO2")
        self.assertNotIn("ABG", r["missing"])

    def test_session_code_boost(self):
        r = score.score_objective(self.si, "Describe normal values", code="3.4")
        self.assertIn("Blood gases", r["refs_text"])

    def test_score_agrees_with_label(self):
        for q in ("Describe haemophilia A", "Describe the cerebellar pontine angle", "Explain compensation"):
            r = score.score_objective(self.si, q)
            lo, hi = score.BANDS[r["coverage"]]
            self.assertTrue(lo <= r["score"] <= hi, (q, r["coverage"], r["score"]))

    def test_objectives_parsing(self):
        topics = objectives.parse_text("# Blood\n- 3.2: Describe haemophilia A and B\n- LSRC 3.3) Classify anaemia\n"
                                       "1. Describe platelets and their lifespan\n")
        self.assertEqual(topics[0]["name"], "Blood")
        self.assertEqual([o["code"] for o in topics[0]["objectives"]], ["3.2", "LSRC 3.3", ""])

    def test_derived_objectives_when_none_given(self):
        topics, derived = objectives.load(None, IDX)
        self.assertTrue(derived)
        self.assertIn("Respiratory acidosis", [o["text"] for o in topics[0]["objectives"]])

    def test_score_all_topic_labels(self):
        topics, _ = objectives.load(None, IDX)
        cov = score.score_all(IDX, topics, SynonymIndex(load_synonyms(None)))
        self.assertEqual(sum(cov["summary"].values()), sum(len(t["objectives"]) for t in topics))
        for t in cov["topics"]:
            self.assertIn(t["coverage"], score.BANDS)


if __name__ == "__main__":
    unittest.main()
