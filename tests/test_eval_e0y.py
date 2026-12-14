"""EvalHub E0y data side: test goal, request counts, Google model list and availability check,
manual sentence matching (groups), and what the export keeps of them. Hosts are fakes; no network."""

import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from evaluation.core import build as static_build
from evaluation.core.hosts import google
from evaluation.core.server import bundle as bundle_mod
from evaluation.core.store import alignments, records
from evaluation.core.store.export import export
from evaluation.core.store.paths import Paths
from evaluation.core.text.pair import pair_text
from tests.fake_api import FakeApi, FakeClock
from tests.test_eval_server import Base, FakeGoogle, wait_for, SOURCE, REFERENCE, SENTENCES

KEY = "AIzaFakeKeyNumberOne-0001"
KEYS = [KEY, "AIzaFakeKeyNumberTwo-0002"]

# paragraph 1: 4 source sentences, 5 reference sentences (cannot pair one to one)
SRC4 = "Alpha one walks here today. Bravo two sits there now. Charlie three runs far away. Delta four stops at last."
REF5 = ("Alfa raz idet syuda segodnya. Bravo dva sidit tam teper. Charli tri bezhit ochen daleko. "
        "Delta chetyre ostanavlivaetsya tut. Eho pyat zakanchivaet vse.")
GROUPS = [([1, 1], [1, 2]), ([2, 3], [3, 3]), ([4, 4], [4, 5])]   # a 1-to-2, a 2-to-1 and a 1-to-2 group


class CheckHost(FakeGoogle):
    """A Google stand-in with an availability check the test can steer."""

    def __init__(self, svc_box):
        super().__init__()
        self.box = svc_box
        self.running_at_start = None
        self.started = threading.Event()
        self.result = {"ok": True, "error": "", "results": {"gemini-a": "ok", "gemini-b": "no", "gemini-c": "gone"}}
        self.stop_seen = None

    def list_models(self, cfg):
        return [{"model": m, "name": m} for m in ("gemini-a", "gemini-b", "gemini-c", "gemini-d")]

    def check_models(self, cfg, progress=None, stop=None):
        self.running_at_start = self.box[0].runner.running
        self.started.set()
        progress(1, 2)
        self.stop_seen = stop() if stop else None
        return self.result


