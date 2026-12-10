import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import DEMO, SCRIPTS


class EndToEndTests(unittest.TestCase):
    def test_demo_run_writes_page_and_report(self):
        out = Path(tempfile.mkdtemp())
        subprocess.run([sys.executable, str(DEMO / "make_demo.py")], check=True, capture_output=True)
        res = subprocess.run([sys.executable, str(SCRIPTS / "exam_map.py"), "run",
                              "--materials", str(DEMO / "slides"), "--objectives", str(DEMO / "objectives.md"),
                              "--synonyms", str(DEMO / "synonyms.txt"), "--exam", str(DEMO / "exam.json"),
                              "--signals", str(DEMO / "signals.json"), "--today", "2027-01-08",
                              "--images", str(out / "images"), "--out", str(out)],
                             check=True, capture_output=True, text=True)
        self.assertIn("Tier 1:", res.stdout)
        html = (out / "revision.html").read_text()
        data = json.loads(re.search(r'<script type="application/json" id="exam-data">(.*?)</script>', html, re.S)
                          .group(1).replace("<\\/", "</"))
        self.assertEqual(data["exam"]["name"], "Cardiovascular block exam")
        self.assertEqual([r["what"] for r in data["ruled_out"]], ["Lipids"])
        texts = {o["text"]: o for t in data["topics"] for o in t["objectives"]}
        self.assertEqual(texts["Describe the jugular venous pulse waveform"]["coverage"], "Missing")
        self.assertIn(texts["Describe the phases of the cardiac cycle"]["coverage"], ("Full", "Partial"))
        # the question loop: check the example's written questions and put the kept ones on the page
        script = str(SCRIPTS / "exam_map.py")
        res = subprocess.run([sys.executable, script, "questions-check", "--questions",
                              str(DEMO / "questions" / "written.json"), "--index", str(out / "index.json"),
                              "--plan", str(out / "plan.json"), "--images", str(out / "images"), "--require-review",
                              "-o", str(out / "checked.json")], check=True, capture_output=True, text=True)
        self.assertIn("Kept 8 of 10", res.stdout)
        subprocess.run([sys.executable, script, "page", "--plan", str(out / "plan.json"), "--questions",
                        str(out / "checked.json"), "-o", str(out / "q.html")], check=True, capture_output=True)
        qhtml = (out / "q.html").read_text()
        qdata = json.loads(re.search(r'<script type="application/json" id="exam-data">(.*?)</script>', qhtml, re.S)
                           .group(1).replace("<\\/", "</"))
        self.assertEqual(len(qdata["questions"]), 8)
        self.assertTrue(qdata["images"]["d1-s5-1.png"].startswith("data:image/png;base64,"))
        self.assertNotIn("support", qdata["questions"][0])  # the page gets what it shows, not the checker's working
        md = (out / "map.md").read_text()
        for heading in ("## Start here", "## Topics by tier", "## Gaps", "## Day by day", "## Ruled out and guesses"):
            self.assertIn(heading, md)
        self.assertNotIn("\u2014", md + html)  # no em dashes in anything the student reads


if __name__ == "__main__":
    unittest.main()
