"""Evaluation server: routes, runner, restart, life, git sync, export, summary. Hosts are fakes."""

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from evaluation.core.experiments.e0 import builder, summary
from evaluation.core.experiments.e0 import tests as e0tests
from evaluation.core.hosts import base
from evaluation.core.server import bundle as bundle_mod
from evaluation.core.server import hostlookup
from evaluation.core.server.api import Service
from evaluation.core.server.app import App, find_running
from evaluation.core.store import records
from evaluation.core.store.paths import Paths

SOURCE = ("The first paragraph has one sentence that is long enough. And it has a second sentence as well.\n\n"
          "The second paragraph stands alone and is quite long too.")
REFERENCE = ("Pervyj abzac imeet odno dostatochno dlinnoe predlozhenie. I u nego est vtoroe predlozhenie tozhe.\n\n"
             "Vtoroj abzac stoit odin i tozhe dostatochno dlinnyj.")
SENTENCES = ["p1.s1", "p1.s2", "p2.s1"]


class FakeCloudflare(base.Host):
    id = "cloudflare"
    title = "Fake Cloudflare"
    limit_kind = "neurons_day"

    def __init__(self):
        self.calls = []

    def settings_schema(self):
        return [{"key": "temperature", "type": "number", "min": 0.01, "max": 2, "default": 0.7},
                {"key": "max_tokens", "type": "int", "min": 1, "max": 400, "default": 100}]

    def list_models(self, cfg):
        return [{"model": "ok", "name": "ok"}]

    def send(self, cfg, model, settings, system, user):
        self.calls.append((model, dict(settings), user))
        if model == "dayl":
            raise base.DayLimit("used up")
        if model == "bad":
            raise base.BadRequest("settings refused")
        if model == "unav":
            raise base.Unavailable("network: timeout")
        if model == "slow":
            time.sleep(0.5)
        finish = "length" if model == "cut" and settings.get("max_tokens", 0) < 200 else "stop"
        return base.Reply(request={"model": model, "settings": dict(settings), "user": user},
                          response_raw={"n": len(self.calls)}, text="T: " + user, finish=finish,
                          tokens_in=10, tokens_out=5, tokens_reasoning=None, neurons=2.5,
                          model_version="v-" + model, ms=3)


