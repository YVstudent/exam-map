import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from exammap import questions

INDEX = {"decks": [{"id": "d1", "name": "ECG basics", "file": "e.pdf", "kind": "pdf", "units": [
    {"n": 2, "title": "Waves and intervals", "text": "P wave: atrial depolarisation\nT wave: ventricular repolarisation\n"
     "PR interval 120 to 200 ms", "notes": "", "flags": []},
    {"n": 3, "title": "Strip", "text": "The QRS complex marks ventricular depolarisation", "notes": "", "flags": [],
     "image_files": ["d1-s3-1.png"]},
]}]}
PLAN = {"exam": {"name": "Demo"}, "topics": [{"id": "T1", "tier": 1}],
        "weighed": [{"id": "T1", "name": "ECG", "objectives": [
            {"id": "L1", "text": "Describe the ECG waves", "coverage": "Partial",
             "refs": [{"deck": "ECG basics", "n": 2, "score": 3.0}, {"deck": "ECG basics", "n": 3, "score": 1.0}]},
            {"id": "L2", "text": "Describe hyperkalaemia", "coverage": "Missing", "refs": []}]}]}


def sba(**kw):
    q = {"id": "a", "topic": "T1", "objective": "L1", "type": "sba",
         "stem": "Which wave represents ventricular repolarisation?",
         "options": ["P wave", "PR interval", "QRS complex", "T wave", "U wave"], "answer": 3,
         "explanation": "The T wave is ventricular repolarisation.",
         "cites": [{"deck": "ECG basics", "slide": 2}], "support": "T wave: ventricular repolarisation"}
    q.update(kw)
    return q


class CheckTests(unittest.TestCase):
    def run_check(self, qs, **kw):
        return questions.check(qs, INDEX, PLAN, **kw)

    def test_good_question_is_kept(self):
        self.assertEqual(self.run_check([sba()])["summary"]["kept"], 1)

    def test_quote_not_on_slide_is_rejected(self):
        r = self.run_check([sba(support="T wave is caused by potassium")])
        self.assertIn("the support quote is not on the cited slides", r["rejected"][0]["errors"])

    def test_answer_not_on_slide_is_rejected(self):
        r = self.run_check([sba(options=["P wave", "PR interval", "QRS complex", "Delta wave", "U wave"])])
        self.assertIn("the keyed answer is not on the cited slides", r["rejected"][0]["errors"])

    def test_missing_cited_slide_and_banned_options(self):
        r = self.run_check([sba(cites=[{"deck": "ECG basics", "slide": 9}],
                                options=["P wave", "PR interval", "QRS complex", "T wave", "All of the above"])])
        errs = " ".join(r["rejected"][0]["errors"])
        self.assertIn("cited slide not found", errs)
        self.assertIn("all/none of the above", errs)

    def test_vsa_rules(self):
        good = sba(type="vsa", stem="What is the upper limit of a normal PR interval in ms?", answers=["200", "200 ms"],
                   support="PR interval 120 to 200 ms")
        good.pop("options"); good.pop("answer")
        bad = dict(good, id="b", stem="Name the upper limit, in a sentence, please now", answers=["it is two hundred milliseconds long"])
        r = self.run_check([good, bad])
        self.assertEqual([q["id"] for q in r["kept"]], ["a"])

    def test_picture_hotspot_rules(self):
        q = sba(type="picture", stem="Tap the QRS complex on this strip.", image="d1-s3-1.png",
                hotspot={"x": 40, "y": 5, "w": 6, "h": 70}, cites=[{"deck": "ECG basics", "slide": 3}],
                support="The QRS complex marks ventricular depolarisation")
        q.pop("options"); q.pop("answer")
        self.assertEqual(self.run_check([q])["summary"]["kept"], 1)
        big = dict(q, id="b", stem="Tap the QRS complex on this strip again.", hotspot={"x": 0, "y": 0, "w": 80, "h": 80})
        self.assertIn("hotspot covers more than a quarter of the image", self.run_check([big])["rejected"][0]["errors"])

    def test_review_and_duplicates(self):
        r = self.run_check([sba(), sba(id="b")], require_review=True)
        self.assertEqual(r["summary"]["kept"], 0)
        r = self.run_check([sba(review={"ok": True}), sba(id="b", review={"ok": True})], require_review=True)
        self.assertEqual(r["summary"]["kept"], 1)
        self.assertIn("near duplicate of an earlier question", r["rejected"][0]["errors"])
        r = self.run_check([sba(review={"ok": False, "problems": ["two answers fit"]})])
        self.assertIn("two answers fit", " ".join(r["rejected"][0]["errors"]))

    def test_no_em_dashes(self):
        r = self.run_check([sba(explanation="The T wave — repolarisation.")])
        self.assertIn("contains an em dash", r["rejected"][0]["errors"])


class BriefTests(unittest.TestCase):
    def test_brief_targets_and_skips(self):
        b = questions.make_brief(PLAN, INDEX)
        self.assertEqual([t["objective"] for t in b["targets"]], ["L1"])
        self.assertEqual(b["targets"][0]["images"], ["d1-s3-1.png"])
        self.assertEqual([s["objective"] for s in b["skipped"]], ["L2"])
        md = questions.brief_markdown(b)
        self.assertIn("T wave: ventricular repolarisation", md)
        self.assertIn("The one rule", md)

    def test_progress_folds_into_signals(self):
        bank = [{"id": f"q{i}", "topic": "T1"} for i in range(4)]
        prog = {"practice": {"T1": [{"correct": 2, "total": 5, "date": "2027-01-09"}]},
                "answers": {f"q{i}": [{"correct": i % 2 == 0}] for i in range(4)}}
        sig = questions.progress_to_signals(prog, {"practice": []}, bank, "2027-01-10")
        self.assertEqual([(p["correct"], p["total"]) for p in sig["practice"]], [(2, 5), (2, 4)])
        self.assertTrue(all(p["topic_id"] == "T1" for p in sig["practice"]))


class _Stub(BaseHTTPRequestHandler):
    calls = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Stub.calls.append(body)
        if "You check one practice question" in body["messages"][0]["content"]:
            content = json.dumps({"ok": True, "problems": []})
        else:
            content = "```json\n" + json.dumps({"questions": [sba()], "skipped": []}) + "\n```"
        out = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


class LocalModeTests(unittest.TestCase):
    def test_writes_reviews_and_refuses_remote(self):
        srv = HTTPServer(("127.0.0.1", 0), _Stub)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            brief = questions.make_brief(PLAN, INDEX)
            res = questions.run_local(brief, f"http://127.0.0.1:{srv.server_port}/v1", "test-model", log=lambda *_: None)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(len(res["questions"]), 1)
        self.assertTrue(res["questions"][0]["review"]["ok"])
        self.assertEqual(_Stub.calls[0]["model"], "test-model")
        self.assertIn("T wave: ventricular repolarisation", _Stub.calls[0]["messages"][1]["content"])
        checked = questions.check(res["questions"], INDEX, PLAN, require_review=True)
        self.assertEqual(checked["summary"]["kept"], 1)
        with self.assertRaises(SystemExit):
            questions.run_local(brief, "https://api.example.com/v1", "m")


if __name__ == "__main__":
    unittest.main()
