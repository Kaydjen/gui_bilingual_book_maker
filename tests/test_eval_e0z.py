"""EvalHub E0z: download of one test (ratings and comments only / everything). Hosts are fakes; no network."""

import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from evaluation.core.server.app import App
from evaluation.core.store import records, test_export
from evaluation.core.store.export import _sentences
from evaluation.core.store.paths import Paths
from tests.test_eval_server import Base, SOURCE, REFERENCE, wait_for

COMMENT_1 = "owner words one: the verb is wrong here"
COMMENT_2 = "owner words two: much better than the other"
NOTE_GOAL = "does a short prompt keep the names"
NOTE_PROMPT = "prompt note: too terse"
MARK_COMMENT = "old mark comment about tone"


class ExportBase(Base):
    """A test with two replies of a cut model, rerun once (so two replaced ones), graded, compared, marked."""

    def setUp(self):
        super().setUp()
        svc = self.service()
        self.ids = ids = self.seed(svc, model="cut", repeats=2, settings={"max_tokens": 100})
        self.test = ids["test"]
        self.run_test(svc, self.test)
        self.post(svc, "/api/test/rerun_cut", {"uid": self.test})
        self.post(svc, "/api/queue/continue")
        self.assertTrue(wait_for(lambda: self.find_test(svc, self.test)["state"] == "done"
                                 and svc.runner.running is None))
        self.paths = Paths(self.home)
        reqs = records.requests_state(self.paths, self.test)
        self.old = [u for u, r in reqs.items() if not r.get("replaces")]
        self.new = [u for u, r in reqs.items() if r.get("replaces")]
        a, b = self.new
        self.post(svc, "/api/grade", {"test": self.test, "request": a, "unit": "s", "anchor": "p1.s1",
                                      "rank": "best", "comment": COMMENT_1})
        self.post(svc, "/api/grade", {"test": self.test, "request": b, "unit": "p", "anchor": "p2",
                                      "grade": -1, "comment": COMMENT_2})
        self.post(svc, "/api/pair", {"test": self.test, "a": a, "b": "reference", "unit": "s", "anchor": "p1.s2",
                                     "score": 2})
        self.post(svc, "/api/mark", {"test": self.test, "request": b, "unit": "s", "anchor": "p1.s1",
                                     "value": "worse", "comment": MARK_COMMENT})
        self.post(svc, "/api/test/note", {"uid": self.test, "field": "goal", "text": NOTE_GOAL})
        self.post(svc, "/api/test/note", {"uid": self.test, "field": "prompt", "text": NOTE_PROMPT})
        self.group = records.add_alignment(self.paths, ids["text"], 1, 1, [1, 2], [1, 2])
        svc.finalize()
        self.text = ids["text"]

    def forbidden(self):
        """Sentences of the source, the reference and every reply (25 characters or more)."""
        out = _sentences(SOURCE) | _sentences(REFERENCE)
        for st in records.requests_state(self.paths, self.test).values():
            out |= _sentences(st.get("reply") or "")
        self.assertGreater(len(out), 4)
        return out