class FakeGoogle(base.Host):
    id = "google"
    title = "Fake Google"
    limit_kind = "requests_day"

    def __init__(self):
        self.calls = []
        self.throttle_once = False

    def settings_schema(self):
        return [{"key": "temperature", "type": "number", "min": 0.01, "max": 2, "default": 1.0},
                {"key": "max_output_tokens", "type": "int", "min": 1, "max": 400, "default": 100}]

    def list_models(self, cfg):
        raise base.InvalidKey("no key")

    def send(self, cfg, model, settings, system, user):
        self.calls.append(model)
        if self.throttle_once:
            self.throttle_once = False
            raise base.Throttled(600.0)
        return base.Reply(request={"model": model}, response_raw={}, text="G: " + user, finish="stop",
                          tokens_in=20, tokens_out=10, ms=4)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def wait_for(cond, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.cf, self.g = FakeCloudflare(), FakeGoogle()
        hosts = {"cloudflare": self.cf, "google": self.g}
        patch = mock.patch.object(hostlookup, "all_hosts", lambda: hosts)
        patch.start()
        self.addCleanup(patch.stop)
        self.set_env("EVALHUB_NO_PUSH", "1")
        self.sleeps = []
        self.services = []

    def set_env(self, name, value):
        """Set or drop one variable and restore only it (patch.dict would rewrite the whole environment)."""
        old = os.environ.get(name)
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
        self.addCleanup(lambda: os.environ.pop(name, None) if old is None else os.environ.__setitem__(name, old))

    def service(self, **kw):
        kw.setdefault("sleep", self.sleeps.append)
        svc = Service(self.home, **kw)
        svc.start()
        self.services.append(svc)
        self.addCleanup(svc.finalize)
        return svc

    def post(self, svc, path, body=None, ok=True):
        code, out = svc.handle_post(path, body or {})
        if ok:
            self.assertEqual(code, 200, out)
        return code, out

    def seed(self, svc, model="ok", host="cloudflare", repeats=1, settings=None, limits=None):
        """text, passage, prompt, model, test -> uids."""
        self.post(svc, "/api/text", {"name": "T1", "source": SOURCE, "reference": REFERENCE,
                                      "label_source": "public", "label_reference": "public"})
        b = svc.bundle()
        text = b["texts"][-1]["uid"]
        self.post(svc, "/api/passage", {"text": text, "title": "all", "sentences": SENTENCES})
        self.post(svc, "/api/prompt", {"text": "Translate to Russian."})
        self.post(svc, "/api/model", {"host": host, "model": model, "name": model, "limits": limits or {}})
        b = svc.bundle()
        ids = dict(text=text, passage=b["passages"][-1]["uid"], prompt=b["prompts"][-1]["uid"],
                   model=b["models"][-1]["uid"])
        self.post(svc, "/api/test", {"model": ids["model"], "settings": settings or {}, "prompt": ids["prompt"],
                                      "passages": [ids["passage"]], "repeats": repeats})
        ids["test"] = svc.bundle()["tests"][-1]["uid"]
        return ids

    def find_test(self, svc, uid):
        return next(t for t in svc.bundle()["tests"] if t["uid"] == uid)

    def run_test(self, svc, uid):
        self.post(svc, "/api/queue/add", {"test": uid})
        self.post(svc, "/api/queue/continue")
        # the runner takes the test up a moment after "continue": do not read the waiting state as the end
        wait_for(lambda: svc.runner.running is not None or self.find_test(svc, uid)["state"] != "queued", 3)
        self.assertTrue(wait_for(lambda: self.find_test(svc, uid)["state"] in ("done", "failed", "paused", "queued")
                                 and svc.runner.running is None), "test did not settle")


class BuilderTests(unittest.TestCase):
    def test_user_text(self):
        split = {"source": [["A one.", "A two."], ["B one."]]}
        system, user, sha = builder.build("SYS", {"sentences": ["p2.s1", "p1.s1", "p1.s2"]}, split)
        self.assertEqual((system, user), ("SYS", "A one. A two.\n\nB one."))
        self.assertEqual(len(sha), 64)

    def test_unknown_id_and_builder(self):
        with self.assertRaises(ValueError):
            builder.build("S", {"sentences": ["p9.s1"]}, {"source": [["x."]]})
        with self.assertRaises(builder.UnknownBuilder):
            builder.get_builder("e0-builder@99")


class LoopTests(Base):
    def test_full_loop_restart_marks(self):
        svc = self.service()
        self.assertTrue(svc.bundle()["status"]["paused"])
        ids = self.seed(svc, repeats=2, limits={"neurons_day": 100000})
        self.post(svc, "/api/queue/add", {"test": ids["test"]})
        time.sleep(0.3)
        self.assertEqual(self.cf.calls, [])  # paused after start: nothing runs
        self.post(svc, "/api/queue/continue")
        self.assertTrue(wait_for(lambda: self.find_test(svc, ids["test"])["state"] == "done"))
        t = self.find_test(svc, ids["test"])
        self.assertEqual([r["status"] for r in t["requests"]], ["ok", "ok"])
        self.assertEqual([r["name"] for r in t["requests"]], ["1.A.1", "1.A.2"])
        r = t["requests"][0]
        self.assertEqual((r["tokens_in"], r["neurons"], r["model_version"]), (10, 2.5, "v-ok"))
        self.assertTrue(r["reply_split"][0][0].startswith("T: The first paragraph"))
        self.assertNotIn("response_raw", r)
        self.assertEqual(t["summary"]["capacity"]["per_day"], 100000 / 2.5 * 3)
        self.assertEqual(self.cf.calls[0][2], "The first paragraph has one sentence that is long enough. "
                         "And it has a second sentence as well.\n\nThe second paragraph stands alone and is quite long too.")
        self.post(svc, "/api/mark", {"test": ids["test"], "request": r["uid"], "unit": "s", "anchor": "p1.s1",
                                      "value": "better", "vs": "reference", "comment": "nice"})
        self.post(svc, "/api/mark", {"test": ids["test"], "request": r["uid"], "unit": "s", "anchor": "p1.s1",
                                      "value": "worse"})
        self.post(svc, "/api/test/note", {"uid": ids["test"], "field": "general", "text": "a note"})
        before = svc.bundle()
        self.assertEqual([m["value"] for m in self.find_test(svc, ids["test"])["marks"]], ["worse"])
        svc.finalize()

        again = self.service()
        after = again.bundle()
        self.assertTrue(after["status"]["paused"])
        self.assertEqual(after["queue"], [])
        for key in ("texts", "passages", "prompts", "models", "tests", "compare"):
            self.assertEqual(after[key], before[key], key)
        self.assertEqual(self.find_test(again, ids["test"])["notes"], {"general": "a note"})
        self.assertEqual(after["problems"], [])

    def test_lost_request_runs_again_as_new(self):
        svc = self.service()
        ids = self.seed(svc)
        paths = Paths(self.home)
        item = e0tests.pending(paths, ids["test"])[0]
        e0tests.begin(paths, hostlookup.all_hosts(), ids["test"], item)  # "sent", then the process is killed
        svc.finalize()
        self.assertEqual(self.cf.calls, [])

        again = self.service()
        t = self.find_test(again, ids["test"])
        self.assertEqual([r["status"] for r in t["requests"]], ["lost"])
        self.run_test(again, ids["test"])
        t = self.find_test(again, ids["test"])
        self.assertEqual([r["status"] for r in t["requests"]], ["lost", "ok"])
        self.assertEqual(t["state"], "done")
        self.assertEqual(len(self.cf.calls), 1)

    def test_idle_exit_rules_with_a_fake_clock(self):
        clock = Clock()
        svc = Service(self.home, clock=clock)
        paths = svc.paths
        ids = self.seed(svc)
        records.queue_add(paths, ids["test"])
        svc.runner.paused = False
        clock.t += 10000                      # no page for hours, queue busy, not paused
        self.assertFalse(svc.should_exit())
        svc.runner.running = {"test": ids["test"], "request": "x"}
        svc.runner.paused = True
        self.assertFalse(svc.should_exit())   # a request is running
        svc.runner.running = None
        self.assertTrue(svc.should_exit())    # paused, nothing running, no ping for > 180 s
        svc.life.ping()
        self.assertFalse(svc.should_exit())   # the page just pinged
        clock.t += 181
        svc.runner.paused = False
        self.assertFalse(svc.should_exit())
        records.queue_remove(paths, ids["test"])
        self.assertTrue(svc.should_exit())    # queue empty

    def test_stop_modes(self):
        clock = Clock()
        svc = self.service(clock=clock)
        self.post(svc, "/api/stop", {"mode": "pause_stop"})   # idle: exits at once
        self.assertTrue(svc.should_exit())

        svc2 = Service(self.tmp / "other", clock=clock)
        ids = self.seed(svc2)
        records.queue_add(svc2.paths, ids["test"])
        svc2.runner.paused = False
        svc2.runner.running = {"test": ids["test"], "request": "x"}
        self.post(svc2, "/api/stop", {"mode": "pause_stop"})
        self.assertTrue(svc2.runner.paused)
        self.assertFalse(svc2.should_exit())
        svc2.runner.running = None
        self.assertTrue(svc2.should_exit())

        svc3 = Service(self.tmp / "third", clock=clock)
        ids = self.seed(svc3)
        records.queue_add(svc3.paths, ids["test"])
        svc3.runner.paused = False
        svc3.runner.running = {"test": ids["test"], "request": "x"}
        self.post(svc3, "/api/stop", {"mode": "background"})
        self.assertEqual(svc3.life.stop_mode, "background")
        self.assertFalse(svc3.should_exit())
        svc3.runner.running = None
        self.assertFalse(svc3.should_exit())        # queue still has the test and is not paused
        records.queue_remove(svc3.paths, ids["test"])
        self.assertTrue(svc3.should_exit())

    def test_busy_stop_pause_waits_for_the_request(self):
        svc = self.service()
        ids = self.seed(svc, model="slow", repeats=3)
        self.post(svc, "/api/queue/add", {"test": ids["test"]})
        self.post(svc, "/api/queue/continue")
        self.assertTrue(wait_for(lambda: svc.runner.running is not None))
        self.post(svc, "/api/stop", {"mode": "pause_stop"})
        self.assertEqual(svc.life.stop_mode, "pause_stop")
        self.assertTrue(wait_for(svc.should_exit))
        t = self.find_test(svc, ids["test"])
        self.assertLess(len([r for r in t["requests"] if r["status"] == "ok"]), 3)
        self.assertEqual(t["state"], "paused")


class RunnerRuleTests(Base):
    def test_throttled_pauses_every_google_test_only(self):
        clock = Clock()
        svc = self.service(clock=clock)
        a = self.seed(svc, model="g1", host="google")
        c = self.seed(svc, model="g2", host="google")
        b = self.seed(svc, model="ok", host="cloudflare")
        self.g.throttle_once = True
        for ids in (a, c, b):
            self.post(svc, "/api/queue/add", {"test": ids["test"]})
        self.post(svc, "/api/queue/continue")
        self.assertTrue(wait_for(lambda: self.find_test(svc, b["test"])["state"] == "done"))
        self.assertEqual(self.g.calls, ["g1"])                      # C never started, A was throttled
        self.assertEqual(self.find_test(svc, c["test"])["requests"], [])
        self.assertEqual([r["status"] for r in self.find_test(svc, a["test"])["requests"]], ["lost"])
        self.assertEqual(self.find_test(svc, a["test"])["state"], "queued")
        st = svc.bundle()["status"]
        self.assertFalse(st["paused"])
        self.assertGreater(st["google_pause_s"], 0)
        self.assertTrue(any(j["event"] == "throttled" for j in svc.bundle()["journal"]))
        clock.t += 601
        self.assertTrue(wait_for(lambda: self.find_test(svc, a["test"])["state"] == "done"
                                 and self.find_test(svc, c["test"])["state"] == "done"))

    def test_unavailable_retries_then_error_and_test_goes_on(self):
        svc = self.service()
        ids = self.seed(svc, model="unav")
        self.run_test(svc, ids["test"])
        t = self.find_test(svc, ids["test"])
        self.assertEqual(self.sleeps, [10, 30, 60])
        self.assertEqual([(r["status"], r["retries"]) for r in t["requests"]], [("error", 3)])
        self.assertEqual(t["state"], "done")

    def test_bad_request_fails_the_test(self):
        svc = self.service()
        ids = self.seed(svc, model="bad")
        self.run_test(svc, ids["test"])
        t = self.find_test(svc, ids["test"])
        self.assertEqual((t["state"], t["requests"][0]["status"]), ("failed", "error"))
        self.assertEqual(svc.bundle()["queue"], [])

    def test_day_limit_pauses_the_queue(self):
        svc = self.service()
        ids = self.seed(svc, model="dayl")
        self.run_test(svc, ids["test"])
        st = svc.bundle()["status"]
        self.assertTrue(st["paused"])
        self.assertIn("daily limit", st["paused_reason"])
        self.assertEqual(svc.bundle()["queue"], [ids["test"]])

    def test_rerun_cut_doubles_tokens_and_replaces(self):
        svc = self.service()
        ids = self.seed(svc, model="cut", repeats=2, settings={"max_tokens": 100})
        self.run_test(svc, ids["test"])
        t = self.find_test(svc, ids["test"])
        self.assertEqual([r["status"] for r in t["requests"]], ["cut", "cut"])
        self.assertEqual(t["summary"]["capacity"]["cut"], 2)
        self.assertIsNone(t["summary"]["capacity"]["per_day"])
        self.post(svc, "/api/test/rerun_cut", {"uid": ids["test"]})
        self.post(svc, "/api/queue/continue")
        self.assertTrue(wait_for(lambda: self.find_test(svc, ids["test"])["state"] == "done"
                                 and svc.runner.running is None))
        t = self.find_test(svc, ids["test"])
        old, new = t["requests"][:2], t["requests"][2:]
        self.assertEqual([r["status"] for r in new], ["ok", "ok"])
        self.assertEqual([r["replaces"] for r in new], [r["uid"] for r in old])
        self.assertEqual([r["settings_sent"]["max_tokens"] for r in new], [200, 200])
        self.assertTrue(all(r["replaced"] for r in old))
        self.assertEqual(t["summary"]["capacity"]["cut"], 0)

    def test_rerun_cut_is_capped_and_refuses_unknown_builder(self):
        svc = self.service()
        ids = self.seed(svc, model="cut", settings={"max_tokens": 150})
        self.run_test(svc, ids["test"])
        self.assertEqual(self.find_test(svc, ids["test"])["requests"][0]["status"], "cut")
        paths = svc.paths
        hosts = hostlookup.all_hosts()
        self.assertEqual(e0tests.rerun_cut(paths, hosts, ids["test"], 5000).__len__(), 1)
        self.assertEqual(self.find_test(svc, ids["test"])["rerun_cut"], {self.find_test(svc, ids["test"])["requests"][0]["uid"]: 400})
        # an unknown builder on a cut request is refused
        svc2 = self.service()
        ids2 = self.seed(svc2, model="cut", settings={"max_tokens": 100})
        self.run_test(svc2, ids2["test"])
        req = self.find_test(svc2, ids2["test"])["requests"][0]
        records.set_line(svc2.paths.requests_file(ids2["test"]), req["uid"], {"builder": "old@0"})
        code, out = self.post(svc2, "/api/test/rerun_cut", {"uid": ids2["test"]}, ok=False)
        self.assertEqual(code, 400)
        self.assertIn("unknown request builder", out["error"])


class ArmsTests(Base):
    def add_model(self, svc, host, model, limits=None):
        self.post(svc, "/api/model", {"host": host, "model": model, "name": model, "limits": limits or {}})
        return svc.bundle()["models"][-1]["uid"]

    def seed_arms(self, svc, arms, repeats=1):
        ids = self.seed(svc, model="ok", limits={"neurons_day": 25000})
        models = [self.add_model(svc, h, m, lim) for h, m, lim, _s in arms]
        body = {"arms": [{"model": u, "settings": a[3]} for u, a in zip(models, arms)],
                "prompt": ids["prompt"], "passages": [ids["passage"]], "repeats": repeats}
        self.post(svc, "/api/test", body)
        ids["models"] = models
        ids["arms_test"] = svc.bundle()["tests"][-1]["uid"]
        return ids

    def test_two_arms_run_on_two_hosts(self):
        svc = self.service()
        ids = self.seed_arms(svc, [("cloudflare", "ok", {"neurons_day": 25000}, {"temperature": 0.3}),
                                   ("google", "g1", {"rpd": 100}, {})], repeats=2)
        t = self.find_test(svc, ids["arms_test"])
        self.assertEqual([a["model"] for a in t["arms"]], ids["models"])
        self.assertEqual(t["arms"][0]["settings"], {"temperature": 0.3, "max_tokens": 100})
        self.assertEqual(t["arms"][1]["settings"], {"temperature": 1.0, "max_output_tokens": 100})
        self.assertNotIn("model", t)
        self.run_test(svc, ids["arms_test"])
        t = self.find_test(svc, ids["arms_test"])
        self.assertEqual(t["state"], "done")
        # the two models run at once (one lane each), so their requests interleave
        self.assertEqual(sorted((r["name"], r["arm"], r["host"]) for r in t["requests"]),
                         [("2.m1.A.1", 0, "cloudflare"), ("2.m1.A.2", 0, "cloudflare"),
                          ("2.m2.A.1", 1, "google"), ("2.m2.A.2", 1, "google")])
        self.assertEqual(self.g.calls, ["g1", "g1"])
        self.assertEqual(self.cf.calls[-1][1]["temperature"], 0.3)
        a0, a1 = t["arm_summaries"]
        self.assertEqual((a0["requests"]["ok"], a1["requests"]["ok"], t["summary"]["requests"]["ok"]), (2, 2, 4))
        self.assertEqual(a0["capacity"]["kind"], "neurons_day")
        self.assertEqual(a0["capacity"]["per_day"], 25000 / 2.5 * 3)
        self.assertEqual(a1["capacity"]["kind"], "requests_day")
        self.assertEqual(a1["capacity"]["per_day"], 100 * 3)
        self.assertIsNone(t["summary"]["capacity"]["per_day"])

    def test_arm_marks_are_counted_per_arm(self):
        svc = self.service()
        ids = self.seed_arms(svc, [("cloudflare", "ok", {}, {}), ("cloudflare", "ok", {}, {})])
        self.run_test(svc, ids["arms_test"])
        t = self.find_test(svc, ids["arms_test"])
        second = t["requests"][1]
        self.post(svc, "/api/mark", {"test": ids["arms_test"], "request": second["uid"], "unit": "p",
                                     "anchor": "p1", "value": "better"})
        t = self.find_test(svc, ids["arms_test"])
        self.assertEqual([s["marks"]["better"] for s in t["arm_summaries"]], [0, 1])
        self.assertEqual(t["summary"]["marks"]["better"], 1)
        by_model = svc.bundle()["compare"]["by_model"]
        self.assertEqual(by_model[ids["models"][1]]["better"], 1)

    def test_old_one_model_line_loads_and_runs(self):
        svc = self.service()
        ids = self.seed(svc)
        old = records.add_line(svc.paths.tests_file, {"name": "7", "model": ids["model"],
                                                      "settings": {"max_tokens": 77}, "prompt": ids["prompt"],
                                                      "passages": [ids["passage"]], "repeats": 1,
                                                      "state": "new", "notes": {}})["uid"]
        before = svc.paths.tests_file.read_text(encoding="utf-8").splitlines()
        t = self.find_test(svc, old)
        self.assertEqual(t["arms"], [{"model": ids["model"], "settings": {"max_tokens": 77}}])
        self.run_test(svc, old)
        t = self.find_test(svc, old)
        self.assertEqual(t["state"], "done")
        self.assertEqual([(r["name"], r["arm"]) for r in t["requests"]], [("7.A.1", 0)])
        self.assertEqual(t["requests"][0]["settings_sent"], {"max_tokens": 77})
        self.assertEqual(len(t["arm_summaries"]), 1)
        self.assertEqual(svc.paths.tests_file.read_text(encoding="utf-8").splitlines()[:len(before)], before)

    def test_request_line_without_arm_reads_as_arm_zero(self):
        svc = self.service()
        ids = self.seed(svc)
        self.run_test(svc, ids["test"])
        path = svc.paths.requests_file(ids["test"])
        lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
        for line in lines:
            line.pop("arm", None)
        path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
        t = self.find_test(svc, ids["test"])
        self.assertEqual([r["arm"] for r in t["requests"]], [0])
        self.assertEqual(t["arm_summaries"][0]["requests"]["ok"], 1)

    def test_create_validates_arms(self):
        svc = self.service()
        ids = self.seed(svc)
        base_body = {"prompt": ids["prompt"], "passages": [ids["passage"]]}
        for arms in ([], [{"model": "nope"}], [{"model": ids["model"]}] * 9):
            code, out = self.post(svc, "/api/test", dict(base_body, arms=arms), ok=False)
            self.assertEqual(code, 400, arms)
        self.post(svc, "/api/test", dict(base_body, arms=[{"model": ids["model"]}] * 8))
        self.assertEqual(len(svc.bundle()["tests"][-1]["arms"]), 8)

    def test_passage_edit_and_delete_refused_when_used(self):
        svc = self.service()
        ids = self.seed(svc)
        for path, body in (("/api/passage/edit", {"uid": ids["passage"], "title": "new"}),
                           ("/api/passage/delete", {"uid": ids["passage"]})):
            code, out = self.post(svc, path, body, ok=False)
            self.assertEqual((code, out), (409, {"error": "used in a test"}))
        # a deleted test no longer holds the passage
        self.post(svc, "/api/test/delete", {"uid": ids["test"]})
        self.post(svc, "/api/passage/edit", {"uid": ids["passage"], "title": "new", "sentences": ["p2.s1", "p1.s1"]})
        p = next(x for x in svc.bundle()["passages"] if x["uid"] == ids["passage"])
        self.assertEqual((p["title"], p["sentences"]), ("new", ["p1.s1", "p2.s1"]))
        code, out = self.post(svc, "/api/passage/edit", {"uid": ids["passage"], "sentences": ["p9.s1"]}, ok=False)
        self.assertEqual(code, 400)
        code, out = self.post(svc, "/api/passage/edit", {"uid": ids["passage"]}, ok=False)
        self.assertEqual(code, 400)
        self.post(svc, "/api/passage/delete", {"uid": ids["passage"]})
        self.assertEqual([x for x in svc.bundle()["passages"] if x["uid"] == ids["passage"]], [])

    def test_delete_reason_is_optional_for_tests(self):
        svc = self.service()
        ids = self.seed(svc)
        self.post(svc, "/api/test/delete", {"uid": ids["test"], "reason": ""})
        self.assertEqual(svc.bundle()["tests"], [])

    def test_undo_of_a_test_delete(self):
        svc = self.service()
        ids = self.seed(svc)
        self.post(svc, "/api/test/delete", {"uid": ids["test"], "reason": "oops"})
        self.assertEqual(svc.bundle()["tests"], [])
        self.post(svc, "/api/test/undelete", {"uid": ids["test"], "queued": False})
        back = [t for t in svc.bundle()["tests"] if t["uid"] == ids["test"]]
        self.assertEqual(len(back), 1)
        self.assertNotIn("reason", back[0])
        code, _ = self.post(svc, "/api/test/undelete", {"uid": ids["test"]}, ok=False)
        self.assertEqual(code, 400)

    def test_undo_of_a_passage_delete(self):
        svc = self.service()
        ids = self.seed(svc)
        self.post(svc, "/api/test/delete", {"uid": ids["test"]})
        self.post(svc, "/api/passage/delete", {"uid": ids["passage"]})
        self.post(svc, "/api/passage/undelete", {"uid": ids["passage"]})
        self.assertEqual(len([x for x in svc.bundle()["passages"] if x["uid"] == ids["passage"]]), 1)

    def test_rerun_cut_keeps_each_arms_settings(self):
        svc = self.service()
        ids = self.seed_arms(svc, [("cloudflare", "cut", {}, {"max_tokens": 50, "temperature": 0.3}),
                                   ("cloudflare", "cut", {}, {"max_tokens": 80, "temperature": 0.9})])
        self.run_test(svc, ids["arms_test"])
        t = self.find_test(svc, ids["arms_test"])
        self.assertEqual([r["status"] for r in t["requests"]], ["cut", "cut"])
        self.post(svc, "/api/test/rerun_cut", {"uid": ids["arms_test"]})
        self.post(svc, "/api/queue/continue")
        self.assertTrue(wait_for(lambda: self.find_test(svc, ids["arms_test"])["state"] == "done"
                                 and svc.runner.running is None))
        t = self.find_test(svc, ids["arms_test"])
        new = t["requests"][2:]
        self.assertEqual([(r["name"], r["arm"]) for r in new], [("2.m1.A.1", 0), ("2.m2.A.1", 1)])
        self.assertEqual([(r["settings_sent"]["max_tokens"], r["settings_sent"]["temperature"]) for r in new],
                         [(100, 0.3), (160, 0.9)])
        self.assertEqual([r["replaces"] for r in new], [r["uid"] for r in t["requests"][:2]])

    def test_models_of_one_test_do_not_wait_for_each_other(self):
        svc = self.service()
        ids = self.seed_arms(svc, [("cloudflare", "slow", {}, {}), ("google", "g1", {}, {})], repeats=3)
        self.post(svc, "/api/queue/add", {"test": ids["arms_test"]})
        self.post(svc, "/api/queue/continue")
        # the slow model takes 0.5 s a request; the fast one is done long before it
        self.assertTrue(wait_for(lambda: len(self.g.calls) == 3))
        self.assertLessEqual(len(self.cf.calls), 2)
        self.assertTrue(wait_for(lambda: self.find_test(svc, ids["arms_test"])["state"] == "done"))
        self.assertEqual(len(self.cf.calls), 3)

    def test_google_pause_does_not_hold_the_other_arm(self):
        clock = Clock()
        svc = self.service(clock=clock)
        ids = self.seed_arms(svc, [("google", "g1", {}, {}), ("cloudflare", "ok", {}, {})])
        self.g.throttle_once = True
        self.post(svc, "/api/queue/add", {"test": ids["arms_test"]})
        self.post(svc, "/api/queue/continue")
        self.assertTrue(wait_for(lambda: len(self.cf.calls) == 1))
        # the lanes run at once: the test settles as "queued" once the Google lane has given back its request
        self.assertTrue(wait_for(lambda: self.find_test(svc, ids["arms_test"])["state"] == "queued"))
        self.assertEqual(len(self.cf.calls), 1)
        clock.t += 601
        self.assertTrue(wait_for(lambda: self.find_test(svc, ids["arms_test"])["state"] == "done"))
        self.assertEqual(self.g.calls, ["g1", "g1"])


def push_possible():
    """True when this machine lets git push into a scratch bare repository (some setups switch pushing off)."""
    d = Path(tempfile.mkdtemp())
    try:
        env = dict(os.environ)
        run = lambda *a, cwd=None: subprocess.run(["git"] + list(a), cwd=cwd, capture_output=True, env=env)
        if run("init", "--bare", str(d / "r.git")).returncode:
            return False
        run("init", str(d / "w"))
        (d / "w" / "f").write_text("x")
        run("add", "f", cwd=d / "w")
        run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "m", cwd=d / "w")
        run("remote", "add", "origin", str(d / "r.git"), cwd=d / "w")
        return run("push", "origin", "HEAD", cwd=d / "w").returncode == 0
    finally:
        shutil.rmtree(d, True)