# ---------------------------------------------------------------- goal and counts
class GoalAndCountsTests(Base):
    def test_goal_on_create_edit_after_run_and_counts(self):
        svc = self.service()
        ids = self.seed(svc, repeats=2)
        self.post(svc, "/api/test", {"model": ids["model"], "prompt": ids["prompt"], "passages": [ids["passage"]],
                                     "goal": "  does the new prompt keep names?  "})
        tests = svc.bundle()["tests"]
        self.assertNotIn("goal", tests[0]["notes"])           # no goal given: no note
        self.assertEqual(tests[1]["notes"]["goal"], "does the new prompt keep names?")
        self.run_test(svc, ids["test"])
        self.assertEqual(self.find_test(svc, ids["test"])["state"], "done")
        self.post(svc, "/api/test/note", {"uid": ids["test"], "field": "goal", "text": "a goal set after the run"})
        t = self.find_test(svc, ids["test"])
        self.assertEqual(t["notes"]["goal"], "a goal set after the run")
        self.assertEqual(t["request_counts"], {"sent": 2, "answered": 2, "failed": 0})
        self.post(svc, "/api/test", {"model": ids["model"], "prompt": ids["prompt"], "passages": [ids["passage"]],
                                     "goal": 5}, ok=False)

    def test_request_counts_with_a_failed_request(self):
        svc = self.service()
        ids = self.seed(svc, model="bad")
        self.run_test(svc, ids["test"])
        t = self.find_test(svc, ids["test"])
        self.assertEqual([r["status"] for r in t["requests"]], ["error"])
        self.assertEqual(t["request_counts"], {"sent": 1, "answered": 0, "failed": 1})

    def test_counts_one_per_uid_and_skip_deleted_and_unstated(self):
        reqs = {"a": {"status": "ok"}, "b": {"status": "cut"}, "c": {"status": "empty"}, "d": {"status": "error"},
                "e": {"status": "lost"}, "f": {"status": "sent"}, "g": {}, "h": {"status": "ok", "deleted": True}}
        self.assertEqual(records.request_counts(reqs), {"sent": 6, "answered": 3, "failed": 2})

    def test_goal_is_dropped_by_export_of_a_private_text_and_kept_for_a_public_one(self):
        svc = self.service()
        ids = self.seed(svc)
        self.post(svc, "/api/test/note", {"uid": ids["test"], "field": "goal", "text": "the secret goal"})
        paths = Paths(self.home)
        export(paths)
        tests = (paths.data / "experiments" / "e0" / "tests.jsonl").read_text(encoding="utf-8")
        self.assertIn("the secret goal", tests)                 # both halves public
        self.post(svc, "/api/text/label", {"text": ids["text"], "half": "reference", "label": "private"})
        export(paths)
        tests = (paths.data / "experiments" / "e0" / "tests.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("the secret goal", tests)
        out = Path(self.tmp) / "site"
        static_build.build(paths, out)
        self.assertNotIn("the secret goal", (out / "bundle.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- Google list and check
class ModelListTests(unittest.TestCase):
    def test_zero_limit_in_the_real_message_shape_means_no_free_tier(self):
        # the shape Google answered on 2026-12-14 for an alias of a model without a free tier
        body = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message":
                "You exceeded your current quota.\n* Quota exceeded for metric: generativelanguage.googleapis.com/"
                "generate_content_free_tier_requests, limit: 0, model: gemini-3.1-pro, description: Generate content "
                "requests per day limit exceeded on Free Tier.\nPlease retry in 20h25m3.7s.",
                "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [
                    {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier",
                     "quotaDimensions": {"location": "global", "model": "gemini-3.1-pro"}}]}]}}
        self.assertTrue(google._model_has_zero_quota(json.dumps(body).encode(), "gemini-pro-latest"))
        used_up = json.loads(json.dumps(body))
        used_up["error"]["message"] = used_up["error"]["message"].replace("limit: 0,", "limit: 20,")
        self.assertFalse(google._model_has_zero_quota(json.dumps(used_up).encode(), "gemini-pro-latest"))

    def test_filter_and_order(self):
        names = ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash-lite", "gemma-3-4b-it", "gemma-3-27b-it",
                 "gemini-3-pro-preview", "gemini-2.5-flash-image", "gemini-flash-latest", "text-bison-001",
                 "gemini-2.5-flash-preview-05-20", "gemini-2.5-flash-lite", "veo-2.0", "imagen-4", "gemini-2.5-flash-tts",
                 "gemini-embedding-001", "gemini-live-2.5", "aqa", "gemini-robotics-er-1.5", "gemini-2.5-computer-use",
                 "lyria-2", "gemini-2.5-flash-native-audio", "gemini-pro-latest", "gemini-2.5-pro-exp-03-25",
                 "gemini-3-flash-preview", "gemini-3.8-flash", "gemini-nano-banana-3", "gemini-3.5-transcribe",
                 "deep-research-preview-04-2026", "antigravity-preview-latest", "gemini-3.1-pro-preview-customtools"]
        got = [m["model"] for m in google.order_models([{"model": n, "name": n} for n in names])]
        self.assertEqual(got, ["gemini-pro-latest", "gemini-3-pro-preview", "gemini-2.5-pro",
                               "gemini-2.5-pro-exp-03-25", "gemini-flash-latest", "gemini-3.8-flash",
                               "gemini-3-flash-preview", "gemini-2.5-flash",
                               "gemini-2.5-flash-preview-05-20", "gemini-2.5-flash-lite", "gemini-2.0-flash-lite",
                               "gemma-3-27b-it", "gemma-3-4b-it", "text-bison-001"])

    def test_control_is_the_first_flash_that_is_not_lite(self):
        self.assertEqual(google.control_model(["gemini-3-pro", "gemini-3-flash-lite", "gemini-2.5-flash", "gemma-3"]),
                         "gemini-2.5-flash")
        self.assertEqual(google.control_model(["gemma-3", "x"]), "gemma-3")
        self.assertIsNone(google.control_model([]))


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.clock = FakeClock(auto=False)
        self.settings = self.tmp / "settings.json"
        self.settings.write_text(json.dumps({"keys": KEYS}), encoding="utf-8")
        self.cfg = {"google_settings": str(self.settings), "google_pace": 60}
        self.sleeps = []
        self.host = google.GoogleHost(clock=self.clock, sleep=lambda s: (self.sleeps.append(s), self.clock.advance(s)))
        self.api = None

    def tearDown(self):
        if self.api:
            self.api.stop()

    def start(self, **kw):
        self.api = FakeApi(KEYS, clock=self.clock, **kw).start()
        patch = mock.patch.dict("os.environ", {google.ENV_BASE: self.api.base_url})
        patch.start()
        self.addCleanup(patch.stop)
        return self.api

    NAMES = ["gemini-3.5-flash", "gemini-2.5-flash", "gemini-3.1-flash-lite", "gemini-2.5-flash-image"]

    def test_all_models_ok_control_first_and_last_keys_rotate(self):
        api = self.start(model_names=self.NAMES)
        got = self.host.check_models(self.cfg)
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["results"], {"gemini-3.5-flash": "ok", "gemini-2.5-flash": "ok",
                                          "gemini-3.1-flash-lite": "ok"})
        sent = [e["model"] for e in api.log]
        self.assertEqual(sent, ["gemini-3.5-flash", "gemini-2.5-flash", "gemini-3.1-flash-lite", "gemini-3.5-flash"])
        self.assertEqual([e["key"] for e in api.log], [0, 1, 0, 1])
        self.assertEqual(api.log[0]["body"]["generationConfig"], {"maxOutputTokens": 256})
        self.assertEqual(api.log[0]["user"], "Reply with the word OK.")
        self.assertEqual(self.sleeps[:3], [1.0, 1.0, 1.0])     # pace 60 per minute

    def test_zero_quota_of_this_model_is_no_and_does_not_pause_the_pool(self):
        self.start(model_names=self.NAMES, day_limit={"gemini-3.1-flash-lite": 0})
        got = self.host.check_models(self.cfg)
        self.assertTrue(got["ok"])
        self.assertEqual(got["results"]["gemini-3.1-flash-lite"], "no")
        self.assertEqual(got["results"]["gemini-2.5-flash"], "ok")
        self.assertEqual(self.host._pools, {})                  # the check never touched the pools of `send`
        reply = self.host.send(self.cfg, "gemini-2.5-flash", {}, "SYS", "Hello there.")
        self.assertEqual(reply.finish, "stop")                  # no shut-out pause came from the check

    def test_unknown_model_is_gone(self):
        self.start(model_names=self.NAMES, unknown_models={"gemini-2.5-flash"})
        got = self.host.check_models(self.cfg)
        self.assertEqual(got["results"]["gemini-2.5-flash"], "gone")
        self.assertTrue(got["ok"])

    def test_other_429_waits_once_and_is_unknown(self):
        self.start(model_names=self.NAMES)
        real = google.http_call
        calls = []
        busy = json.dumps({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "slow down", "details": [
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "7s"}]}}).encode()

        def second_model_busy(*a, **kw):
            calls.append(1)
            if len(calls) in (3, 4):   # the list is call 1, the control call 2: model 2 is refused twice
                return 429, {}, busy
            return real(*a, **kw)

        with mock.patch.object(google, "http_call", second_model_busy):
            got = self.host.check_models(self.cfg)
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["results"]["gemini-2.5-flash"], "unknown")
        self.assertEqual(sum(self.sleeps), 3 * 1.0 + 7.0)       # three pace gaps and the 7 s retry delay, waited once

    def test_failing_control_before_or_after_discards_the_run(self):
        self.start(model_names=self.NAMES, unknown_models={"gemini-3.5-flash"})
        got = self.host.check_models(self.cfg)
        self.assertFalse(got["ok"])
        self.assertEqual(got["results"], {})
        self.assertEqual(len(self.api.log), 1)                   # stopped at once
        self.api.stop()
        self.api = None

        self.start(model_names=self.NAMES)
        real = google.http_call
        calls = []

        def last_fails(*a, **kw):
            calls.append(1)
            if len(calls) >= 5:   # the model list, then the four asks: the last one (control again) fails, also its retry
                return 500, {}, b"{}"
            return real(*a, **kw)

        with mock.patch.object(google, "http_call", last_fails):
            got = self.host.check_models(self.cfg)
        self.assertFalse(got["ok"])
        self.assertEqual(got["results"], {})
        self.assertIn("after", got["error"])

    def test_stop_ends_the_run_and_keys_never_leak_into_the_result(self):
        self.start(model_names=self.NAMES)
        stop = iter([False, True])
        got = self.host.check_models(self.cfg, stop=lambda: next(stop, True))
        self.assertFalse(got["ok"])
        self.assertEqual(got["error"], "stopped")
        for k in KEYS:
            self.assertNotIn(k, json.dumps(got))

    def test_app_busy_fails_the_run(self):
        self.start(model_names=self.NAMES)
        with mock.patch.object(google, "app_busy", lambda p: True):
            got = self.host.check_models(self.cfg)
        self.assertFalse(got["ok"])
        self.assertEqual(self.api.log, [])