class DataExportTests(ExportBase):
    def test_data_has_every_comment_grade_and_no_text(self):
        raw = test_export.export_data(self.paths, self.test)
        text = raw.decode("utf-8")
        doc = json.loads(text)
        self.assertEqual(doc["export"]["kind"], "data")
        self.assertEqual(doc["export"]["format"], 1)
        self.assertEqual(doc["export"]["test"], self.test)
        for want in (COMMENT_1, COMMENT_2, MARK_COMMENT, NOTE_GOAL, NOTE_PROMPT):
            self.assertIn(want, text)
        grades = {(g["request"], g["unit"], g["anchor"]): g for g in doc["grades"]}
        a, b = self.new
        self.assertEqual((grades[(a, "s", "p1.s1")]["grade"], grades[(a, "s", "p1.s1")]["rank"]), (1, "best"))
        self.assertEqual(grades[(a, "s", "p1.s1")]["comment"], COMMENT_1)
        self.assertEqual(grades[(b, "p", "p2")]["grade"], -1)
        self.assertEqual(grades[(b, "p", "p2")]["comment"], COMMENT_2)
        self.assertEqual([(p["a"], p["b"], p["score"]) for p in doc["pairs"]], [(a, "reference", 2)])
        self.assertEqual([(m["value"], m["comment"]) for m in doc["marks"]], [("worse", MARK_COMMENT)])
        self.assertEqual([g["uid"] for m in doc["hand_matches"] for g in m["groups"]], [self.group])
        # what the owner wrote stays the only prose; no sentence of any text, no body of a request
        for sentence in self.forbidden():
            self.assertNotIn(sentence, text)
        for st in records.requests_state(self.paths, self.test).values():
            self.assertNotIn(json.dumps(st["response_raw"], ensure_ascii=False), text)
        for key in ("reply", "reply_split", "response_raw", "source", "reference", "split"):
            self.assertNotIn('"%s":' % key, text)

    def test_data_test_prompt_passages_and_requests(self):
        doc = json.loads(test_export.export_data(self.paths, self.test))
        self.assertEqual(doc["test"]["prompt"]["text"], "Translate to Russian.")
        self.assertEqual(doc["test"]["prompt"]["name"], "P1")
        for sentence in self.forbidden():
            self.assertNotIn(sentence, doc["test"]["prompt"]["text"])
        (p,) = doc["passages"]
        self.assertEqual((p["title"], p["sentence_ids"], p["sentence_count"]), ("all", ["p1.s1", "p1.s2", "p2.s1"], 3))
        self.assertEqual(doc["test"]["arms"][0]["model"]["model"], "cut")
        self.assertEqual(doc["test"]["arms"][0]["settings"], {"temperature": 0.7, "max_tokens": 100})
        self.assertEqual(doc["test"]["repeats"], 2)
        reqs = {r["uid"]: r for r in doc["requests"]}
        self.assertEqual(set(reqs), set(self.old) | set(self.new))
        self.assertTrue(all(reqs[u]["replaced"] for u in self.old))
        self.assertFalse(any(reqs[u]["replaced"] for u in self.new))
        for u in self.new:
            r = reqs[u]
            self.assertEqual((r["status"], r["finish"], r["tokens_in"], r["tokens_out"]), ("ok", "stop", 10, 5))
            self.assertEqual(r["replaces"] in self.old, True)
            self.assertEqual(r["settings_sent"]["max_tokens"], 200)
            self.assertNotIn("request", r)

    def test_deleted_test_is_still_exportable(self):
        svc = self.service()
        self.post(svc, "/api/test/delete", {"uid": self.test, "reason": "wrong prompt"})
        self.assertNotIn(self.test, [t["uid"] for t in svc.bundle()["tests"]])
        doc = json.loads(test_export.export_data(self.paths, self.test))
        self.assertTrue(doc["test"]["deleted"])
        self.assertEqual(doc["test"]["deleted_reason"], "wrong prompt")
        self.assertIn(COMMENT_1, json.dumps(doc, ensure_ascii=False))
        self.assertTrue(zipfile.ZipFile(io.BytesIO(test_export.export_all(self.paths, self.test))).namelist())

    def test_unknown_test(self):
        with self.assertRaises(test_export.UnknownTest):
            test_export.export_data(self.paths, "nope")
        with self.assertRaises(test_export.UnknownTest):
            test_export.export_all(self.paths, "")

    def test_file_names_are_ascii_safe(self):
        self.assertEqual(test_export.file_name("12", "U", "-ratings.json")[0], "12-ratings.json")
        plain, utf = test_export.file_name('Тест "а/b" 3', "UID1", "-everything.zip")
        self.assertTrue(re.fullmatch(r"[A-Za-z0-9._-]+", plain), plain)
        self.assertEqual(test_export.file_name("Тест", "UID1", "-ratings.json")[0], "UID1-ratings.json")
        self.assertEqual(test_export.file_name("", "UID1", ".x")[1], "UID1.x")
        with self.assertRaises(ValueError):
            test_export.build(self.paths, self.test, "other")