PUSH_POSSIBLE = push_possible()


class GitTests(Base):
    def git(self, *args, cwd=None):
        res = subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def config(self, remote):
        (self.home / "private").mkdir(parents=True, exist_ok=True)
        (self.home / "private" / "config.json").write_text(json.dumps({"remote": str(remote)}), encoding="utf-8")

    def gitsync(self):
        from evaluation.core.server.gitsync import GitSync
        problems = []
        cfg = json.loads((self.home / "private" / "config.json").read_text(encoding="utf-8"))
        sync = GitSync(Paths(self.home), lambda: cfg, lambda event, detail: problems.append(event))
        return sync, problems

    def test_pull_from_an_empty_remote_is_no_problem(self):
        bare = self.tmp / "empty.git"
        self.git("init", "--bare", str(bare))
        self.config(bare)
        sync, problems = self.gitsync()
        sync.setup()
        self.assertTrue(sync.pull())
        self.assertEqual(problems, [])

    def test_a_fresh_private_folder_takes_the_remote_history(self):
        other = self.tmp / "other"  # the private/ of another computer (a plain repo serves as the remote)
        other.mkdir()
        self.git("init", "-q", "-b", "main", cwd=other)
        (other / ".gitattributes").write_text("* text eol=lf\n", encoding="utf-8")
        (other / "prompts.jsonl").write_text('{"v":1}\n', encoding="utf-8")
        self.git("add", ".gitattributes", "prompts.jsonl", cwd=other)
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "1 changes", cwd=other)
        self.config(other)
        sync, problems = self.gitsync()
        sync.setup()
        self.assertTrue(sync.pull(), problems)
        private = self.home / "private"
        self.assertEqual((private / "prompts.jsonl").read_text(encoding="utf-8"), '{"v":1}\n')
        self.assertIn("origin/main", self.git("rev-parse", "--abbrev-ref", "@{u}", cwd=private))
        (other / "models.jsonl").write_text('{"v":1}\n', encoding="utf-8")
        self.git("add", "models.jsonl", cwd=other)
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "2 changes", cwd=other)
        self.assertTrue(sync.pull(), problems)  # the next start fast-forwards
        self.assertTrue((private / "models.jsonl").exists())
        self.assertEqual(problems, [])

    @unittest.skipUnless(PUSH_POSSIBLE, "git cannot push into a scratch repository here")
    def test_commit_and_push_into_a_bare_repo(self):
        bare = self.tmp / "remote.git"
        self.git("init", "--bare", str(bare))
        self.config(bare)
        self.set_env("EVALHUB_NO_PUSH", None)
        svc = self.service()
        ids = self.seed(svc)
        self.run_test(svc, ids["test"])
        self.assertTrue(wait_for(lambda: "changes" in self.git("--git-dir", str(bare), "log", "--format=%s", "--all")))
        self.assertEqual(svc.bundle()["status"]["not_pushed"], 0)
        private = self.home / "private"
        self.assertEqual((private / ".gitattributes").read_text(), "* text eol=lf\n")
        self.assertNotIn("lock.json", self.git("ls-files", cwd=private))
        self.assertIn("tests.jsonl", self.git("ls-files", cwd=private))

    def test_push_to_a_missing_remote_then_after_it_exists(self):
        remote = self.tmp / "later.git"
        self.config(remote)
        self.set_env("EVALHUB_NO_PUSH", None)
        svc = self.service()
        ids = self.seed(svc)
        self.run_test(svc, ids["test"])
        self.assertTrue(wait_for(lambda: svc.bundle()["status"]["not_pushed"] > 0))
        st = svc.bundle()["status"]
        self.assertTrue(any(p.startswith("push_failed") for p in st["problems"]))
        if not PUSH_POSSIBLE:
            self.skipTest("git cannot push into a scratch repository here (the missing-remote half passed)")
        self.git("init", "--bare", str(remote))
        svc.run_sync()
        st = svc.bundle()["status"]
        self.assertEqual(st["not_pushed"], 0)
        self.assertFalse(any(p.startswith("push_failed") for p in st["problems"]))
        self.assertIn("changes", self.git("--git-dir", str(remote), "log", "--format=%s", "--all"))

    def test_no_push_env_blocks_push(self):
        bare = self.tmp / "remote.git"
        self.git("init", "--bare", str(bare))
        self.config(bare)
        svc = self.service()
        ids = self.seed(svc)
        self.run_test(svc, ids["test"])
        self.assertTrue(wait_for(lambda: svc.bundle()["status"]["not_pushed"] > 0))
        self.assertEqual(self.git("--git-dir", str(bare), "log", "--all", "--format=%s").strip(), "")