# ---------------------------------------------------------------- runner job and bundle
class CheckJobTests(Base):
    def setUp(self):
        super().setUp()
        self.box = [None]
        self.ch = CheckHost(self.box)
        hosts = {"cloudflare": self.cf, "google": self.ch}
        from evaluation.core.server import hostlookup
        patch = mock.patch.object(hostlookup, "all_hosts", lambda: hosts)
        patch.start()
        self.addCleanup(patch.stop)

    def host_of(self, svc):
        return next(h for h in svc.bundle()["hosts"] if h["id"] == "google")

    def test_check_waits_for_a_running_test_then_stores_and_hides_models(self):
        svc = self.service()
        self.box[0] = svc
        svc.refresh_host_models()
        ids = self.seed(svc, model="slow")
        self.assertEqual(self.host_of(svc)["check"], {"state": "idle", "at": None, "error": None})
        self.assertTrue(all(m["avail"] is None for m in self.host_of(svc)["models"]))
        self.post(svc, "/api/queue/add", {"test": ids["test"]})
        self.post(svc, "/api/queue/continue")
        self.assertTrue(wait_for(lambda: svc.runner.running is not None, 5))
        self.post(svc, "/api/hosts/check", {"host": "google"})
        self.assertEqual(self.host_of(svc)["check"]["state"], "queued")
        self.assertTrue(self.ch.started.wait(10))
        self.assertIsNone(self.ch.running_at_start)               # the test had ended before the check began
        self.assertTrue(wait_for(lambda: self.host_of(svc)["check"]["state"] == "idle"))
        self.assertEqual(self.find_test(svc, ids["test"])["state"], "done")
        models = {m["model"]: m["avail"] for m in self.host_of(svc)["models"]}
        self.assertEqual(models, {"gemini-a": "ok", "gemini-d": None})   # b "no" and c "gone" are hidden
        self.assertIsNotNone(self.host_of(svc)["check"]["at"])
        self.assertIsNone(self.host_of(svc)["check"]["error"])
        cf = next(h for h in svc.bundle()["hosts"] if h["id"] == "cloudflare")
        self.assertNotIn("check", cf)

    def test_failed_run_keeps_the_old_result_and_shows_its_error(self):
        svc = self.service()
        self.box[0] = svc
        svc.refresh_host_models()
        paths = Paths(self.home)
        records.add_model_check(paths, "google", {"gemini-a": "ok", "gemini-b": "no"}, True)
        records.add_model_check(paths, "google", {}, False, "control model gemini-a answered 'no' before the check")
        h = self.host_of(svc)
        self.assertEqual({m["model"] for m in h["models"]}, {"gemini-a", "gemini-c", "gemini-d"})
        self.assertEqual(h["check"]["error"], "control model gemini-a answered 'no' before the check")
        self.assertIsNotNone(h["check"]["at"])
        records.add_model_check(paths, "google", {"gemini-a": "unknown"}, True)
        h = self.host_of(svc)
        self.assertIsNone(h["check"]["error"])
        self.assertEqual({m["model"]: m["avail"] for m in h["models"]}["gemini-a"], "unknown")
        self.assertTrue(svc.bundle()["status"])
        ro = bundle_mod.bundle(paths, readonly=True, hosts=None)
        self.assertTrue(all("check" not in x for x in ro["hosts"]))

    def test_unknown_host_is_refused(self):
        svc = self.service()
        code, out = self.post(svc, "/api/hosts/check", {"host": "cloudflare"}, ok=False)
        self.assertEqual(code, 400)


