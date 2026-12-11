"""Model hosts of the evaluation tool: Cloudflare (fake server), Google (fake Gemini), the registry."""

from __future__ import annotations

import importlib
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from evaluation.core.hosts import base, cloudflare, google
from evaluation.core.hosts.base import (AppBusy, BadRequest, DayLimit, InvalidKey, MinuteLimit, ModelNotFound,
                                        Throttled, Unavailable)
from tests.eval_fake_cloudflare import FakeCloudflare
from tests.fake_api import FakeApi, FakeClock

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "cf-token-SECRET-0123456789"
ACCOUNT = "acct-SECRET-abcdef012345"
KEYS = ["AIzaFakeKeyNumberOne-0001", "AIzaFakeKeyNumberTwo-0002"]
SECRETS = [TOKEN, ACCOUNT] + KEYS


def set_env(case, name, value):
    """Set one variable for a test and restore only it (patch.dict rewrites the whole environment and
    loses empty variables on Windows)."""
    old = os.environ.get(name)
    os.environ[name] = value
    case.addCleanup(lambda: os.environ.pop(name, None) if old is None else os.environ.__setitem__(name, old))


class SecretFree:
    """Mixin: every error and reply of a test is checked for secret values."""

    def check_clean(self, obj):
        text = f"{obj!s} {obj!r} {getattr(obj, 'args', '')}"
        for secret in SECRETS:
            self.assertNotIn(secret, text)

    def raises(self, exc_type, fn, *args):
        with self.assertRaises(exc_type) as cm:
            fn(*args)
        self.check_clean(cm.exception)
        return cm.exception