class ExportTests(Base):
    def test_export_after_a_finished_test(self):
        svc = self.service()
        ids = self.seed(svc)
        self.assertFalse((self.home / "data").exists())
        self.run_test(svc, ids["test"])
        self.assertTrue(wait_for(lambda: (self.home / "data" / "models.jsonl").exists()))
        self.assertTrue((self.home / "data" / "experiments" / "e0" / "tests.jsonl").exists())

    def test_leak_is_reported_not_fatal(self):
        svc = self.service()
        self.post(svc, "/api/text", {"name": "secret", "source": SOURCE, "reference": REFERENCE})  # private
        self.post(svc, "/api/prompt", {"text": "Translate: The second paragraph stands alone and is quite long too."})
        self.assertFalse(svc.run_export())
        self.assertTrue(any(p.startswith("export_leak") for p in svc.bundle()["status"]["problems"]))
        self.assertFalse((self.home / "data").exists())


class SummaryTests(unittest.TestCase):
    def req(self, passage, neurons=None, status="ok", finish="stop", ti=0, to=0, tr=0, ms=100):
        return {"passage": passage, "status": status, "finish": finish, "neurons": neurons,
                "tokens_in": ti, "tokens_out": to, "tokens_reasoning": tr, "ms": ms}

    def test_cloudflare_capacity(self):
        passages = {"a": {"sentences": ["1"] * 4}}
        reqs = [self.req("a", 10), self.req("a", 30), self.req("a", 99, status="cut", finish="length")]
        model = {"host": "cloudflare", "limits": {"neurons_day": 10000}}
        cap = summary.capacity(reqs, passages, model)
        self.assertEqual((cap["per_day"], cap["cut"], cap["counted"]), (2000, 1, 2))
        self.assertTrue(cap["drop"])
        self.assertIn("4000", cap["drop_reason"])
        model["limits"]["neurons_day"] = 100000
        cap = summary.capacity(reqs, passages, model)
        self.assertEqual(cap["per_day"], 20000)
        self.assertFalse(cap["drop"])
        self.assertEqual(summary.capacity(reqs, passages, {"host": "cloudflare", "limits": {}})["reason"],
                         "no limit typed")

    def test_google_capacity_takes_the_smaller(self):
        passages = {"a": {"sentences": ["1"] * 10}}
        reqs = [self.req("a", ti=60, to=30, tr=10)]
        cap = summary.capacity(reqs, passages, {"host": "google", "limits": {"rpd": 1000, "tpd": 50000}})
        self.assertEqual(cap["per_day"], 5000)        # tpd: 50000 / 100 * 10 < rpd: 1000 * 10
        cap = summary.capacity(reqs, passages, {"host": "google", "limits": {"rpd": 100}})
        self.assertEqual(cap["per_day"], 1000)
        self.assertTrue(cap["drop"])
        cap = summary.capacity(reqs, passages, {"host": "google", "limits": {}})
        self.assertEqual((cap["per_day"], cap["reason"], cap["drop"]), (None, "no limit typed", False))

    def test_test_summary_and_marks(self):
        reqs = [self.req("a", 10, ms=100), self.req("a", 30, ms=300)]
        marks = [{"value": "better", "vs": "reference"}, {"value": "worse", "vs": "reference"},
                 {"value": "better", "vs": "T2"}]
        s = summary.test_summary(reqs, marks, {"a": {"sentences": ["1"]}}, {"host": "cloudflare", "limits": {}})
        self.assertEqual((s["ms"]["avg"], s["ms"]["min"], s["ms"]["max"]), (200, 100, 300))
        self.assertEqual(s["marks"], {"better": 2, "worse": 1, "none": 0})
        self.assertEqual(s["marks_by_vs"]["T2"]["better"], 1)
        by_model = summary.marks_by_key([{"model": "m", "marks": marks}, {"model": "n", "marks": marks[:1]}], "model")
        self.assertEqual(by_model["m"]["better"], 2)
        self.assertEqual(by_model["n"]["better"], 1)


