"""The service behind the HTTP routes: every operation on the data, the runner, git and export.

Handlers take the JSON body and change the files; the route layer then answers the new bundle.
All file access of the server goes through `self.lock`.
"""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse

from ..experiments.e0 import builder as builders
from ..experiments.e0 import tests as e0tests
from ..store import alignments, jsonl, ratings, records
from ..store import test_export
from ..store.export import LeakError, export
from ..store.paths import Paths
from ..store import passages as passage_tools
from ..text import split as splitter
from . import bundle as bundle_mod
from . import codever
from . import hostlookup
from .gitsync import GitSync
from .life import Life
from .runner import Runner

MAINTENANCE_S = 600


class Download:
    """A file answer of a GET route: raw bytes, their content type and extra headers."""

    def __init__(self, data, ctype, headers):
        self.data, self.ctype, self.headers = data, ctype, headers


class ApiError(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def _need(body, *keys):
    for key in keys:
        if body.get(key) in (None, ""):
            raise ApiError("missing field %r" % key)


def _split_of(source, reference):
    return {"splitter": splitter.SPLITTER,
            "source": splitter.split_text(records.paragraphs(source)),
            "reference": splitter.split_text(records.paragraphs(reference))}


class Service:
    def __init__(self, home=None, clock=time.monotonic, sleep=None, idle_s=None):
        self.paths = Paths(home)
        self.clock = clock
        self.lock = threading.RLock()
        self.life = Life(clock) if idle_s is None else Life(clock, idle_s)
        self.runner = Runner(self.paths, self.lock, self.cfg, clock=clock, sleep=sleep,
                             on_test_done=self.after_test)
        self.git = GitSync(self.paths, self.cfg, report=self.report)
        self.issues = {}            # event -> text, shown in status.problems
        self.host_models = {}
        self._last_maintenance = clock()
        self._exiting = False
        self.routes = self._routes()

    # ------------------------------------------------------------ config, reporting
    def cfg(self):
        try:
            data = json.loads(self.paths.config.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def report(self, event, detail=""):
        """A problem of git or export: journal line + a line in status.problems (until it goes away)."""
        self.issues[event] = "%s: %s" % (event, detail)
        try:
            with self.lock:
                records.journal(self.paths, "", event, detail)
        except (OSError, ValueError):
            pass

    def clear_issue(self, *events):
        for e in events:
            self.issues.pop(e, None)

    # ------------------------------------------------------------ life of the service
    def start(self):
        self.migrate()
        self.git.setup()
        if self.git.pull():
            self.clear_issue("pull_failed")
        self.git.not_pushed = self.git.count_not_pushed()
        self.runner.start()
        threading.Thread(target=self.refresh_host_models, name="evalhub-models", daemon=True).start()

    def migrate(self):
        """One-time data steps at start: a text that never had a passage gets a whole-text one."""
        try:
            with self.lock:
                passage_tools.ensure_whole_passages(self.paths)
        except (OSError, ValueError, KeyError) as exc:
            self.report("migrate_failed", "%s: %s" % (type(exc).__name__, exc))

    def refresh_host_models(self):
        cfg = self.cfg()
        found = {}
        for hid, host in hostlookup.all_hosts().items():
            try:
                found[hid] = {"models": host.list_models(cfg), "error": None}
            except Exception as exc:
                found[hid] = {"models": [], "error": "%s: %s" % (type(exc).__name__, exc)}
        self.host_models = found

    def run_export(self):
        try:
            with self.lock:
                export(self.paths)
            self.clear_issue("export_leak", "export_failed")
            return True
        except LeakError as exc:
            self.report("export_leak", str(exc))
        except (OSError, ValueError) as exc:
            self.report("export_failed", "%s: %s" % (type(exc).__name__, exc))
        return False

    def run_sync(self):
        with self.lock:
            made = self.git.commit()
        self.git.push()
        if self.git.not_pushed == 0:
            self.clear_issue("push_failed")
        return made

    def after_test(self, test_uid):
        """Called by the runner after a finished test."""
        self.run_export()
        self.run_sync()

    def tick(self):
        """One step of the monitor: periodic maintenance, then the exit decision (True = exit now)."""
        if self.clock() - self._last_maintenance >= MAINTENANCE_S:
            self._last_maintenance = self.clock()
            if self.git.has_changes():
                self.run_export()
                self.run_sync()
        return self.should_exit()

    def should_exit(self):
        with self.lock:
            queue_empty = not records.live_queue(self.paths)
        return self.life.should_exit(self.runner.is_running(), queue_empty, self.runner.paused)

    def finalize(self):
        """Last steps before the process ends: stop the worker, export, commit, push."""
        if self._exiting:
            return
        self._exiting = True
        self.runner.shutdown()
        self.run_export()
        self.run_sync()

    # ------------------------------------------------------------ bundle
    def status(self):
        st = self.runner.status()
        st.update({"not_pushed": self.git.not_pushed, "stopping": self.life.stop_mode, "code": codever.CODE,
                   "code_stale": codever.stale(time.monotonic()), "problems": sorted(self.issues.values())})
        return st

    def bundle(self):
        with self.lock:
            return bundle_mod.bundle(self.paths, hosts=hostlookup.all_hosts(), host_models=self.host_models,
                                     runtime={"queue": records.live_queue(self.paths), "status": self.status(),
                                              "checks": self.runner.check_states()})

    def raw(self, test_uid, request_uid):
        with self.lock:
            req = records.requests_state(self.paths, test_uid).get(request_uid)
        if req is None:
            raise ApiError("unknown request", 404)
        return {"request": request_uid, "request_body": req.get("request"), "response_raw": req.get("response_raw")}

    def export(self, test_uid, kind):
        """The download of one test (see store/test_export.py)."""
        if kind not in test_export.KINDS:
            raise ApiError("kind must be one of %s" % ", ".join(test_export.KINDS))
        try:
            with self.lock:
                data, ctype, suffix = test_export.build(self.paths, test_uid, kind)
                name = (records.read_state(self.paths.tests_file)[0].get(test_uid) or {}).get("name")
        except test_export.UnknownTest as exc:
            raise ApiError(str(exc), 404)
        plain, utf = test_export.file_name("test %s" % name if name else "", test_uid, suffix)
        return Download(data, ctype, {"Content-Disposition": "attachment; filename=\"%s\"; filename*=UTF-8''%s"
                                      % (plain, urllib.parse.quote(utf, safe=""))})

    # ------------------------------------------------------------ routing
    def handle_get(self, path, query):
        if path == "/api/export":
            try:
                return 200, self.export(query.get("test", ""), query.get("kind", ""))
            except ApiError as exc:
                return exc.code, {"error": str(exc)}
        if path == "/api/bundle":
            return 200, self.bundle()
        if path == "/api/raw":
            try:
                return 200, self.raw(query.get("test", ""), query.get("request", ""))
            except ApiError as exc:
                return exc.code, {"error": str(exc)}
        return 404, {"error": "not found"}

    def handle_post(self, path, body):
        fn = self.routes.get(path)
        if fn is None:
            return 404, {"error": "not found"}
        if not isinstance(body, dict):
            return 400, {"error": "the body must be a JSON object"}
        try:
            with self.lock:
                fn(body)
            return 200, self.bundle()
        except ApiError as exc:
            return exc.code, {"error": str(exc)}
        except jsonl.StoreWriteError as exc:
            return 500, {"error": "write failed: %s" % exc}
        except (e0tests.TestError, builders.UnknownBuilder, records.HashMismatch, ValueError, KeyError) as exc:  # AlignError is a ValueError
            return 400, {"error": str(exc.args[0]) if isinstance(exc, KeyError) and exc.args else str(exc)}

    def _routes(self):
        return {
            "/api/text": self.add_text, "/api/text/label": self.text_label, "/api/text/version": self.text_version,
            "/api/text/meta": self.text_meta,
            "/api/passage": self.add_passage, "/api/passage/new": self.passage_new,
            "/api/passage/cut": self.passage_cut, "/api/passage/rename": self.passage_rename,
            "/api/passage/retire": self.passage_retire,
            "/api/passage/restore": self.passage_restore, "/api/passage/delete": self.passage_delete,
            "/api/passage/undelete": self.passage_undelete,
            "/api/passage/edit": self.passage_edit,
            "/api/prompt": self.add_prompt, "/api/model": self.add_model, "/api/model/limits": self.model_limits,
            "/api/test": self.add_test, "/api/test/delete": self.test_delete, "/api/test/undelete": self.test_undelete, "/api/test/note": self.test_note,
            "/api/test/rerun_cut": self.rerun_cut,
            "/api/queue/add": self.queue_add, "/api/queue/move": self.queue_move,
            "/api/queue/remove": self.queue_remove, "/api/queue/continue": self.queue_continue,
            "/api/queue/pause": self.queue_pause,
            "/api/mark": self.mark, "/api/grade": self.grade, "/api/pair": self.pair,
            "/api/ping": self.ping, "/api/stop": self.stop, "/api/restart": self.restart,
            "/api/hosts/refresh": self.hosts_refresh, "/api/hosts/check": self.hosts_check,
            "/api/align": self.align, "/api/align/undo": self.align_undo,
        }

    # ------------------------------------------------------------ texts
    def _text(self, uid):
        st = records.texts_state(self.paths).get(uid)
        if st is None or st.get("deleted"):
            raise ApiError("unknown text %s" % uid)
        return st

    def add_text(self, b):
        self._create_text(b)

    def _create_text(self, b):
        _need(b, "name", "source", "reference")
        if not records.paragraphs(b["source"]) or not records.paragraphs(b["reference"]):
            raise ApiError("source and reference must not be empty")
        meta = {k: b[k] for k in records.META_FIELDS if k in b}
        return records.add_text(self.paths, b["name"], b.get("src_lang") or "en", b.get("tgt_lang") or "ru",
                                b["source"], b["reference"], b.get("label_source") or "private",
                                b.get("label_reference") or "private",
                                split=_split_of(b["source"], b["reference"]), origin=b.get("origin") or "",
                                meta=meta)

    def text_meta(self, b):
        """Author and links of the source and / or the reference of a text (only the fields given)."""
        _need(b, "text")
        self._text(b["text"])
        records.set_text_meta(self.paths, b["text"], {k: b[k] for k in records.META_FIELDS if k in b})

    def text_label(self, b):
        _need(b, "text", "half", "label")
        self._text(b["text"])
        records.set_text_label(self.paths, b["text"], b["half"], b["label"])

    def text_version(self, b):
        _need(b, "text", "source", "reference")
        self._text(b["text"])
        records.add_text_version(self.paths, b["text"], b["source"], b["reference"],
                                 split=_split_of(b["source"], b["reference"]), origin=b.get("origin"))

    # ------------------------------------------------------------ passages
    def _passage_name(self):
        return passage_tools.next_name(self.paths)

    def passage_new(self, b):
        """Add passage: saves the text (like /api/text; `name` = its name and the passage title) and a passage
        with all its sentences. Optional author / links of each half (see /api/text)."""
        uid = self._create_text(b)
        text = self._text(uid)
        split = records.read_split(self.paths, uid, text["version"])
        ids = passage_tools.sentence_ids(split)
        if not ids:
            raise ApiError("the source has no sentences")
        records.add_passage(self.paths, self._passage_name(), b["name"], uid, text["version"], ids)

    def passage_cut(self, b):
        """Take part of a passage as a new one: same text and version, `from` = the parent, a subset of its
        sentences. Without `title` the title is "<parent title> · ¶N" (exactly one whole paragraph N) or
        "<parent title> · N sentences"."""
        _need(b, "from", "sentences")
        parent = self._passage(b["from"])
        split = records.read_split(self.paths, parent["text"], parent["text_v"])
        if split is None:
            raise ApiError("the text has no split")
        ids = self._check_sentences(b["sentences"], split)
        if not set(ids) <= set(parent.get("sentences") or []):
            raise ApiError("the sentences must belong to the passage it is cut from")
        title = b.get("title")
        if not title:
            title = passage_tools.cut_title(parent.get("title") or parent.get("name") or "", split, ids)
        elif not isinstance(title, str):
            raise ApiError("title must be text")
        records.add_passage(self.paths, self._passage_name(), title, parent["text"], parent["text_v"], ids,
                            parent["uid"])

    def passage_rename(self, b):
        """A title is not content: allowed also for a passage that a test uses."""
        _need(b, "uid", "title")
        self._passage(b["uid"])
        if not isinstance(b["title"], str) or not b["title"].strip():
            raise ApiError("title must be text")
        records.set_line(self.paths.passages, b["uid"], {"title": b["title"].strip()})

    def add_passage(self, b):
        _need(b, "text", "sentences")
        text = self._text(b["text"])
        version = text["version"]
        split = records.read_split(self.paths, b["text"], version)
        if split is None:
            raise ApiError("the text has no split")
        ids = self._check_sentences(b["sentences"], split)
        title = b.get("title") or ""
        name = b.get("name") or self._passage_name()
        records.add_passage(self.paths, name, title, b["text"], version, ids, b.get("from"))

    @staticmethod
    def _check_sentences(sentences, split):
        """Sorted unique sentence ids, each present in the source split."""
        if not isinstance(sentences, (list, tuple)) or not sentences:
            raise ApiError("sentences must be a non-empty list")
        ids = list(sentences)
        for sid in ids:
            try:
                p, s = builders.sentence_key(sid)
            except (ValueError, TypeError):
                raise ApiError("bad sentence id %r" % (sid,)) from None
            if p < 1 or s < 1 or p > len(split["source"]) or s > len(split["source"][p - 1]):
                raise ApiError("sentence %s is not in the text" % sid)
        return sorted(set(ids), key=builders.sentence_key)

    def _passage(self, uid):
        st = records.read_state(self.paths.passages)[0].get(uid)
        if st is None or st.get("deleted"):
            raise ApiError("unknown passage %s" % uid)
        return st

    def _refuse_if_used(self, passage_uid):
        for test in records.read_state(self.paths.tests_file)[0].values():
            if not test.get("deleted") and passage_uid in (test.get("passages") or []):
                raise ApiError("used in a test", 409)

    def passage_edit(self, b):
        _need(b, "uid")
        passage = self._passage(b["uid"])
        if "title" not in b and "sentences" not in b:
            raise ApiError("nothing to change: give title or sentences")
        self._refuse_if_used(b["uid"])
        fields = {}
        if "title" in b:
            if not isinstance(b["title"], str):
                raise ApiError("title must be text")
            fields["title"] = b["title"]
        if "sentences" in b:
            split = records.read_split(self.paths, passage["text"], passage["text_v"])
            if split is None:
                raise ApiError("the text has no split")
            fields["sentences"] = self._check_sentences(b["sentences"], split)
        records.set_line(self.paths.passages, b["uid"], fields)

    def passage_retire(self, b):
        _need(b, "uid")
        self._passage(b["uid"])
        records.retire_line(self.paths.passages, b["uid"], b.get("reason") or "")

    def passage_restore(self, b):
        _need(b, "uid")
        self._passage(b["uid"])
        records.restore_line(self.paths.passages, b["uid"])

    def passage_delete(self, b):
        _need(b, "uid")
        self._passage(b["uid"])
        self._refuse_if_used(b["uid"])
        records.delete_line(self.paths.passages, b["uid"], b.get("reason") or "")

    def passage_undelete(self, b):
        _need(b, "uid")
        st = records.read_state(self.paths.passages)[0].get(b["uid"])
        if st is None or not st.get("deleted"):
            raise ApiError("passage %s is not deleted" % b["uid"])
        records.undelete_line(self.paths.passages, b["uid"])

    # ------------------------------------------------------------ prompts, models
    def add_prompt(self, b):
        _need(b, "text")
        nums = [int(n[1:]) for n in (st.get("name", "") for st in records.read_state(self.paths.prompts)[0].values())
                if n[:1] == "P" and n[1:].isdigit()]
        records.add_prompt(self.paths, "P%d" % (max(nums) + 1 if nums else 1), b["text"], b.get("from"))

    def add_model(self, b):
        _need(b, "host", "model")
        host = hostlookup.all_hosts().get(b["host"])
        if host is None:
            raise ApiError("unknown host %r" % b["host"])
        defaults = b.get("defaults")
        if defaults is None:
            defaults = host.default_settings(b["model"])
        records.add_model(self.paths, b.get("name") or b["model"], b["host"], b["model"], defaults,
                          b.get("limits") or {})

    def model_limits(self, b):
        _need(b, "uid")
        if b["uid"] not in records.read_state(self.paths.models)[0]:
            raise ApiError("unknown model")
        limits = b.get("limits") or {}
        for key, value in limits.items():
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
                raise ApiError("limit %r must be a number" % key)
        records.set_model_limits(self.paths, b["uid"], limits)

    # ------------------------------------------------------------ tests
    def add_test(self, b):
        _need(b, "prompt", "passages")
        arms = b.get("arms")
        if arms is None:
            _need(b, "model")
            arms = [{"model": b["model"], "settings": b.get("settings") or {}}]
        goal = b.get("goal")
        if goal is not None and not isinstance(goal, str):
            raise ApiError("goal must be text")
        before = set(records.read_state(self.paths.tests_file)[0])
        e0tests.create_arms(self.paths, hostlookup.all_hosts(), arms, b["prompt"], b["passages"],
                            b.get("repeats") or 1)
        if goal and goal.strip():
            for uid in records.read_state(self.paths.tests_file)[0]:
                if uid not in before:
                    records.set_test_note(self.paths, uid, "goal", goal.strip())

    def _test(self, uid):
        st = records.read_state(self.paths.tests_file)[0].get(uid)
        if st is None or st.get("deleted"):
            raise ApiError("unknown test %s" % uid)
        return st

    def test_delete(self, b):
        _need(b, "uid")
        self._test(b["uid"])
        if (self.runner.running or {}).get("test") == b["uid"]:
            raise ApiError("the test is running; pause the queue first")
        if b["uid"] in records.live_queue(self.paths):
            records.queue_remove(self.paths, b["uid"])
        records.delete_line(self.paths.tests_file, b["uid"], b.get("reason") or "")

    def test_undelete(self, b):
        """Undo of a delete: the test comes back; `queued` puts it back in the queue behind `after`
        (a test uid, or the front when null)."""
        _need(b, "uid")
        st = records.read_state(self.paths.tests_file)[0].get(b["uid"])
        if st is None or not st.get("deleted"):
            raise ApiError("test %s is not deleted" % b["uid"])
        records.undelete_line(self.paths.tests_file, b["uid"])
        if b.get("queued") and b["uid"] not in records.live_queue(self.paths):
            records.queue_add(self.paths, b["uid"])
            after = b.get("after")
            records.queue_move(self.paths, b["uid"], after if after in records.live_queue(self.paths) else None)
            self.runner.wake()

    def test_note(self, b):
        _need(b, "uid", "field")
        self._test(b["uid"])
        records.set_test_note(self.paths, b["uid"], b["field"], b.get("text") or "")

    def rerun_cut(self, b):
        _need(b, "uid")
        self._test(b["uid"])
        e0tests.rerun_cut(self.paths, hostlookup.all_hosts(), b["uid"], b.get("max_tokens"))
        self.queue_add({"test": b["uid"]})

    # ------------------------------------------------------------ queue
    def queue_add(self, b):
        _need(b, "test")
        self._test(b["test"])
        if (self.runner.running or {}).get("test") != b["test"]:
            if not e0tests.pending(self.paths, b["test"]):
                raise ApiError("nothing left to run in this test")
        if b["test"] not in records.live_queue(self.paths):
            records.queue_add(self.paths, b["test"])
        if (self.runner.running or {}).get("test") != b["test"]:
            records.set_test_state(self.paths, b["test"], "queued")
        self.runner.wake()

    def queue_move(self, b):
        _need(b, "test")
        if b["test"] not in records.live_queue(self.paths):
            raise ApiError("the test is not in the queue")
        records.queue_move(self.paths, b["test"], b.get("after"))

    def queue_remove(self, b):
        _need(b, "test")
        if b["test"] in records.live_queue(self.paths):
            records.queue_remove(self.paths, b["test"])
            if (self.runner.running or {}).get("test") != b["test"]:
                has = self.paths.requests_file(b["test"]).exists()
                records.set_test_state(self.paths, b["test"], "paused" if has else "new")

    def queue_continue(self, b):
        self.runner.continue_()

    def queue_pause(self, b):
        self.runner.pause("paused by you")

    # ------------------------------------------------------------ marks
    def mark(self, b):
        _need(b, "test", "request", "unit", "anchor", "value")
        self._test(b["test"])
        vs = b.get("vs") or "reference"
        marks = records.marks_state(self.paths, b["test"])
        same = [m for m in marks.values() if not m.get("deleted") and m.get("request") == b["request"]
                and m.get("unit") == b["unit"] and m.get("anchor") == b["anchor"] and m.get("vs") == vs]
        path = self.paths.marks_file(b["test"])
        if b["value"] == "clear":
            for m in same:
                records.delete_line(path, m["uid"], "cleared")
            return
        if b["unit"] not in ("s", "p") or b["value"] not in records.MARK_VALUES:
            raise ApiError("bad unit or value")
        if same:
            fields = {"value": b["value"]}
            if "comment" in b:
                fields["comment"] = b["comment"]
            records.set_line(path, same[0]["uid"], fields)
        else:
            records.add_mark(self.paths, b["test"], b["request"], b["unit"], b["anchor"], b["value"], vs,
                             b.get("comment") or "")

    # ------------------------------------------------------------ grades
    def grade(self, b):
        """One grade line of a reply: grade -1 / 0 / 1 / null, rank "best" / "worst" / null, comment.

        A key that is absent keeps the reply's current value (as the page reads it); `rank` best forces grade 1,
        worst forces grade -1; a new `grade` without `rank` keeps the rank only if it fits (best with 1, worst
        with -1). Which reply holds the one best / worst is decided when reading."""
        _need(b, "test", "request", "unit", "anchor")
        self._test(b["test"])
        reqs = records.requests_state(self.paths, b["test"])
        if b["request"] not in reqs or reqs[b["request"]].get("deleted"):
            raise ApiError("not a request of this test")
        if b["unit"] not in ("s", "p"):
            raise ApiError("bad unit")
        now = ratings.own_state(ratings.read_grades(self.paths, b["test"], reqs), b["request"], b["unit"],
                                b["anchor"])
        grade, rank, comment = now["grade"], now["rank"], now["comment"]
        if "grade" in b:
            grade = b["grade"]
            if isinstance(grade, bool) or grade not in records.GRADES:
                raise ApiError("bad grade")
            if "rank" not in b and (rank, grade) not in ((None, grade), ("best", 1), ("worst", -1)):
                rank = None
        if "rank" in b:
            rank = b["rank"]
            if rank not in records.RANKS:
                raise ApiError("bad rank")
        if "comment" in b:
            comment = b["comment"]
            if not isinstance(comment, str):
                raise ApiError("comment must be text")
        records.add_grade(self.paths, b["test"], b["request"], b["unit"], b["anchor"], grade, rank, comment)

    # ------------------------------------------------------------ comparisons
    def _request_anywhere(self, uid):
        """(test uid, request state) of a request of any live test, or None."""
        for test in records.read_state(self.paths.tests_file)[0].values():
            if test.get("deleted"):
                continue
            req = records.requests_state(self.paths, test["uid"]).get(uid)
            if req is not None and not req.get("deleted"):
                return test["uid"], req
        return None

    def pair(self, b):
        """A comparison of reply `a` (of `test`) with `b` = a request uid (same or another test) or "reference";
        score -2..2 or "clear". An old mark against the reference that this replaces is cleared."""
        _need(b, "test", "a", "b", "unit", "anchor", "score")
        self._test(b["test"])
        a, other, score = b["a"], b["b"], b["score"]
        if a == other:
            raise ApiError("a reply cannot be compared with itself")
        reqs = records.requests_state(self.paths, b["test"])
        if a not in reqs:
            raise ApiError("not a request of this test")
        if other != records.REFERENCE:
            if other in reqs:
                if reqs[a].get("arm", 0) == reqs[other].get("arm", 0):
                    raise ApiError("both replies are of the same model")
            elif self._request_anywhere(other) is None:
                raise ApiError("unknown reply to compare with")
        if b["unit"] not in ("s", "p"):
            raise ApiError("bad unit")
        if score != "clear" and (isinstance(score, bool) or not isinstance(score, int)
                                 or score not in records.PAIR_SCORES):
            raise ApiError("bad score")
        blind = b.get("blind", False)
        if not isinstance(blind, bool):
            raise ApiError("blind must be true or false")
        path = self.paths.pairs_file(b["test"])
        same = [p for p in records.pairs_state(self.paths, b["test"]).values()
                if not p.get("deleted") and p.get("unit") == b["unit"] and p.get("anchor") == b["anchor"]
                and {p.get("a"), p.get("b")} == {a, other}]
        if score == "clear":
            for p in same:
                records.delete_line(path, p["uid"], "cleared")
        elif same:
            records.set_line(path, same[0]["uid"], {"a": a, "b": other, "score": score, "blind": blind})
        else:
            records.add_pair(self.paths, b["test"], a, other, b["unit"], b["anchor"], score, blind)
        if other == records.REFERENCE:
            marks = records.marks_state(self.paths, b["test"])
            for m in ratings.live_marks_vs_reference(marks, a, b["unit"], b["anchor"]):
                if m.get("comment"):  # keep the old comment alive as the grade comment before the mark goes
                    now = ratings.own_state(ratings.read_grades(self.paths, b["test"], reqs, marks), a, b["unit"],
                                            b["anchor"])
                    if not now["comment"] or now["comment"] == m["comment"]:
                        records.add_grade(self.paths, b["test"], a, b["unit"], b["anchor"], now["grade"],
                                          now["rank"], m["comment"])
                records.delete_line(self.paths.marks_file(b["test"]), m["uid"], "cleared")

    # ------------------------------------------------------------ life
    def ping(self, b):
        self.life.ping()

    def hosts_check(self, b):
        _need(b, "host")
        host = hostlookup.all_hosts().get(b["host"])
        if host is None or not hasattr(host, "check_models"):
            raise ApiError("host %r has no availability check" % b["host"])
        self.runner.request_check(b["host"])

    # ------------------------------------------------------------ sentence matching
    def align(self, b):
        _need(b, "text", "version", "p", "src", "ref")
        st = self._text(b["text"])
        version = b["version"]
        if isinstance(version, bool) or version not in records.text_versions(self.paths, b["text"]):
            raise ApiError("text %s has no version %r" % (b["text"], version))
        split = records.read_split(self.paths, b["text"], version)
        if not split:
            raise ApiError("this text version has no sentence split")
        live = [g for g in records.live_alignments(self.paths, b["text"])
                if g["version"] == version and g["p"] == b["p"]]
        src, ref = alignments.check_new_group(split, live, b["p"], b["src"], b["ref"])
        records.add_alignment(self.paths, b["text"], version, b["p"], src, ref)

    def align_undo(self, b):
        _need(b, "uid")
        for text_uid in records.texts_state(self.paths):
            for g in records.live_alignments(self.paths, text_uid):
                if g["uid"] == b["uid"]:
                    alignments.check_undo(self.paths, text_uid, g)
                    records.delete_line(self.paths.alignments_file(text_uid), g["uid"], "undone")
                    return
        raise ApiError("unknown alignment %s" % b["uid"], 404)

    def hosts_refresh(self, b):
        threading.Thread(target=self.refresh_host_models, daemon=True).start()

    def restart(self, b):
        """Start this server again with the code now on disk: a new start sees the older code here and
        replaces it (the request in flight finishes, the queue stays paused, the port stays)."""
        if not codever.stale(time.monotonic(), every_s=0):
            raise ApiError("the server already runs the current code", 409)
        root = codever.CORE.parent.parent
        flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        subprocess.Popen([sys.executable, "-m", "evaluation.core.server", "--no-browser", "--home", str(self.paths.home)],
                         cwd=str(root), creationflags=flags, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop(self, b):
        busy = self.runner.is_running() or (not self.runner.paused and bool(records.live_queue(self.paths)))
        mode = self.life.request_stop(b.get("mode") or "pause_stop", busy)
        if mode == "pause_stop":
            self.runner.pause("stopping")