class CloudflareTests(SecretFree, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = FakeCloudflare().start()

    @classmethod
    def tearDownClass(cls):
        cls.api.stop()

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        creds = self.tmp / "cloudflare.json"
        creds.write_text(json.dumps({"YOUR_API_TOKEN": TOKEN, "YOUR_ACCOUNT_ID": ACCOUNT}), encoding="utf-8")
        self.cfg = {"cloudflare_credentials": str(creds)}
        set_env(self, cloudflare.ENV_BASE, self.api.base_url)
        self.api.seen.clear()
        self.host = cloudflare.HOST
        self.settings = {"temperature": 0.7, "max_tokens": 4096, "reasoning": "low", "chat_template_kwargs": None}

    def send(self, kind, settings=None):
        return self.host.send(self.cfg, "@cf/fake/" + kind, settings or self.settings, "SYS", "Hello there.")

    def test_ok(self):
        r = self.send("ok")
        self.assertEqual(r.text, "Translated: Hello there.")
        self.assertEqual(r.finish, "stop")
        self.assertEqual((r.tokens_in, r.tokens_out, r.tokens_reasoning, r.neurons), (12, 7, 2, 3.5))
        self.assertEqual(r.model_version, "fake-model-2026-01")
        self.assertIn("choices", r.response_raw["result"])
        self.assertGreaterEqual(r.ms, 0)
        seen = self.api.seen[0]
        self.assertEqual(seen["auth"], "Bearer " + TOKEN)
        self.assertIn(ACCOUNT, seen["path"])
        self.assertEqual(seen["body"], r.request)
        self.assertEqual(r.request["messages"][0], {"role": "system", "content": "SYS"})
        self.assertEqual((r.request["temperature"], r.request["max_tokens"], r.request["reasoning_effort"]),
                         (0.7, 4096, "low"))
        self.assertNotIn("chat_template_kwargs", r.request)
        self.check_clean(r)

    def test_settings_as_sent(self):
        off = self.send("ok", dict(self.settings, reasoning="off", chat_template_kwargs='{"enable_thinking": false}'))
        self.assertIsNone(off.request["reasoning_effort"])
        self.assertIn("reasoning_effort", off.request)
        self.assertEqual(off.request["chat_template_kwargs"], {"enable_thinking": False})
        default = self.send("ok", dict(self.settings, reasoning="default", chat_template_kwargs="none"))
        self.assertNotIn("reasoning_effort", default.request)
        self.assertNotIn("chat_template_kwargs", default.request)
        self.raises(BadRequest, self.send, "ok", dict(self.settings, max_tokens=cloudflare.MAX_TOKENS_LIMIT + 1))
        self.raises(BadRequest, self.send, "ok", dict(self.settings, reasoning="extreme"))
        self.raises(BadRequest, self.send, "ok", dict(self.settings, chat_template_kwargs="{oops"))
        self.assertEqual(len(self.api.seen), 2)  # the refused settings never reached the server

    def test_cut(self):
        r = self.send("cut")
        self.assertEqual((r.finish, r.text), ("length", "Half a sent"))

    def test_empty(self):
        r = self.send("empty")
        self.assertEqual((r.text, r.finish), ("", "stop"))
        self.assertEqual(r.tokens_out, 7)

    def test_error_500(self):
        self.raises(Unavailable, self.send, "err500")

    def test_error_429(self):
        err = self.raises(MinuteLimit, self.send, "limit429")
        self.assertEqual(err.retry_after, 7.0)
        self.raises(DayLimit, self.send, "day429")

    def test_other_errors(self):
        self.raises(ModelNotFound, self.send, "nomodel")
        self.raises(InvalidKey, self.send, "denied")

    def test_connection_refused(self):
        set_env(self, cloudflare.ENV_BASE, "http://127.0.0.1:1/client/v4")
        self.raises(Unavailable, self.send, "ok")

    def test_credentials_problems(self):
        for cfg in ({}, {"cloudflare_credentials": str(self.tmp / "missing.json")}):
            self.raises(InvalidKey, self.host.send, cfg, "m", self.settings, "s", "u")
        bad = self.tmp / "bad.json"
        bad.write_text(json.dumps({"YOUR_API_TOKEN": TOKEN}), encoding="utf-8")
        err = self.raises(InvalidKey, self.host.send, {"cloudflare_credentials": str(bad)}, "m", self.settings, "s", "u")
        self.assertIn("YOUR_ACCOUNT_ID", str(err))

    def test_models_and_schema(self):
        models = {m["model"]: m for m in self.host.list_models(self.cfg)}
        self.assertEqual(list(models), ["@cf/qwen/qwen3.8-27b", "@cf/google/gemma-4-26b-a4b-it",
                                        "@cf/zai-org/glm-4.7-flash", "@cf/openai/gpt-oss-20b",
                                        "@cf/openai/gpt-oss-120b"])
        for model in list(models)[:3]:
            d = models[model]["defaults"]
            self.assertEqual((d["temperature"], d["reasoning"], d["max_tokens"]), (0.7, "default", 4096))
            self.assertEqual(json.loads(d["chat_template_kwargs"]), {"enable_thinking": False})
        for model in list(models)[3:]:
            d = models[model]["defaults"]
            self.assertEqual((d["temperature"], d["reasoning"], d["max_tokens"], d["chat_template_kwargs"]),
                             (0.7, "low", 4096, None))
        self.assertEqual(self.host.default_settings("@cf/typed/by-hand")["max_tokens"], 4096)
        schema = {s["key"]: s for s in self.host.settings_schema()}
        self.assertEqual(schema["max_tokens"]["max"], 32768)
        self.assertEqual(schema["max_tokens"]["default"], 4096)
        for choice in ("default", "off", "low", "medium", "high"):
            self.assertIn(choice, schema["reasoning"]["choices"])
        self.assertEqual(self.host.limit_kind, "neurons_day")


class GoogleTests(SecretFree, unittest.TestCase):
    MODEL = "gemini-3.1-flash-lite"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.clock = FakeClock(auto=False)
        self.api = None
        self.settings_path = self.tmp / "settings.json"
        self.write_settings({"key": "\n".join(KEYS[:1])})
        self.cfg = {"google_settings": str(self.settings_path), "google_pace": 120}
        self.host = google.GoogleHost(clock=self.clock, sleep=self.clock.advance)
        self.host.throttle_backoff = 1.0
        self.set_settings = {"temperature": 0.7, "max_output_tokens": 2048, "thinking_level": "low"}

    def tearDown(self):
        if self.api:
            self.api.stop()

    def write_settings(self, data):
        self.settings_path.write_text(json.dumps(data), encoding="utf-8")

    def start(self, keys=KEYS[:1], **kw):
        self.api = FakeApi(keys, clock=self.clock, **kw).start()
        set_env(self, google.ENV_BASE, self.api.base_url)
        return self.api

    def send(self, model=None):
        return self.host.send(self.cfg, model or self.MODEL, self.set_settings, "SYS", "Hello there.")

    def test_ok(self):
        api = self.start()
        r = self.send()
        self.assertEqual(r.finish, "stop")
        self.assertEqual(r.text, "[]")
        self.assertEqual((r.tokens_in, r.tokens_out), (10, 10))
        self.assertIn("candidates", r.response_raw)
        body = api.log[0]["body"]
        self.assertEqual(body, r.request)
        self.assertEqual(body["generationConfig"], {"temperature": 0.7, "maxOutputTokens": 2048,
                                                    "thinkingConfig": {"thinkingLevel": "low"}})
        self.assertEqual(body["systemInstruction"]["parts"][0]["text"], "SYS")
        self.assertEqual(api.log[0]["model"], self.MODEL)
        self.check_clean(r)

    def test_cut_and_empty(self):
        self.start(faults={1: "max_tokens", 2: "empty"})
        cut = self.send()
        self.assertEqual(cut.finish, "length")
        empty = self.send()
        self.assertEqual((empty.text, empty.finish), ("", "unknown"))

    def test_unavailable(self):
        self.start(unavailable_at={1})
        self.raises(Unavailable, self.send)
        self.assertEqual(self.send().finish, "stop")

    def test_minute_limit(self):
        api = self.start(rpm=1, retry_delay=17)
        self.send()
        err = self.raises(MinuteLimit, self.send)
        self.assertAlmostEqual(err.retry_after, 20.0, delta=1.0)
        self.assertEqual(len(api.log), 2)
        self.clock.advance(25)
        self.assertEqual(self.send().finish, "stop")  # waits for the learned rate, then goes through

    def test_minute_limit_moves_to_the_next_key(self):
        api = self.start(keys=KEYS, rpm=1, retry_delay=17)
        self.write_settings({"keys": KEYS})
        for _ in range(2):
            self.assertEqual(self.send().finish, "stop")
        self.assertEqual(api.sends_per_key(), [1, 1])

    def test_day_limit(self):
        api = self.start(day_limit=1)
        self.send()
        self.raises(DayLimit, self.send)
        self.assertEqual(len(api.log), 2)
        self.raises(DayLimit, self.send)
        self.assertEqual(len(api.log), 2)  # the used-up key is not asked again

    def test_dense_throttling_pauses_then_aborts(self):
        api = self.start(shut=[(0, 1e12)])
        err = self.raises(Throttled, self.send)
        self.assertFalse(err.abort)
        self.assertEqual(err.retry_after, 60.0)
        self.assertEqual(len(api.log), 3)  # two repeated, the third started the pause
        err = self.raises(Throttled, self.send)  # inside the pause: nothing is sent
        self.assertFalse(err.abort)
        self.assertEqual(len(api.log), 3)
        waits = [60.0]
        for _ in range(12):
            self.clock.advance(err.retry_after + 1)
            err = self.raises(Throttled, self.send)  # the probe is refused too: a longer pause
            if err.abort:
                break
            waits.append(err.retry_after)
        self.assertTrue(err.abort)
        self.assertEqual(waits, [60.0, 120.0, 240.0, 480.0, 900.0])
        sent = len(api.log)
        self.raises(Throttled, self.send)
        self.assertEqual(len(api.log), sent)

    def test_zero_quota_429_is_throttling(self):
        body = json.dumps({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED",
                                     "message": "Quota exceeded: Request limit per minute for a region",
                                     "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo",
                                                  "reason": "RATE_LIMIT_EXCEEDED",
                                                  "metadata": {"quota_limit_value": "0"}}]}}).encode()
        calls = []

        def fake_call(url, headers, body_sent, timeout, method="POST"):
            calls.append(url)
            return 429, {}, body
        with mock.patch.object(google, "http_call", fake_call):
            err = self.raises(Throttled, self.send)
            self.assertFalse(err.abort)
            self.assertEqual(err.retry_after, 60.0)
            sent = len(calls)
            self.raises(Throttled, self.send)  # inside the pause: nothing is sent
            self.assertEqual(len(calls), sent)

    def test_invalid_key(self):
        self.start(invalid_keys={0})
        self.raises(InvalidKey, self.send)

    def test_one_invalid_key_of_two(self):
        api = self.start(keys=KEYS, invalid_keys={0})
        self.write_settings({"keys": KEYS})
        self.assertEqual(self.send().finish, "stop")
        self.assertEqual(self.send().finish, "stop")
        self.assertEqual(api.sends_per_key()[1], 2)

    def test_model_not_found(self):
        api = self.start(unknown_models={"gemini-nope"})
        self.raises(ModelNotFound, self.send, "gemini-nope")
        self.raises(ModelNotFound, self.send, "gemini-nope")
        self.assertEqual(len(api.log), 1)

    def test_no_keys_and_bad_settings(self):
        self.start()
        self.write_settings({"theme": "dark"})
        self.raises(InvalidKey, self.send)
        self.raises(InvalidKey, self.host.send, {}, self.MODEL, self.set_settings, "s", "u")
        self.write_settings({"key": KEYS[0]})
        self.set_settings["max_output_tokens"] = 0
        self.raises(BadRequest, self.send)

    def test_keys_beside_the_settings_file(self):
        self.write_settings({"theme": "dark"})
        (self.tmp / "keys.json").write_text(json.dumps({"version": 1, "keys": KEYS}), encoding="utf-8")
        self.assertEqual(google.load_keys(self.settings_path), KEYS)
        self.write_settings({"key": f"{KEYS[0]}, {KEYS[1]}\nshort"})
        self.assertEqual(google.load_keys(self.settings_path), KEYS)

    def test_app_busy(self):
        api = self.start()
        library = self.tmp / "library"
        state = library / "My series" / ".state"
        state.mkdir(parents=True)
        self.write_settings({"key": KEYS[0], "library": str(library)})
        self.assertEqual(self.send().finish, "stop")  # no lock: free
        (state / "run.lock").write_text(json.dumps({"pid": os.getpid(), "started": time.time()}), encoding="utf-8")
        sent = len(api.log)
        self.raises(AppBusy, self.send)
        self.assertEqual(len(api.log), sent)
        (state / "run.lock").write_text(json.dumps({"pid": 2 ** 22 + 12345, "started": time.time()}), encoding="utf-8")
        self.assertEqual(self.send().finish, "stop")  # a dead holder does not block

    def test_list_models_and_schema(self):
        self.start()
        models = self.host.list_models(self.cfg)
        self.assertIn(self.MODEL, [m["model"] for m in models])
        schema = {s["key"]: s for s in self.host.settings_schema()}
        self.assertEqual(set(schema), {"temperature", "max_output_tokens", "thinking_level", "thinking_budget"})
        self.assertEqual(self.host.limit_kind, "requests_day")
        body = self.host.build_body({"max_output_tokens": 100, "thinking_budget": 0}, "s", "u")
        self.assertEqual(body["generationConfig"], {"maxOutputTokens": 100, "thinkingConfig": {"thinkingBudget": 0}})