class ReadonlyBundleTests(Base):
    def test_data_root_reads_without_queue_and_status(self):
        svc = self.service()
        ids = self.seed(svc)
        self.run_test(svc, ids["test"])
        self.assertTrue(wait_for(lambda: (self.home / "data" / "models.jsonl").exists()))
        b = bundle_mod.bundle(Paths(self.home), readonly=True)
        self.assertTrue(b["readonly"])
        self.assertNotIn("queue", b)
        self.assertNotIn("status", b)
        self.assertEqual(len(b["tests"]), 1)
        self.assertEqual(b["tests"][0]["requests"][0]["status"], "ok")
        self.assertEqual(b["texts"][0]["versions"]["1"]["source"][0].split(".")[0], "The first paragraph has one sentence that is long enough")


class HttpTests(Base):
    def test_http_roundtrip_and_launcher_probe(self):
        app = App(home=self.home, open_browser=False, tick_s=0.2)
        self.addCleanup(app.stop)
        app.start()
        self.assertEqual(find_running(Paths(self.home)), app.url)
        with urllib.request.urlopen(app.url, timeout=5) as r:
            self.assertIn("EvalHub", r.read().decode("utf-8"))
        req = urllib.request.Request(app.url + "api/prompt", data=json.dumps({"text": "Hello"}).encode(),
                                     method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            self.assertEqual(json.loads(r.read())["prompts"][0]["name"], "P1")
        bad = urllib.request.Request(app.url + "api/prompt", data=b"{}", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(bad, timeout=5)
        self.addCleanup(cm.exception.close)
        self.assertEqual(cm.exception.code, 400)
        self.assertIn("error", json.loads(cm.exception.read()))
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(app.url + "../secret", timeout=5)
        self.assertEqual(cm.exception.code, 404)
        stop = urllib.request.Request(app.url + "api/stop", data=b'{"mode":"pause_stop"}', method="POST")
        urllib.request.urlopen(stop, timeout=5).read()
        self.assertTrue(app.wait(15))
        self.assertIsNone(find_running(Paths(self.home)))

    def test_code_changed_on_disk_is_reported(self):
        from unittest import mock
        from evaluation.core.server import codever
        self.addCleanup(codever._seen.update, {"at": 0.0, "stale": False})
        codever._seen.update({"at": 0.0, "stale": False})
        with mock.patch.object(codever, "compute", return_value=codever.CODE):
            self.assertFalse(codever.stale(100.0))
        with mock.patch.object(codever, "compute", return_value="other"):
            self.assertFalse(codever.stale(101.0))  # checked at most every 5 s
            self.assertTrue(codever.stale(106.0))
        self.assertTrue(codever.stale(200.0))  # stays stale

    def test_server_with_older_code_is_replaced(self):
        from evaluation.core.server import codever
        from evaluation.core.server.app import replace_running, running_code
        app = App(home=self.home, open_browser=False, tick_s=0.2)
        self.addCleanup(app.stop)
        app.start()
        self.assertEqual(running_code(app.url), codever.CODE)
        self.assertTrue(replace_running(Paths(self.home), app.url, wait_s=15))
        self.assertIsNone(find_running(Paths(self.home)))
        # the new server takes the same port, so open tabs keep their address
        app2 = App(home=self.home, open_browser=False, tick_s=0.2, port=app.port)
        self.addCleanup(app2.stop)
        app2.start()
        self.assertEqual(app2.url, app.url)
        self.assertEqual(find_running(Paths(self.home)), app.url)

    def test_busy_port_falls_back_to_a_free_one(self):
        import socket
        s = socket.socket()
        self.addCleanup(s.close)
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        busy = s.getsockname()[1]
        app = App(home=self.home, open_browser=False, port=busy)
        self.addCleanup(app.httpd.server_close)
        self.assertNotEqual(app.port, busy)

    def test_second_server_is_refused(self):
        app = App(home=self.home, open_browser=False)
        self.addCleanup(app.stop)
        app.start()
        from evaluation.core.store import jsonl
        with self.assertRaises(jsonl.LockHeld):
            App(home=self.home, open_browser=False).run()


class ModularityTests(Base):
    def test_a_new_host_is_listed_in_the_bundle(self):
        svc = self.service()
        ids = {h["id"] for h in svc.bundle()["hosts"]}
        self.assertEqual(ids, {"cloudflare", "google"})
        self.assertTrue(wait_for(lambda: any(h["models_error"] for h in svc.bundle()["hosts"])))


if __name__ == "__main__":
    unittest.main()
