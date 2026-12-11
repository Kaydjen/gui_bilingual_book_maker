"""Google AI Studio (Gemini generateContent) with the app's keys.

Keys are read from the app's settings file at cfg["google_settings"]; they are never printed or put in a
message. Error classification is `novelcore.gemini.classify_http`; key and pace scheduling is
`novelcore.pool.Pool` (one pool per key list and model, no state file). The HTTP call and the response
parsing are here, so the exact body and the raw response are kept and a cut or an empty answer is a Reply.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.parse
from pathlib import Path

from novelcore import gemini
from novelcore.job import lock_holder
from novelcore.pool import THROTTLED, Pool, clean_pace

from .base import (AppBusy, BadRequest, DayLimit, Host, InvalidKey, MinuteLimit, ModelNotFound, Reply, Throttled,
                   Unavailable, elapsed_ms, http_call)

ENV_BASE = "EVALHUB_GOOGLE_BASE"
DEFAULT_PACE = 5
MAX_OUTPUT_TOKENS = gemini.MAX_OUTPUT_TOKENS
THINKING_LEVELS = ["default", "minimal", "low", "medium", "high"]
THROTTLE_BACKOFF = 5.0  # seconds before a lone throttled request is repeated
_SPLIT = re.compile(r"[\s,;]+")
MIN_KEY_LEN = 16


def parse_keys(text: str) -> list[str]:
    """Keys separated by lines, commas, spaces; duplicates dropped, prose-length tokens left out (as the app does)."""
    out: list[str] = []
    for tok in _SPLIT.split(text or ""):
        tok = tok.strip().strip("\"'")
        if len(tok) >= MIN_KEY_LEN and tok not in out:
            out.append(tok)
    return out


def _read_json(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load_keys(settings_path) -> list[str]:
    """The key pool of the app: `keys` (list) or `key` (text) of the settings file, else `keys.json` beside it."""
    path = Path(settings_path)
    keys: list[str] = []
    data = _read_json(path) or {}
    if isinstance(data.get("keys"), list):
        keys = [k.strip() for k in data["keys"] if isinstance(k, str) and k.strip()]
    elif isinstance(data.get("key"), str):
        keys = parse_keys(data["key"])
    if not keys:
        beside = _read_json(path.with_name("keys.json")) or {}
        if isinstance(beside.get("keys"), list):
            keys = [k.strip() for k in beside["keys"] if isinstance(k, str) and k.strip()]
    return list(dict.fromkeys(keys))


def app_busy(settings_path) -> bool:
    """True while a series of the app's library is held by a live translation run (its run lock)."""
    data = _read_json(Path(settings_path)) or {}
    library = data.get("library")
    if not isinstance(library, str) or not library:
        return False
    try:
        children = [p for p in Path(library).iterdir() if p.is_dir()]
    except OSError:
        return False
    return any(lock_holder(p) for p in children)


