import unittest

from exammap import plan


def topic(i, name, coverage="Partial", score=70, n_lo=2, slides=4):
    return {"id": f"T{i}", "name": name, "coverage": coverage, "score": score, "slides": slides,
            "objectives": [{"id": f"L{i}{k}", "text": f"{name} objective {k}", "code": "", "score": score,
                            "coverage": coverage} for k in range(n_lo)], "refs_text": ""}


TOPICS = [topic(1, "Infection", "Thin", 50, 4, 10), topic(2, "Ear", "Full", 90, 3, 8), topic(3, "Blood", "Partial", 75, 3, 9),
          topic(4, "Genetics", "Partial", 70, 2, 5), topic(5, "Blood gases", "Full", 88, 2, 4),
          topic(6, "Diabetes", "Partial", 70, 2, 3)]
SIGNALS = {"out": [{"match": "diabetes", "source": "staff forum"}],
           "emphasis": [{"match": "ear", "level": "high", "source": "revision session"}],
           "past_papers": [{"match": "infection", "count": 5, "source": "2025 paper"}]}
EXAM = {"name": "Test", "date": "2026-12-11", "start": "2026-12-06", "default_day": {"start": "19:00", "hours": 2}}


class PlanTests(unittest.TestCase):
    def build(self, signals=SIGNALS, exam=EXAM, today="2026-12-06"):
        return plan.build({"topics": TOPICS}, exam, signals, today)

    def test_ruled_out_and_guesses(self):
        p = self.build()
        self.assertEqual([r["what"] for r in p["ruled_out"]], ["Diabetes"])
        by = {t["name"]: t for t in p["topics"]}
        self.assertFalse(by["Ear"]["guess"])
        self.assertTrue(by["Genetics"]["guess"])

    def test_tiers_follow_evidence(self):
        by = {t["name"]: t for t in self.build()["topics"]}
        self.assertEqual(by["Infection"]["tier"], 1)
        self.assertEqual(by["Ear"]["tier"], 1)

    def test_thin_first_inside_a_tier(self):
        t1 = [t["name"] for t in self.build()["topics"] if t["tier"] == 1]
        self.assertEqual(t1[0], "Infection")

    def test_last_day_is_mixed_practice(self):
        p = self.build()
        last = p["days"][-1]
        self.assertEqual(last["date"], "2026-12-10")
        self.assertEqual(last["blocks"][0]["kind"], "practice")

    def test_schedule_fits_each_day(self):
        for d in self.build()["days"]:
            self.assertLessEqual(sum(b["minutes"] for b in d["blocks"]), d["minutes"])

    def test_cuts_when_short_of_time(self):
        exam = dict(EXAM, default_day={"start": "19:00", "hours": 0.5})
        p = self.build(exam=exam)
        self.assertTrue(p["cuts"])
        self.assertEqual(p["cuts"][0]["tier"], 3)

    def test_low_practice_score_moves_topic_up(self):
        sig = dict(SIGNALS, practice=[{"topic": "Blood gases", "correct": 2, "total": 10}])
        before = {t["name"]: t["tier"] for t in self.build()["topics"]}
        after = {t["name"]: t["tier"] for t in self.build(signals=sig)["topics"]}
        self.assertLess(after["Blood gases"], before["Blood gases"])

    def test_strong_practice_demotes_from_tier_1(self):
        sig = dict(SIGNALS, practice=[{"topic": "Infection", "correct": 19, "total": 20}])
        by = {t["name"]: t for t in self.build(signals=sig)["topics"]}
        self.assertEqual(by["Infection"]["tier"], 2)

    def test_twelve_hour_times(self):
        self.assertEqual(plan.to_12h("19:30"), "7:30 PM")
        self.assertEqual(plan.to_12h("00:05"), "12:05 AM")
        self.assertEqual(plan.to_12h("12:00"), "12:00 PM")


if __name__ == "__main__":
    unittest.main()
