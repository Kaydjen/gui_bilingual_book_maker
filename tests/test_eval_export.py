import json
import shutil
import tempfile
import unittest
from pathlib import Path

from evaluation.core.store import records as R
from evaluation.core.store.export import export, LeakError, build_outputs, find_leaks
from evaluation.core.store.paths import Paths

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "evaluation_fixtures" / "v1"

PRIVATE_SOURCE = "Tamsin counted the camels twice and still came up one short."
PRIVATE_REFERENCE = "Тамсин дважды пересчитала верблюдов и всё равно не досчиталась одного."
PRIVATE_REPLY = "Караван подошёл к соляным пустошам, пока жара не спала."
PUBLIC_SOURCE = "Old Marrow climbed the ladder with his oil can and his bad knee."
PUBLIC_REFERENCE = "Старый Марроу полез по лестнице с маслёнкой и больным коленом."


def snapshot(root):
    root = Path(root)
    if not root.exists():
        return None
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def all_bytes(snap):
    return b"\n".join(snap.values()).decode("utf-8", errors="replace")


class ExportBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        shutil.copytree(FIXTURE, self.home)
        self.paths = Paths(self.home)
        texts = R.texts_state(self.paths)
        self.public_uid = next(u for u, t in texts.items() if t["name"] == "The Lantern Keeper")
        self.private_uid = next(u for u, t in texts.items() if t["name"] == "The Salt Road")
        (self.test_uid,) = R.read_state(self.paths.tests_file)[0]

    def data(self):
        return snapshot(self.paths.data)