class RegistryTests(unittest.TestCase):
    def test_real_hosts_are_found(self):
        hosts = base.discover()
        self.assertEqual(sorted(hosts), ["cloudflare", "google"])
        self.assertIs(hosts["cloudflare"], cloudflare.HOST)
        self.assertEqual(base.get("google"), google.HOST)
        with self.assertRaises(KeyError):
            base.get("nothing")

    def test_a_single_added_file_is_a_host(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        name = "evalhosts_copy"
        pkg = tmp / name
        shutil.copytree(ROOT / "evaluation" / "core" / "hosts", pkg, ignore=shutil.ignore_patterns("__pycache__"))
        sys.path.insert(0, str(tmp))
        self.addCleanup(sys.path.remove, str(tmp))
        self.addCleanup(lambda: [sys.modules.pop(k) for k in list(sys.modules) if k.split(".")[0] == name])
        before = importlib.import_module(name + ".base").discover()
        self.assertEqual(sorted(before), ["cloudflare", "google"])
        shutil.copy(ROOT / "tests" / "eval_fake_host" / "fakehost.py", pkg / "fakehost.py")
        importlib.invalidate_caches()
        after = importlib.import_module(name + ".base").discover()
        self.assertEqual(sorted(after), ["cloudflare", "fake", "google"])
        fake = after["fake"]
        self.assertEqual(fake.list_models({})[0]["model"], "fake-1")
        reply = fake.send({}, "fake-1", {"temperature": 0.5}, "sys", "abc")
        self.assertEqual((reply.text, reply.finish), ("ABC", "stop"))

    def test_a_broken_module_does_not_hide_the_others(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        name = "evalhosts_broken"
        pkg = tmp / name
        pkg.mkdir()
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        shutil.copy(ROOT / "evaluation" / "core" / "hosts" / "base.py", pkg / "base.py")
        (pkg / "bad.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
        (pkg / "plain.py").write_text("X = 1\n", encoding="utf-8")
        sys.path.insert(0, str(tmp))
        self.addCleanup(sys.path.remove, str(tmp))
        self.addCleanup(lambda: [sys.modules.pop(k) for k in list(sys.modules) if k.split(".")[0] == name])
        module = importlib.import_module(name + ".base")
        self.assertEqual(module.discover(), {})
        self.assertIn(name + ".bad", module.broken)


if __name__ == "__main__":
    unittest.main()
