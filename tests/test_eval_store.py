import ast
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from evaluation.core.store import ids, jsonl, records as R, schema
from evaluation.core.store.hashing import sha256_text, sha256_file
from evaluation.core.store.paths import Paths, ENV_HOME, default_home
from evaluation.core.text.pair import pair_text, WHOLE

REPO = Path(__file__).resolve().parents[1]
STORE_DIR = REPO / "evaluation" / "core" / "store"
FIXTURE = REPO / "tests" / "evaluation_fixtures" / "v1"


class IdsTest(unittest.TestCase):
    def test_ulid_shape_unique_and_monotonic(self):
        made = [ids.new_ulid() for _ in range(5000)]
        self.assertEqual(len(set(made)), 5000)
        self.assertEqual(made, sorted(made))
        self.assertTrue(all(len(u) == 26 and ids.is_ulid(u) for u in made))
        self.assertLess(abs(ids.ulid_ms(made[-1]) - time.time() * 1000), 5000)

    def test_is_ulid_rejects_garbage(self):
        for bad in ("", "abc", None, "U" * 26, "8" + "0" * 25, 12):
            self.assertFalse(ids.is_ulid(bad), bad)


class JsonlTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_round_trip_keeps_unicode_and_newlines(self):
        path = self.dir / "sub" / "a.jsonl"
        recs = [{"v": 1, "t": "Привет, «мир»\nвторая строка", "n": i} for i in range(3)]
        for r in recs:
            jsonl.append_line(path, r)
        res = jsonl.read_lines(path)
        self.assertEqual(res.records, recs)
        self.assertEqual(res.problems, [])
        self.assertEqual(len(path.read_bytes().split(b"\n")), 4)  # 3 lines + empty tail
        self.assertNotIn(b"\r", path.read_bytes())

    def test_missing_file_reads_empty(self):
        res = jsonl.read_lines(self.dir / "none.jsonl")
        self.assertEqual((res.records, res.problems), ([], []))

    def test_torn_last_line_skipped_reported_and_not_glued(self):
        path = self.dir / "t.jsonl"
        jsonl.append_line(path, {"v": 1, "n": 1})
        with open(path, "ab") as f:
            f.write(b'{"v":1,"n":2,"te')  # a crash in the middle of a write
        res = jsonl.read_lines(path)
        self.assertEqual(res.records, [{"v": 1, "n": 1}])
        self.assertEqual([p.kind for p in res.problems], ["torn"])
        self.assertEqual(res.torn[0].line_no, 2)
        jsonl.append_line(path, {"v": 1, "n": 3})  # starts on a fresh line, torn one untouched
        res = jsonl.read_lines(path)
        self.assertEqual([r["n"] for r in res.records], [1, 3])
        self.assertEqual([p.kind for p in res.problems], ["bad"])
        self.assertIn(b'"te\n', path.read_bytes())

    def test_complete_last_line_without_newline_is_kept(self):
        path = self.dir / "n.jsonl"
        path.write_bytes(b'{"v":1,"n":1}\n{"v":1,"n":2}')
        res = jsonl.read_lines(path)
        self.assertEqual(len(res.records), 2)
        self.assertEqual(res.problems, [])

    def test_create_new_file_never_overwrites(self):
        path = self.dir / "x" / "f.txt"
        jsonl.create_new_file(path, b"one")
        with self.assertRaises(FileExistsError):
            jsonl.create_new_file(path, b"two")
        self.assertEqual(path.read_bytes(), b"one")

    def test_write_error_surfaces_as_store_write_error(self):
        blocker = self.dir / "blocker"
        blocker.write_text("a file, not a folder")
        with self.assertRaises(jsonl.StoreWriteError) as cm:
            jsonl.append_line(blocker / "x.jsonl", {"v": 1})
        self.assertIsInstance(cm.exception, OSError)


class LockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "state" / "lock.json"

    def test_lock_file_has_pid_and_port(self):
        with jsonl.WriterLock(self.path, port=4321):
            info = json.loads(self.path.read_text())
            self.assertEqual((info["pid"], info["port"]), (os.getpid(), 4321))

    def test_second_writer_refused(self):
        first = jsonl.WriterLock(self.path, port=1111).acquire()
        try:
            with self.assertRaises(jsonl.LockHeld) as cm:
                jsonl.WriterLock(self.path, port=2222).acquire()
            self.assertEqual(cm.exception.info["port"], 1111)
        finally:
            first.release()

    def test_released_lock_can_be_taken(self):
        jsonl.WriterLock(self.path).acquire().release()
        again = jsonl.WriterLock(self.path, port=9).acquire()
        self.assertEqual(again.read()["port"], 9)
        again.release()

    def test_stale_lock_of_dead_pid_is_taken_over(self):
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"pid": proc.pid, "port": 5555, "started": "x"}))
        self.assertFalse(jsonl.pid_alive(proc.pid))
        lock = jsonl.WriterLock(self.path, port=6666).acquire()
        info = lock.read()
        self.assertEqual((info["pid"], info["port"]), (os.getpid(), 6666))
        lock.release()

    def test_unreadable_lock_file_is_taken_over(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{not json")
        jsonl.WriterLock(self.path).acquire().release()

    def test_pid_alive_of_self_and_bad_values(self):
        self.assertTrue(jsonl.pid_alive(os.getpid()))
        for bad in (0, -1, None, "12"):
            self.assertFalse(jsonl.pid_alive(bad))


class SchemaTest(unittest.TestCase):
    def test_current_version_passes_through_as_copy(self):
        line = {"v": 1, "uid": "u", "x": [1]}
        out = schema.upgrade_line(line)
        self.assertEqual(out, line)
        self.assertIsNot(out, line)

    def test_upgrade_hook_table_runs_in_memory(self):
        calls = []

        def v0_to_v1(line):
            calls.append(line["v"])
            return dict(line, v=1, renamed=line.pop("old", None))

        src = {"v": 0, "old": 5}
        out = schema.upgrade_line(src, {0: v0_to_v1})
        self.assertEqual((out["v"], out["renamed"]), (1, 5))
        self.assertEqual(src, {"v": 0, "old": 5})  # input untouched
        self.assertEqual(calls, [0])

    def test_unknown_or_missing_versions_raise(self):
        with self.assertRaises(schema.SchemaError):
            schema.upgrade_line({"v": 99})
        with self.assertRaises(schema.SchemaError):
            schema.upgrade_line({"uid": "u"})
        with self.assertRaises(schema.SchemaError):
            schema.upgrade_line({"v": 0})  # no hook registered


class RecordsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.paths = Paths(self.tmp.name)

    def test_line_shape_and_reserved_fields(self):
        line = R.make_line("add", None, name="x")
        self.assertEqual(list(line)[:4], ["v", "uid", "at", "op"])
        self.assertEqual((line["v"], line["op"], line["name"]), (1, "add", "x"))
        self.assertTrue(ids.is_ulid(line["uid"]))
        self.assertRegex(line["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")
        with self.assertRaises(ValueError):
            R.make_line("add", None, at="x")
        with self.assertRaises(ValueError):
            R.make_line("explode")

    def test_state_is_latest_line_per_uid_history_kept(self):
        path = self.paths.passages
        a = R.add_line(path, {"name": "A", "title": "one"})["uid"]
        b = R.add_line(path, {"name": "B"})["uid"]
        R.set_line(path, a, {"title": "two"})
        R.retire_line(path, a, "weak")
        R.restore_line(path, a)
        R.retire_line(path, b, "gone")
        R.delete_line(path, b, "mistake")
        states, problems = R.read_state(path)
        self.assertEqual(problems, [])
        self.assertEqual(list(states), [a, b])
        self.assertEqual((states[a]["title"], states[a]["retired"], states[a]["lines"]), ("two", False, 4))
        self.assertEqual((states[b]["retired"], states[b]["deleted"], states[b]["reason"]), (True, True, "mistake"))
        self.assertEqual(len(path.read_text().splitlines()), 7)

    def test_notes_merge_per_field(self):
        tid = R.add_test(self.paths, "1", "m", {}, "p", [], 1)
        R.set_test_note(self.paths, tid, "a", "first")
        R.set_test_note(self.paths, tid, "b", "second")
        R.set_test_note(self.paths, tid, "a", "changed")
        st = R.read_state(self.paths.tests_file)[0][tid]
        self.assertEqual(st["notes"], {"a": "changed", "b": "second"})

    def test_bad_values_rejected(self):
        tid = R.add_test(self.paths, "1", "m", {}, "p", [], 1)
        with self.assertRaises(ValueError):
            R.set_test_state(self.paths, tid, "weird")
        with self.assertRaises(ValueError):
            R.add_mark(self.paths, tid, "r", "s", "p1.s1", "great")
        with self.assertRaises(ValueError):
            R.add_text(self.paths, "n", "en", "ru", "a", "b", label_source="secret")

    def test_text_round_trip_hash_and_versions(self):
        uid = R.add_text(self.paths, "T", "en", "ru", "One.\r\n\r\n\r\nTwo.  \n", "Раз.\n\nДва.",
                         split={"splitter": "x@1", "source": [["One."], ["Two."]], "reference": [["Раз."], ["Два."]]})
        vdir = self.paths.version_dir(uid, 1)
        self.assertEqual((vdir / "source.txt").read_bytes(), b"One.\n\nTwo.\n")
        self.assertEqual(R.read_text_half(self.paths, uid, 1, "reference"), "Раз.\n\nДва.\n")
        self.assertEqual(R.read_split(self.paths, uid, 1)["v"], 1)
        st = R.texts_state(self.paths)[uid]
        self.assertEqual((st["label_source"], st["label_reference"], st["version"]), ("private", "private", 1))
        self.assertEqual(st["sha_source"], sha256_file(vdir / "source.txt"))
        self.assertTrue(R.verify_text_version(self.paths, uid))
        v2 = R.add_text_version(self.paths, uid, "One changed.", "Раз изменено.")
        self.assertEqual(v2, 2)
        self.assertEqual(sorted(R.text_versions(self.paths, uid)), [1, 2])
        self.assertTrue(R.verify_text_version(self.paths, uid, 1))
        R.set_text_label(self.paths, uid, "source", "public")
        self.assertEqual(R.texts_state(self.paths)[uid]["label_source"], "public")

    def test_silent_edit_of_a_text_file_is_refused(self):
        uid = R.add_text(self.paths, "T", "en", "ru", "One.", "Раз.")
        with open(self.paths.version_dir(uid, 1) / "source.txt", "ab") as f:
            f.write(b"sneaky")
        with self.assertRaises(R.HashMismatch):
            R.read_text_half(self.paths, uid, 1, "source")
        with self.assertRaises(R.HashMismatch):
            R.verify_text_version(self.paths, uid)

    def test_version_files_are_written_once(self):
        uid = R.add_text(self.paths, "T", "en", "ru", "One.", "Раз.")
        with self.assertRaises(FileExistsError):
            R._write_version(self.paths, uid, 1, "x", "y", None)

    def test_sent_line_then_result_merge(self):
        tid = R.add_test(self.paths, "1", "m", {}, "p", ["a"], 1)
        rid = R.add_sent(self.paths, tid, "1.A.1", "a", 1, "cloudflare", "@cf/m", {"temperature": 0.7},
                         {"messages": []}, sha256_text("x"))
        mid = R.requests_state(self.paths, tid)[rid]
        self.assertEqual((mid["status"], mid["builder"]), ("sent", "e0-builder@1"))
        R.set_result(self.paths, tid, rid, "ok", reply="r", tokens_in=3)
        st = R.requests_state(self.paths, tid)[rid]
        self.assertEqual((st["status"], st["reply"], st["name"], st["lines"]), ("ok", "r", "1.A.1", 2))
        with self.assertRaises(ValueError):
            R.set_result(self.paths, tid, rid, "great")

    def test_queue_replay(self):
        for t in ("a", "b", "c"):
            R.queue_add(self.paths, t)
        R.queue_move(self.paths, "c", None)
        R.queue_remove(self.paths, "b")
        R.queue_add(self.paths, "d")
        R.queue_move(self.paths, "d", "c")
        self.assertEqual(R.live_queue(self.paths), ["c", "d", "a"])

    def test_write_error_during_a_test_becomes_failed_plus_journal(self):
        tid = R.add_test(self.paths, "1", "m", {}, "p", ["a"], 1)
        blocker = self.paths.experiment_dir / "tests"
        blocker.write_text("a file where the tests folder should be")
        with self.assertRaises(jsonl.StoreWriteError) as cm:
            R.add_sent(self.paths, tid, "1.A.1", "a", 1, "h", "m", {}, {}, "sha")
        self.assertEqual(R.fail_test(self.paths, tid, cm.exception), [])
        self.assertEqual(R.read_state(self.paths.tests_file)[0][tid]["state"], "failed")
        j = R.load_lines(self.paths.journal).records
        self.assertEqual((j[-1]["event"], j[-1]["test"]), ("write_error", tid))

    def test_fail_test_reports_what_it_could_not_write(self):
        blocker = Path(self.tmp.name) / "private"
        blocker.write_text("not a folder")
        self.assertEqual(sorted(R.fail_test(self.paths, "t", "boom")), ["journal", "state"])


class PathsTest(unittest.TestCase):
    def test_env_overrides_home(self):
        old = os.environ.get(ENV_HOME)
        try:
            os.environ[ENV_HOME] = "some/where"
            self.assertEqual(Paths().private, Path("some/where/private"))
            os.environ.pop(ENV_HOME)
            self.assertEqual(default_home(), REPO / "evaluation")
        finally:
            if old is not None:
                os.environ[ENV_HOME] = old

    def test_layout_names(self):
        p = Paths("h")
        self.assertEqual(p.requests_file("T"), Path("h/private/experiments/e0/tests/T/requests.jsonl"))
        self.assertEqual(p.version_dir("X", 2), Path("h/private/texts/X/v2"))
        self.assertEqual(p.lock, Path("h/private/state/lock.json"))


class FixtureV1Test(unittest.TestCase):
    def setUp(self):
        self.paths = Paths(FIXTURE)

    def test_loads_every_file(self):
        texts = R.texts_state(self.paths)
        self.assertEqual(sorted(t["name"] for t in texts.values()), ["The Lantern Keeper", "The Salt Road"])
        by_name = {t["name"]: t for t in texts.values()}
        self.assertEqual((by_name["The Lantern Keeper"]["label_source"], by_name["The Salt Road"]["label_reference"]),
                         ("public", "private"))
        for uid in texts:
            self.assertTrue(R.verify_text_version(self.paths, uid))
        self.assertEqual(len(R.read_state(self.paths.models)[0]), 1)
        self.assertEqual(len(R.read_state(self.paths.prompts)[0]), 1)
        passages = R.read_state(self.paths.passages)[0]
        self.assertEqual(sorted(p["name"] for p in passages.values()), ["A", "B"])
        tests, problems = R.read_state(self.paths.tests_file)
        self.assertEqual(problems, [])
        (test,) = tests.values()
        self.assertEqual((test["state"], len(test["passages"]), "overall" in test["notes"]), ("done", 2, True))
        reqs = R.requests_state(self.paths, test["uid"])
        self.assertEqual(sorted(r["status"] for r in reqs.values()), ["cut", "ok"])
        cut = [r for r in reqs.values() if r["status"] == "cut"][0]
        self.assertEqual((cut["finish"], cut["name"]), ("length", "1.B.1"))
        self.assertEqual(len(R.marks_state(self.paths, test["uid"])), 3)
        self.assertEqual(len(R.load_lines(self.paths.journal).records), 1)
        self.assertEqual(R.live_queue(self.paths), [test["uid"]])
        self.assertEqual(R.read_state(self.paths.experiment_file)[0].popitem()[1]["question"][:5], "Which")

    def test_no_torn_or_unreadable_lines_anywhere(self):
        for path in (FIXTURE / "private").rglob("*.jsonl"):
            self.assertEqual(R.load_lines(path).problems, [], path)

    def test_fixture_files_are_lf_utf8(self):
        for path in (FIXTURE / "private").rglob("*"):
            if path.is_file():
                data = path.read_bytes()
                self.assertNotIn(b"\r", data, path)
                data.decode("utf-8")

    def test_stored_split_pairs_or_is_whole(self):
        for uid in R.texts_state(self.paths):
            split = R.read_split(self.paths, uid, 1)
            self.assertEqual(split["v"], 1)
            for entry in pair_text(split["source"], split["reference"]):
                self.assertTrue(entry["pairs"] == WHOLE or isinstance(entry["pairs"], list))


class NoDestructiveCallsTest(unittest.TestCase):
    FORBIDDEN = {"unlink", "rmtree", "remove", "removedirs", "rmdir", "rename", "renames", "truncate",
                 "delete", "ftruncate"}

    def test_store_modules_have_no_delete_rename_truncate_calls(self):
        files = sorted(p for p in STORE_DIR.glob("*.py") if p.name != "export.py")
        self.assertGreaterEqual(len(files), 6)
        found = []
        for path in files:
            tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn = node.func
                name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                if name in self.FORBIDDEN:
                    found.append((path.name, node.lineno, name))
                if isinstance(fn, ast.Attribute) and fn.attr in ("replace", "move") \
                        and isinstance(fn.value, ast.Name) and fn.value.id in ("os", "shutil"):
                    found.append((path.name, node.lineno, fn.attr))
        self.assertEqual(found, [])

    def test_scan_notices_a_forbidden_call(self):
        tree = ast.parse("import os\nos.unlink('x')\n")
        names = [n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call)]
        self.assertIn("unlink", set(names) & self.FORBIDDEN)


if __name__ == "__main__":
    unittest.main()