class ExportRulesTest(ExportBase):
    def test_public_text_exported_private_text_not(self):
        report = export(self.paths)
        self.assertTrue(report["changed"])
        snap = self.data()
        pub = "texts/%s/" % self.public_uid
        self.assertIn(pub + "v1/source.txt", snap)
        self.assertIn(pub + "v1/reference.txt", snap)
        self.assertIn(pub + "v1/split.json", snap)
        self.assertIn(pub + "text.jsonl", snap)
        priv = [k for k in snap if k.startswith("texts/%s/" % self.private_uid)]
        self.assertEqual(priv, ["texts/%s/text.jsonl" % self.private_uid])
        text_line = snap[priv[0]].decode("utf-8")
        self.assertIn('"name":"private text"', text_line)
        self.assertNotIn("Salt Road", all_bytes(snap))
        self.assertNotIn("invented", text_line)
        self.assertNotIn("sha_source", text_line)
        for sentence in (PRIVATE_SOURCE, PRIVATE_REFERENCE, PRIVATE_REPLY):
            self.assertNotIn(sentence, all_bytes(snap))
        self.assertIn(PUBLIC_SOURCE, all_bytes(snap))

    def test_not_exported_files(self):
        export(self.paths)
        names = list(self.data())
        self.assertFalse([n for n in names if "state" in n or "config" in n or "queue" in n or "lock" in n])
        self.assertIn("README.md", names)

    def test_request_lines_of_private_source_keep_numbers_only(self):
        export(self.paths)
        lines = R.load_lines(self.paths.data / ("experiments/e0/tests/%s/requests.jsonl" % self.test_uid)).records
        private = [l for l in lines if l.get("private")]
        public = [l for l in lines if not l.get("private")]
        self.assertEqual(len(private), 2)  # sent + result of 1.B.1
        self.assertEqual(len(public), 2)
        for line in private:
            for key in ("request", "reply", "reply_split", "response_raw", "sha_passage", "error"):
                self.assertNotIn(key, line)
        result = [l for l in private if l["op"] == "set"][0]
        self.assertEqual((result["status"], result["finish"], result["tokens_out"], result["neurons"]),
                         ("cut", "length", 32, 3.1))
        self.assertEqual(result["model_version"], "fixture-model-1.0")
        sent = [l for l in private if l["op"] == "add"][0]
        self.assertEqual((sent["settings_sent"]["max_tokens"], sent["builder"]), (32, "e0-builder@1"))
        pub_result = [l for l in public if l["op"] == "set"][0]
        self.assertIn("reply", pub_result)
        self.assertIn("response_raw", pub_result)

    def test_marks_comments_and_notes_dropped_for_a_private_text_test(self):
        export(self.paths)
        base = self.paths.data / "experiments/e0"
        marks = R.load_lines(base / "tests" / self.test_uid / "marks.jsonl").records
        self.assertEqual(len(marks), 3)
        self.assertTrue(all("comment" not in m and m["value"] for m in marks))
        self.assertEqual(sorted(m["value"] for m in marks), ["better", "none", "worse"])
        tests = (base / "tests.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("notes", tests)
        self.assertNotIn("private-ish", tests)

    def test_comments_kept_when_the_test_touches_public_texts_only(self):
        passages = R.read_state(self.paths.passages)[0]
        pa = next(u for u, p in passages.items() if p["name"] == "A")
        mid = next(iter(R.read_state(self.paths.models)[0]))
        pid = next(iter(R.read_state(self.paths.prompts)[0]))
        t2 = R.add_test(self.paths, "2", mid, {}, pid, [pa], 1)
        R.set_test_note(self.paths, t2, "overall", "public note")
        R.add_mark(self.paths, t2, "r", "s", "p1.s1", "better", "reference", "public comment")
        export(self.paths)
        base = self.paths.data / "experiments/e0"
        self.assertIn("public note", (base / "tests.jsonl").read_text(encoding="utf-8"))
        marks = R.load_lines(base / "tests" / t2 / "marks.jsonl").records
        self.assertEqual(marks[0]["comment"], "public comment")

    def test_passage_title_of_private_source_hidden(self):
        export(self.paths)
        text = (self.paths.data / "passages.jsonl").read_text(encoding="utf-8")
        self.assertIn("Lamp and ladder", text)
        self.assertNotIn("Missing camel", text)
        self.assertIn("private passage", text)

    def test_reference_private_source_public_exports_source_only(self):
        R.set_text_label(self.paths, self.public_uid, "reference", "private")
        export(self.paths)
        snap = self.data()
        base = "texts/%s/v1/" % self.public_uid
        self.assertIn(base + "source.txt", snap)
        self.assertNotIn(base + "reference.txt", snap)
        split = json.loads(snap[base + "split.json"])
        self.assertIn("source", split)
        self.assertNotIn("reference", split)
        self.assertNotIn(PUBLIC_REFERENCE, all_bytes(snap))
        self.assertIn(PUBLIC_SOURCE, all_bytes(snap))
        line = snap["texts/%s/text.jsonl" % self.public_uid].decode("utf-8")
        self.assertIn('"name":"private text"', line)
        self.assertIn("sha_source", line)
        self.assertNotIn("sha_reference", line)
        # the requests on its passage are public: the source is
        reqs = snap["experiments/e0/tests/%s/requests.jsonl" % self.test_uid].decode("utf-8")
        self.assertIn(PUBLIC_SOURCE[:20], reqs)

    def test_source_private_reference_public_exports_reference_only(self):
        R.set_text_label(self.paths, self.public_uid, "source", "private")
        export(self.paths)
        snap = self.data()
        base = "texts/%s/v1/" % self.public_uid
        self.assertNotIn(base + "source.txt", snap)
        self.assertIn(base + "reference.txt", snap)
        self.assertNotIn(PUBLIC_SOURCE, all_bytes(snap))
        # replies to the now private-source passage are numbers only
        lines = R.load_lines(self.paths.data / ("experiments/e0/tests/%s/requests.jsonl" % self.test_uid)).records
        self.assertTrue(all(l.get("private") for l in lines))
        self.assertNotIn("Фонарь на Квилл-стрит", all_bytes(snap))


class ExportFlipTest(ExportBase):
    def test_public_to_private_removes_the_text_from_data(self):
        export(self.paths)
        before = self.data()
        self.assertIn(PUBLIC_SOURCE, all_bytes(before))
        self.assertIn(PUBLIC_REFERENCE, all_bytes(before))
        R.set_text_label(self.paths, self.public_uid, "source", "private")
        R.set_text_label(self.paths, self.public_uid, "reference", "private")
        report = export(self.paths)
        self.assertTrue(report["changed"])
        snap = self.data()
        self.assertEqual([k for k in snap if k.startswith("texts/%s/" % self.public_uid)],
                         ["texts/%s/text.jsonl" % self.public_uid])
        text = all_bytes(snap)
        for sentence in (PUBLIC_SOURCE, PUBLIC_REFERENCE, "Quill Street", "Lantern Keeper"):
            self.assertNotIn(sentence, text)
        self.assertNotIn("Фонарь на Квилл-стрит", text)  # replies of the passage too

    def test_private_to_public_adds_it(self):
        R.set_text_label(self.paths, self.private_uid, "source", "public")
        R.set_text_label(self.paths, self.private_uid, "reference", "public")
        export(self.paths)
        snap = self.data()
        self.assertIn(PRIVATE_SOURCE, all_bytes(snap))
        self.assertIn(PRIVATE_REFERENCE, all_bytes(snap))
        self.assertIn(PRIVATE_REPLY[:30], all_bytes(snap))

    def test_label_missing_means_private(self):
        text_file = self.paths.text_file(self.public_uid)
        R.set_line(text_file, self.public_uid, {"label_source": "maybe"})
        export(self.paths)
        self.assertNotIn(PUBLIC_SOURCE, all_bytes(self.data()))


class ExportLeakTest(ExportBase):
    def setUp(self):
        super().setUp()
        export(self.paths)
        self.before = self.data()

    def assertRefused(self):
        with self.assertRaises(LeakError) as cm:
            export(self.paths)
        self.assertEqual(self.data(), self.before)
        self.assertEqual([p.name for p in self.home.iterdir() if p.name.startswith("data.")], [])
        return cm.exception

    def test_private_sentence_in_a_prompt_fails_and_data_stays(self):
        R.add_prompt(self.paths, "P2", "Translate like this: %s Then continue." % PRIVATE_SOURCE)
        err = self.assertRefused()
        self.assertEqual(err.leaks[0][0], "prompts.jsonl")
        self.assertNotIn(PRIVATE_SOURCE, str(err))

    def test_private_reference_sentence_in_a_prompt_fails(self):
        R.add_prompt(self.paths, "P2", 'He said "%s" loudly.' % PRIVATE_REFERENCE)
        self.assertRefused()

    def test_reply_of_a_private_passage_in_a_prompt_fails(self):
        R.add_prompt(self.paths, "P2", PRIVATE_REPLY)
        self.assertRefused()

    def test_private_sentence_in_a_test_note_of_a_public_test_fails(self):
        passages = R.read_state(self.paths.passages)[0]
        pa = next(u for u, p in passages.items() if p["name"] == "A")
        mid = next(iter(R.read_state(self.paths.models)[0]))
        t2 = R.add_test(self.paths, "2", mid, {}, "p", [pa], 1)
        R.set_test_note(self.paths, t2, "x", PRIVATE_SOURCE)
        self.assertRefused()

    def test_whitespace_changes_do_not_hide_a_leak(self):
        R.add_prompt(self.paths, "P2", PRIVATE_SOURCE.replace(" ", "\n  "))
        self.assertRefused()

    def test_short_sentences_are_not_checked(self):
        R.add_prompt(self.paths, "P2", "Nobody spoke.")
        export(self.paths)

    def test_find_leaks_api(self):
        outputs = {"a.jsonl": ('{"t":"say \\"%s\\" now"}\n' % PRIVATE_SOURCE.replace(".", "")).encode()}
        self.assertEqual(find_leaks(outputs, [(PRIVATE_SOURCE.replace(".", ""), "x")]), [("a.jsonl", "x")])


class ExportDeterminismTest(ExportBase):
    def test_rerun_is_byte_identical_and_unchanged(self):
        export(self.paths)
        first = self.data()
        mtimes = {p: (self.paths.data / p).stat().st_mtime_ns for p in first}
        report = export(self.paths)
        self.assertFalse(report["changed"])
        self.assertEqual(self.data(), first)
        self.assertEqual({p: (self.paths.data / p).stat().st_mtime_ns for p in first}, mtimes)

    def test_same_private_gives_same_bytes_in_another_home(self):
        export(self.paths)
        other = Path(self.tmp.name) / "other"
        shutil.copytree(FIXTURE, other)
        export(Paths(other))
        self.assertEqual(snapshot(other / "data"), self.data())

    def test_rebuild_after_data_was_damaged_restores_it(self):
        export(self.paths)
        first = self.data()
        victim = self.paths.data / "README.md"
        victim.write_text("tampered")
        report = export(self.paths)
        self.assertTrue(report["changed"])
        self.assertEqual(self.data(), first)

    def test_build_outputs_writes_nothing(self):
        outputs, secrets = build_outputs(self.paths)
        self.assertFalse(self.paths.data.exists())
        self.assertIn("models.jsonl", outputs)
        self.assertTrue(secrets)

    def test_no_temporary_folders_left(self):
        export(self.paths)
        self.assertEqual(sorted(p.name for p in self.home.iterdir()), ["data", "private"])

    def test_empty_private_exports_only_the_readme(self):
        empty = Path(self.tmp.name) / "empty"
        (empty / "private").mkdir(parents=True)
        export(Paths(empty))
        self.assertEqual(list(snapshot(empty / "data")), ["README.md"])


if __name__ == "__main__":
    unittest.main()