# ---------------------------------------------------------------- pairing with groups
class PairGroupsTests(unittest.TestCase):
    def test_complete_groups_pair_the_paragraph(self):
        src = [["S1.", "S2.", "S3.", "S4."]]
        ref = [["R1.", "R2.", "R3.", "R4.", "R5."]]
        self.assertEqual(pair_text(src, ref)[0]["pairs"], "whole")
        manual = {1: [{"uid": "a", "src": [1, 1], "ref": [1, 2]}, {"uid": "b", "src": [2, 3], "ref": [3, 3]},
                      {"uid": "c", "src": [4, 4], "ref": [4, 5]}]}
        out = pair_text(src, ref, manual)[0]["pairs"]
        self.assertEqual(len(out), 3)
        self.assertEqual(out[0], {"id": "p1.s1", "ids": ["p1.s1"], "source": "S1.", "reference": "R1. R2."})
        self.assertEqual(out[1], {"id": "p1.s2", "ids": ["p1.s2", "p1.s3"], "source": "S2. S3.", "reference": "R3."})
        self.assertEqual(out[2]["ids"], ["p1.s4"])
        self.assertEqual(sum(len(p["ids"]) for p in out), 4)

    def test_incomplete_groups_stay_whole(self):
        src, ref = [["S1.", "S2.", "S3.", "S4."]], [["R1.", "R2.", "R3.", "R4.", "R5."]]
        manual = {1: [{"uid": "a", "src": [1, 1], "ref": [1, 2]}]}
        self.assertEqual(pair_text(src, ref, manual)[0]["pairs"], "whole")

    def test_one_to_one_paragraph_is_unchanged_and_has_ids(self):
        out = pair_text([["A.", "B."]], [["a.", "b."]])[0]["pairs"]
        self.assertEqual([p["ids"] for p in out], [["p1.s1"], ["p1.s2"]])


