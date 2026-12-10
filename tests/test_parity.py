"""The revision page re-plans in JavaScript. Check it agrees with the Python planner."""
import json
import re
import shutil
import subprocess
import unittest

from helpers import SCRIPTS
from exammap import plan
from test_plan import EXAM, SIGNALS, TOPICS

NODE = shutil.which("node")
CORE = re.search(r'<script id="exam-map-core">(.*?)</script>',
                 (SCRIPTS / "exammap" / "page_template.html").read_text(), re.S).group(1)

CASES = [
    ("baseline", EXAM, SIGNALS, "2026-12-06", {}),
    ("low score", EXAM, dict(SIGNALS, practice=[{"topic": "Genetics", "correct": 1, "total": 8}]), "2026-12-06", {}),
    ("strong score", EXAM, dict(SIGNALS, practice=[{"topic": "Infection", "correct": 9, "total": 10}]), "2026-12-07", {}),
    ("short of time", dict(EXAM, default_day={"start": "19:00", "hours": 0.5}), SIGNALS, "2026-12-06", {}),
    ("very short", dict(EXAM, default_day={"start": "19:00", "hours": 0.25}), SIGNALS, "2026-12-09", {}),
    ("done minutes", dict(EXAM, exam_day_minutes=20, days={"Wed": {"off": True}}), SIGNALS, "2026-12-07", {"T1": 60}),
]


@unittest.skipUnless(NODE, "node is not installed")
class ParityTests(unittest.TestCase):
    def test_python_and_page_agree(self):
        for name, exam, signals, today, done in CASES:
            kept, _ = plan.apply_out(TOPICS, signals)
            weighed = plan.weigh(kept, signals)
            py = plan.schedule(weighed, exam, today, done)
            js_src = CORE + "\nconsole.log(JSON.stringify(ExamMap.schedule(%s,%s,%s,%s,0)));" % (
                json.dumps(weighed), json.dumps(exam), json.dumps(today), json.dumps(done))
            out = subprocess.run([NODE, "-e", js_src], capture_output=True, text=True, check=True).stdout
            js = json.loads(out)
            with self.subTest(case=name):
                self.assertEqual([(t["id"], t["tier"]) for t in py["topics"]], [(t["id"], t["tier"]) for t in js["topics"]])
                strip = lambda days: [(d["date"], [(b["kind"], b["topic"], b["minutes"], b["time"]) for b in d["blocks"]]) for d in days]
                self.assertEqual(strip(py["days"]), strip(js["days"]))
                self.assertEqual(py["cuts"], js["cuts"])
                self.assertEqual(py["capacity"], js["capacity"])


if __name__ == "__main__":
    unittest.main()