class GoogleHost(Host):
    id = "google"
    title = "Google AI Studio"
    limit_kind = "requests_day"
    timeout = 300.0
    throttle_backoff = THROTTLE_BACKOFF

    def __init__(self, clock=None, sleep=None):
        self.clock = clock          # None: real time (tests give a drivable clock)
        self.sleep = sleep or time.sleep
        self._pools: dict[tuple, Pool] = {}
        self._abort: dict[Pool, str] = {}   # pools whose pauses added up to the limit
        self._lock = threading.Lock()

    # -- contract -----------------------------------------------------------
    def settings_schema(self) -> list[dict]:
        return [
            {"key": "temperature", "type": "number", "min": 0.01, "max": 2, "step": 0.05, "default": 1.0},
            {"key": "max_output_tokens", "type": "int", "min": 1, "max": MAX_OUTPUT_TOKENS, "default": 8192},
            {"key": "thinking_level", "type": "choice", "choices": list(THINKING_LEVELS), "default": "default"},
            {"key": "thinking_budget", "type": "int", "min": -1, "max": 32768, "optional": True, "default": None},
        ]

    def list_models(self, cfg: dict) -> list[dict]:
        keys = self._keys(cfg)
        base = self._base()
        out, token = [], ""
        while True:
            url = f"{base}/v1beta/models?pageSize=1000" + (f"&pageToken={urllib.parse.quote(token)}" if token else "")
            status, _, raw = http_call(url, {"x-goog-api-key": keys[0]}, None, 60.0, method="GET")
            if status != 200:
                raise _to_host_error(gemini.classify_http(status, raw))
            body = gemini._body_json(raw)
            for m in body.get("models") or []:
                methods = m.get("supportedGenerationMethods") or []
                name = str(m.get("name") or "")
                if "generateContent" in methods and name:
                    short = name[len("models/"):] if name.startswith("models/") else name
                    out.append({"model": short, "name": str(m.get("displayName") or short)})
            token = str(body.get("nextPageToken") or "")
            if not token:
                return out

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def _base() -> str:
        return (os.environ.get(ENV_BASE) or gemini.DEFAULT_BASE).rstrip("/")

    def _keys(self, cfg: dict) -> list[str]:
        path = cfg.get("google_settings")
        if not path:
            raise InvalidKey("google_settings is not set in the config")
        keys = load_keys(path)
        if not keys:
            raise InvalidKey("no Google key found in the app settings")
        return keys

    def _pool(self, cfg: dict, keys: list[str], model: str) -> Pool:
        pace = clean_pace(cfg.get("google_pace", DEFAULT_PACE))
        ident = (tuple(keys), model, pace)
        with self._lock:
            pool = self._pools.get(ident)
            if pool is None:
                pool = Pool(keys, [model], clock=self.clock, rpm=cfg.get("google_rpm"), pace=pace)
                self._pools[ident] = pool
            return pool

    def build_body(self, settings: dict, system: str, user: str) -> dict:
        body = gemini.build_body(system, user, None, None)
        cfg: dict = {}
        temperature = settings.get("temperature")
        if temperature is not None:
            try:
                cfg["temperature"] = float(temperature)
            except (TypeError, ValueError):
                raise BadRequest("temperature is not a number") from None
        limit = settings.get("max_output_tokens")
        try:
            cfg["maxOutputTokens"] = int(8192 if limit is None else limit)
        except (TypeError, ValueError):
            raise BadRequest("max_output_tokens is not a number") from None
        if not 1 <= cfg["maxOutputTokens"] <= MAX_OUTPUT_TOKENS:
            raise BadRequest(f"max_output_tokens must be from 1 to {MAX_OUTPUT_TOKENS}")
        thinking: dict = {}
        level = settings.get("thinking_level") or "default"
        if level != "default":
            if level not in THINKING_LEVELS:
                raise BadRequest(f"unsupported thinking level {level!r}")
            thinking["thinkingLevel"] = level
        budget = settings.get("thinking_budget")
        if budget is not None and budget != "":
            try:
                thinking["thinkingBudget"] = int(budget)
            except (TypeError, ValueError):
                raise BadRequest("thinking_budget is not a number") from None
        if thinking:
            cfg["thinkingConfig"] = thinking
        body["generationConfig"] = cfg
        return body

    def _now(self) -> float:
        return self.clock.now() if self.clock is not None else time.time()

    # -- send ---------------------------------------------------------------
    def send(self, cfg: dict, model: str, settings: dict, system: str, user: str) -> Reply:
        settings_path = cfg.get("google_settings")
        if settings_path and app_busy(settings_path):
            raise AppBusy("the app is running a translation job: its keys are in use")
        keys = self._keys(cfg)
        body = self.build_body(settings, system, user)
        pool = self._pool(cfg, keys, model)
        url = f"{self._base()}/v1beta/models/{urllib.parse.quote(model, safe='.-_')}:generateContent"
        while True:
            if pool in self._abort:
                raise Throttled(0.0, True, self._abort[pool])
            got = pool.acquire()
            if got.exhausted:
                raise self._exhausted(pool, got)
            if got.pair is None:
                self._unavailable_now(got)
                self.sleep(max((got.until or self._now()) - self._now(), 0.01))
                continue
            pair, ticket = got.pair, got.ticket
            started = time.monotonic()
            try:
                status, _, raw = http_call(url, {"Content-Type": "application/json",
                                                 "x-goog-api-key": keys[pair.key_index]}, body, self.timeout)
            except Unavailable:
                pool.finish(ticket)
                raise
            ms = elapsed_ms(started)
            try:
                if status == 200:
                    pool.success(pair, ticket)
                    return self._reply(body, raw, ms)
                err = gemini.classify_http(status, raw)
                if status == 429 and _zero_quota(raw):
                    err = gemini.Throttled("HTTP 429 with a quota limit of 0")
                if isinstance(err, gemini.MinuteLimit):
                    pool.minute_limit(pair, err.retry_after, err.limit)
                elif isinstance(err, gemini.DayLimit):
                    pool.day_limit(pair)
                elif isinstance(err, gemini.Throttled):
                    pause = pool.throttled(ticket)
                    if pause is None:
                        self.sleep(self.throttle_backoff)
                    elif pause["abort"]:
                        self._abort[pool] = pause["abort"]
                        raise Throttled(0.0, True, pause["abort"])
                    else:
                        raise Throttled(pause["seconds"])
                elif isinstance(err, gemini.InvalidKey):
                    pool.dead(pair, "invalid key")
                elif isinstance(err, gemini.ModelNotFound):
                    pool.dead_model(model, "model not found")
                    raise ModelNotFound("model not found")
                else:
                    raise _to_host_error(err)
            finally:
                pool.finish(ticket)

    def _unavailable_now(self, got) -> None:
        """No pair now: a pause or a cooldown is reported to the caller, a plain rate wait is slept off."""
        now = self._now()
        wait = max((got.until or now) - now, 0.0)
        if got.reason == THROTTLED:
            raise Throttled(wait)
        if got.all_day:
            raise DayLimit("every key is out of requests for the day")
        if got.reason == "cool":
            raise MinuteLimit(wait)

    def _exhausted(self, pool: Pool, got):
        if any(s["reason"] == "model not found" for s in pool.states()):
            return ModelNotFound("model not found")
        return InvalidKey("no usable Google key is left" if not got.reason else got.reason)

    def _reply(self, body: dict, raw: bytes, ms: int) -> Reply:
        data = gemini._body_json(raw)
        usage = data.get("usageMetadata") if isinstance(data.get("usageMetadata"), dict) else {}
        feedback = data.get("promptFeedback") if isinstance(data.get("promptFeedback"), dict) else {}
        cands = data.get("candidates")
        cand = cands[0] if isinstance(cands, list) and cands and isinstance(cands[0], dict) else {}
        parts = (cand.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought"))
        raw_finish = str(cand.get("finishReason") or "")
        if raw_finish == "STOP":
            finish = "stop"
        elif raw_finish == "MAX_TOKENS":
            finish = "length"
        elif raw_finish:
            finish = raw_finish
        elif feedback.get("blockReason"):
            finish = "blocked:" + str(feedback["blockReason"])
        else:
            finish = "unknown"
        version = data.get("modelVersion")
        return Reply(
            request=body, response_raw=data, text=text, finish=finish,
            tokens_in=_int(usage.get("promptTokenCount")), tokens_out=_int(usage.get("candidatesTokenCount")),
            tokens_reasoning=_int(usage.get("thoughtsTokenCount")), neurons=None,
            model_version=version if isinstance(version, str) else None, ms=ms)


def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _zero_quota(raw: bytes) -> bool:
    """A 429 whose ErrorInfo says the quota limit is 0: the service has shut this client out (every key at
    once, for a while), so it is handled as throttling (one shared pause), not as a per-key minute limit."""
    err = gemini._body_json(raw).get("error")
    details = err.get("details") if isinstance(err, dict) else None
    for d in details if isinstance(details, list) else []:
        meta = d.get("metadata") if isinstance(d, dict) else None
        if isinstance(meta, dict) and str(meta.get("quota_limit_value", "")).strip() == "0":
            return True
    return False


def _to_host_error(err):
    """A gemini error that is not handled by the pool."""
    if isinstance(err, gemini.Unavailable):
        return Unavailable(str(err))
    if isinstance(err, gemini.InvalidKey):
        return InvalidKey(str(err))
    if isinstance(err, gemini.ModelNotFound):
        return ModelNotFound(str(err))
    if isinstance(err, gemini.MinuteLimit):
        return MinuteLimit(err.retry_after)
    if isinstance(err, gemini.DayLimit):
        return DayLimit(str(err))
    if isinstance(err, gemini.Throttled):
        return Throttled(None)
    return BadRequest(str(err))


HOST = GoogleHost()