# ---------------------------------------------------------------- the align routes
class AlignRouteTests(Base):
    def make(self, svc, label="public"):
        self.post(svc, "/api/text", {"name": "G", "source": SRC4, "reference": REF5,
                                     "label_source": label, "label_reference": label})
        text = svc.bundle()["texts"][-1]
        self.assertEqual(text["versions"]["1"]["pairs"][0]["pairs"], "whole", text["versions"]["1"]["split"])
        return text["uid"]

    def align(self, svc, text, src, ref, p=1, ok=True):
        return self.post(svc, "/api/align", {"text": text, "version": 1, "p": p, "src": src, "ref": ref}, ok=ok)

    def groups_of(self, svc, text):
        tx = next(t for t in svc.bundle()["texts"] if t["uid"] == text)
        return tx["align"].get("1", {}).get("1", [])

    def test_complete_a_paragraph_by_groups(self):
        svc = self.service()
        text = self.make(svc)
        for src, ref in GROUPS[:2]:
            self.align(svc, text, src, ref)
        tx = next(t for t in svc.bundle()["texts"] if t["uid"] == text)
        self.assertEqual(tx["versions"]["1"]["pairs"][0]["pairs"], "whole")        # still incomplete
        self.align(svc, text, *GROUPS[2])
        tx = next(t for t in svc.bundle()["texts"] if t["uid"] == text)
        pairs = tx["versions"]["1"]["pairs"][0]["pairs"]
        self.assertEqual([p["ids"] for p in pairs], [["p1.s1"], ["p1.s2", "p1.s3"], ["p1.s4"]])
        self.assertEqual([g["src"] for g in tx["align"]["1"]["1"]], [[1, 1], [2, 3], [4, 4]])
        self.assertEqual(svc.bundle()["problems"], [])

    def test_refused_groups(self):
        svc = self.service()
        text = self.make(svc)
        self.align(svc, text, [2, 3], [3, 3])
        cases = [([3, 4], [4, 4], "overlap on the source"), ([4, 4], [3, 4], "overlap on the reference"),
                 ([1, 1], [4, 5], "crossing"), ([4, 4], [1, 2], "crossing"), ([1, 5], [1, 1], "outside"),
                 ([0, 1], [1, 1], "from 1"), ([2, 1], [1, 1], "order"), ([1, 1], [1, 6], "outside")]
        for src, ref, why in cases:
            code, out = self.align(svc, text, src, ref, ok=False)
            self.assertEqual(code, 400, why)
            self.assertTrue(out["error"], why)
        code, out = self.align(svc, text, [1, 1], [1, 1], p=9, ok=False)
        self.assertEqual(code, 400)
        self.assertEqual(len(self.groups_of(svc, text)), 1)

    def test_a_paragraph_that_already_pairs_is_refused(self):
        svc = self.service()
        self.post(svc, "/api/text", {"name": "E", "source": "One is here now. Two is here now.",
                                     "reference": "Odin zdes seychas. Dva zdes seychas."})
        text = svc.bundle()["texts"][-1]["uid"]
        code, out = self.align(svc, text, [1, 1], [1, 1], ok=False)
        self.assertEqual(code, 400)
        self.assertIn("already pairs", out["error"])

    def prepare_test(self, svc, text):
        self.post(svc, "/api/prompt", {"text": "Translate."})
        self.post(svc, "/api/model", {"host": "cloudflare", "model": "ok", "name": "ok", "limits": {}})
        self.post(svc, "/api/passage", {"text": text, "title": "p", "sentences": ["p1.s1", "p1.s2", "p1.s3", "p1.s4"]})
        b = svc.bundle()
        self.post(svc, "/api/test", {"model": b["models"][-1]["uid"], "prompt": b["prompts"][-1]["uid"],
                                     "passages": [b["passages"][-1]["uid"]]})
        test = svc.bundle()["tests"][-1]["uid"]
        self.run_test(svc, test)
        return test, self.find_test(svc, test)["requests"][0]["uid"], b["passages"][-1]["uid"]

    def test_undo_rules_follow_live_ratings(self):
        svc = self.service()
        text = self.make(svc)
        for src, ref in GROUPS:
            self.align(svc, text, src, ref)
        test, req, _passage = self.prepare_test(svc, text)
        before = [g["uid"] for g in self.groups_of(svc, text)]
        mid = self.groups_of(svc, text)[1]["uid"]
        first = self.groups_of(svc, text)[0]["uid"]
        # a grade on the second source sentence of the 2-to-1 group counts for the group
        self.post(svc, "/api/grade", {"test": test, "request": req, "unit": "s", "anchor": "p1.s2", "grade": 1})
        code, out = self.post(svc, "/api/align/undo", {"uid": mid}, ok=False)
        self.assertEqual(code, 400)
        self.assertIn("rated", out["error"])
        self.assertEqual([g["uid"] for g in self.groups_of(svc, text)], before)
        # a grade reset to none counts as unrated
        self.post(svc, "/api/grade", {"test": test, "request": req, "unit": "s", "anchor": "p1.s2", "grade": None})
        self.post(svc, "/api/align/undo", {"uid": mid})
        self.assertNotIn(mid, [g["uid"] for g in self.groups_of(svc, text)])
        # an unrated group is undone at once; after that the paragraph is whole again
        self.post(svc, "/api/align/undo", {"uid": first})
        tx = next(t for t in svc.bundle()["texts"] if t["uid"] == text)
        self.assertEqual(tx["versions"]["1"]["pairs"][0]["pairs"], "whole")
        code, _ = self.post(svc, "/api/align/undo", {"uid": "nope"}, ok=False)
        self.assertEqual(code, 404)

    def test_a_comparison_score_also_blocks_the_undo_and_old_requests_are_unchanged(self):
        svc = self.service()
        text = self.make(svc)
        test, req, passage = self.prepare_test(svc, text)
        paths = Paths(self.home)
        raw_before = (paths.requests_file(test)).read_bytes()
        user_before = records.requests_state(paths, test)[req]["request"]
        for src, ref in GROUPS:
            self.align(svc, text, src, ref)
        self.assertEqual(paths.requests_file(test).read_bytes(), raw_before)
        self.assertEqual(records.requests_state(paths, test)[req]["request"], user_before)
        self.post(svc, "/api/pair", {"test": test, "a": req, "b": "reference", "unit": "s", "anchor": "p1.s1",
                                     "score": 1})
        first = self.groups_of(svc, text)[0]["uid"]
        code, out = self.post(svc, "/api/align/undo", {"uid": first}, ok=False)
        self.assertEqual(code, 400)

    def test_alignments_are_exported_for_public_texts_only_and_the_static_build_passes(self):
        svc = self.service()
        text = self.make(svc)
        for src, ref in GROUPS:
            self.align(svc, text, src, ref)
        paths = Paths(self.home)
        export(paths)
        self.assertTrue((paths.data / "texts" / text / "alignments.jsonl").is_file())
        out = Path(self.tmp) / "site"
        static_build.build(paths, out)
        data = json.loads((out / "bundle.json").read_text(encoding="utf-8"))
        tx = next(t for t in data["texts"] if t["uid"] == text)
        self.assertEqual(len(tx["align"]["1"]["1"]), 3)
        self.assertEqual(len(tx["versions"]["1"]["pairs"][0]["pairs"]), 3)
        self.post(svc, "/api/text/label", {"text": text, "half": "source", "label": "private"})
        export(paths)
        self.assertFalse((paths.data / "texts" / text / "alignments.jsonl").exists())
        static_build.build(paths, Path(self.tmp) / "site2")                   # the leak check still passes


if __name__ == "__main__":
    unittest.main()