class AllExportTests(ExportBase):
    def setUp(self):
        super().setUp()
        self.zf = zipfile.ZipFile(io.BytesIO(test_export.export_all(self.paths, self.test)))
        self.doc = json.loads(self.zf.read("test.json").decode("utf-8"))

    def test_zip_test_json_has_every_reply_and_the_texts(self):
        self.assertEqual(self.doc["export"]["kind"], "all")
        reqs = {r["uid"]: r for r in self.doc["requests"]}
        states = records.requests_state(self.paths, self.test)
        self.assertEqual(set(reqs), set(states))
        self.assertEqual(len(reqs), 4)
        for uid, st in states.items():
            self.assertEqual(reqs[uid]["reply"], st["reply"])
            self.assertEqual(reqs[uid]["request"], st["request"])
            self.assertEqual(reqs[uid]["response_raw"], st["response_raw"])
            self.assertEqual(reqs[uid]["reply_split"], st["reply_split"])
        self.assertEqual([u for u, r in reqs.items() if r["replaced"] is True], self.old)
        (text,) = self.doc["texts"]
        self.assertEqual(text["uid"], self.text)
        self.assertEqual([s["id"] for s in text["source"]], ["p1.s1", "p1.s2", "p2.s1"])
        self.assertTrue(text["source"][0]["text"].startswith("The first paragraph"))
        self.assertEqual([s["id"] for s in text["reference"]], ["p1.s1", "p1.s2", "p2.s1"])
        self.assertTrue(text["split"]["source"])
        (p,) = self.doc["passages"]
        self.assertEqual([s["id"] for s in p["source"]], ["p1.s1", "p1.s2", "p2.s1"])
        self.assertEqual(len(p["reference"]), 3)
        text_all = self.zf.read("test.json").decode("utf-8")
        for sentence in self.forbidden():
            self.assertIn(sentence, text_all)
        for want in (COMMENT_1, COMMENT_2, NOTE_GOAL):
            self.assertIn(want, text_all)
        # the data content is inside the all one
        data = json.loads(test_export.export_data(self.paths, self.test))
        for key in ("test", "grades", "pairs", "marks", "hand_matches"):
            self.assertEqual(self.doc[key], data[key], key)

    def test_raw_files_are_byte_copies_laid_out_like_private(self):
        priv = self.paths.private
        names = self.zf.namelist()
        self.assertEqual(names[0], "test.json")
        self.assertEqual(names[1:], sorted(names[1:]))
        raw = {n[len("raw/"):]: self.zf.read(n) for n in names if n.startswith("raw/")}
        tdir = "experiments/e0/tests/%s/" % self.test
        for kind in ("requests", "grades", "pairs", "marks"):
            self.assertEqual(raw[tdir + kind + ".jsonl"], (priv / (tdir + kind + ".jsonl")).read_bytes(), kind)
        for rel in ("texts/%s/text.jsonl" % self.text, "texts/%s/alignments.jsonl" % self.text,
                    "texts/%s/v1/source.txt" % self.text, "texts/%s/v1/reference.txt" % self.text,
                    "texts/%s/v1/split.json" % self.text):
            self.assertEqual(raw[rel], (priv / rel).read_bytes(), rel)
        # history files hold only the lines of this test / its records, byte-equal to the stored lines
        for rel, key, uid in (("experiments/e0/tests.jsonl", "uid", self.test),
                              ("passages.jsonl", "uid", self.ids["passage"]),
                              ("prompts.jsonl", "uid", self.ids["prompt"]),
                              ("models.jsonl", "uid", self.ids["model"])):
            want = b"".join(l for l in (priv / rel).read_bytes().splitlines(keepends=True)
                            if json.loads(l)[key] == uid)
            self.assertTrue(want, rel)
            self.assertEqual(raw[rel], want, rel)
        journal = raw.get("experiments/e0/journal.jsonl", b"")
        self.assertTrue(all(json.loads(l)["test"] == self.test for l in journal.splitlines()))
        self.assertFalse([n for n in raw if n.startswith("state/") or n == "config.json"])

    def test_only_this_tests_lines_are_in_history_files(self):
        svc = self.service()
        other = self.seed(svc)["test"]
        zf = zipfile.ZipFile(io.BytesIO(test_export.export_all(self.paths, self.test)))
        tests = zf.read("raw/experiments/e0/tests.jsonl").decode("utf-8")
        self.assertIn(self.test, tests)
        self.assertNotIn(other, tests)
        self.assertFalse([n for n in zf.namelist() if other in n])

    def test_zip_is_deterministic_for_one_moment(self):
        a = test_export.export_all(self.paths, self.test, now="2026-12-14T10:00:00.000Z")
        b = test_export.export_all(self.paths, self.test, now="2026-12-14T10:00:00.000Z")
        self.assertEqual(a, b)


class RouteTests(ExportBase):
    def get(self, app, query):
        return urllib.request.urlopen(app.url + "api/export?" + urllib.parse.urlencode(query), timeout=10)

    def test_download_headers_and_unknown_test(self):
        app = App(home=self.home, open_browser=False, tick_s=0.2)
        self.addCleanup(app.stop)
        app.start()
        with self.get(app, {"test": self.test, "kind": "data"}) as r:
            self.assertEqual(r.status, 200)
            self.assertTrue(r.headers["Content-Type"].startswith("application/json"))
            disp = r.headers["Content-Disposition"]
            self.assertIn("attachment", disp)
            self.assertIn('filename="test-1-ratings.json"', disp)
            self.assertIn("filename*=UTF-8''test%201-ratings.json", disp)
            self.assertEqual(json.loads(r.read().decode("utf-8"))["export"]["kind"], "data")
        with self.get(app, {"test": self.test, "kind": "all"}) as r:
            self.assertEqual(r.headers["Content-Type"], "application/zip")
            self.assertIn('filename="test-1-everything.zip"', r.headers["Content-Disposition"])
            self.assertIn("test.json", zipfile.ZipFile(io.BytesIO(r.read())).namelist())
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.get(app, {"test": "nope", "kind": "data"})
        self.assertEqual(cm.exception.code, 404)
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.get(app, {"test": self.test, "kind": "x"})
        self.assertEqual(cm.exception.code, 400)
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.get(app, {"kind": "all"})
        self.assertEqual(cm.exception.code, 404)
        # the JSON routes are as before
        with urllib.request.urlopen(app.url + "api/bundle", timeout=10) as r:
            self.assertTrue(r.headers["Content-Type"].startswith("application/json"))
            self.assertIn("tests", json.loads(r.read()))
