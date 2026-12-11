"""Cloudflare Workers AI: `POST {base}/accounts/{account}/ai/run/{model}` with a chat body.

Credentials: the json file whose path is cfg["cloudflare_credentials"] (fields YOUR_API_TOKEN and
YOUR_ACCOUNT_ID). Their values are used only to build the request and are scrubbed from every message.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .base import (BadRequest, DayLimit, Host, InvalidKey, MinuteLimit, ModelNotFound, Reply, Unavailable,
                   elapsed_ms, http_call, scrub)

DEFAULT_BASE = "https://api.cloudflare.com/client/v4"
ENV_BASE = "EVALHUB_CF_BASE"
MAX_TOKENS_DEFAULT = 4096
MAX_TOKENS_LIMIT = 32768
REASONING_CHOICES = ["default", "off", "low", "medium", "high"]
RETRY_DEFAULT = 20.0  # seconds, a 429 that carries no Retry-After
NO_THINK = '{"enable_thinking": false}'

# (model id, short name, defaults that differ from the common ones)
_MODELS = [
    ("@cf/qwen/qwen3.8-27b", "qwen3.8-27b", {"reasoning": "default", "chat_template_kwargs": NO_THINK}),
    ("@cf/google/gemma-4-26b-a4b-it", "gemma-4-26b-a4b-it", {"reasoning": "default", "chat_template_kwargs": NO_THINK}),
    ("@cf/zai-org/glm-4.7-flash", "glm-4.7-flash", {"reasoning": "default", "chat_template_kwargs": NO_THINK}),
    ("@cf/openai/gpt-oss-20b", "gpt-oss-20b", {"reasoning": "low", "chat_template_kwargs": None}),
    ("@cf/openai/gpt-oss-120b", "gpt-oss-120b", {"reasoning": "low", "chat_template_kwargs": None}),
]


def _find(node, key, kinds=(dict,)):
    """First value of `key` found anywhere in a nested response (depth first)."""
    if isinstance(node, dict):
        value = node.get(key)
        if isinstance(value, kinds):
            return value
        for v in node.values():
            found = _find(v, key, kinds)
            if found is not None:
                return found
    elif isinstance(node, list):
        for v in node:
            found = _find(v, key, kinds)
            if found is not None:
                return found
    return None


def _text_of(node):
    """The assistant text of the chat-completions or the native Workers AI shape ('' when there is none)."""
    if isinstance(node, dict):
        choices = node.get("choices")
        if isinstance(choices, list):
            for choice in choices:
                message = choice.get("message") if isinstance(choice, dict) else None
                content = message.get("content") if isinstance(message, dict) else None
                if isinstance(content, str) and content.strip():
                    return content
                if isinstance(content, list):
                    joined = "".join(b["text"] for b in content if isinstance(b, dict) and isinstance(b.get("text"), str))
                    if joined.strip():
                        return joined
        for key in ("response", "generated_text"):
            value = node.get(key)
            if isinstance(value, str) and value.strip():
                return value
        for value in node.values():
            found = _text_of(value)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _text_of(value)
            if found:
                return found
    return ""


def _finish_of(data) -> str:
    choices = _find(data, "choices", (list,))
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        raw = choices[0].get("finish_reason")
        if isinstance(raw, str) and raw:
            return "length" if raw.lower() in ("length", "max_tokens") else ("stop" if raw.lower() == "stop" else raw)
    return "unknown"


def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class CloudflareHost(Host):
    id = "cloudflare"
    title = "Cloudflare Workers AI"
    limit_kind = "neurons_day"
    timeout = 180.0

    def settings_schema(self) -> list[dict]:
        return [
            {"key": "temperature", "type": "number", "min": 0.01, "max": 2, "step": 0.05, "default": 0.7},
            {"key": "max_tokens", "type": "int", "min": 1, "max": MAX_TOKENS_LIMIT, "default": MAX_TOKENS_DEFAULT},
            {"key": "reasoning", "type": "choice", "choices": list(REASONING_CHOICES), "default": "default"},
            {"key": "chat_template_kwargs", "type": "json", "optional": True, "default": None},
        ]

    def list_models(self, cfg: dict) -> list[dict]:
        out = []
        for model, name, extra in _MODELS:
            defaults = {"temperature": 0.7, "max_tokens": MAX_TOKENS_DEFAULT}
            defaults.update(extra)
            out.append({"model": model, "name": name, "defaults": defaults})
        return out

    def default_settings(self, model: str) -> dict:
        for item in self.list_models({}):
            if item["model"] == model:
                return dict(item["defaults"])
        return super().default_settings(model)

    # -- request ------------------------------------------------------------
    def build_body(self, settings: dict, system: str, user: str) -> dict:
        """The body exactly as it is sent."""
        body: dict = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        temperature = settings.get("temperature")
        if temperature is not None:
            try:
                body["temperature"] = float(temperature)
            except (TypeError, ValueError):
                raise BadRequest("temperature is not a number") from None
        max_tokens = settings.get("max_tokens", MAX_TOKENS_DEFAULT)
        try:
            max_tokens = int(max_tokens)
        except (TypeError, ValueError):
            raise BadRequest("max_tokens is not a number") from None
        if not 1 <= max_tokens <= MAX_TOKENS_LIMIT:
            raise BadRequest(f"max_tokens must be from 1 to {MAX_TOKENS_LIMIT}")
        body["max_tokens"] = max_tokens
        reasoning = settings.get("reasoning") or "default"
        if reasoning == "off":
            body["reasoning_effort"] = None
        elif reasoning != "default":
            if reasoning not in ("low", "medium", "high"):
                raise BadRequest(f"unsupported reasoning mode {reasoning!r}")
            body["reasoning_effort"] = reasoning
        kwargs = settings.get("chat_template_kwargs")
        if isinstance(kwargs, str):
            kwargs = kwargs.strip()
            if kwargs.lower() in ("", "none", "null"):
                kwargs = None
            else:
                try:
                    kwargs = json.loads(kwargs)
                except ValueError:
                    raise BadRequest("chat_template_kwargs is not valid json") from None
        if kwargs is not None:
            if not isinstance(kwargs, dict):
                raise BadRequest("chat_template_kwargs must be a json object")
            body["chat_template_kwargs"] = kwargs
        return body

    def _credentials(self, cfg: dict) -> tuple[str, str]:
        path = cfg.get("cloudflare_credentials")
        if not path:
            raise InvalidKey("cloudflare_credentials is not set in the config")
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise InvalidKey("the Cloudflare credentials file cannot be read") from None
        if not isinstance(data, dict):
            raise InvalidKey("the Cloudflare credentials file is not a json object")
        token, account = data.get("YOUR_API_TOKEN"), data.get("YOUR_ACCOUNT_ID")
        for field, value in (("YOUR_API_TOKEN", token), ("YOUR_ACCOUNT_ID", account)):
            if not isinstance(value, str) or not value.strip():
                raise InvalidKey(f"the Cloudflare credentials file has no {field}")
        return token.strip(), account.strip()

    # -- send ---------------------------------------------------------------
    def send(self, cfg: dict, model: str, settings: dict, system: str, user: str) -> Reply:
        token, account = self._credentials(cfg)
        body = self.build_body(settings, system, user)
        base = (os.environ.get(ENV_BASE) or DEFAULT_BASE).rstrip("/")
        url = f"{base}/accounts/{account}/ai/run/{model}"
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        started = time.monotonic()
        try:
            status, resp_headers, raw = http_call(url, headers, body, self.timeout)
        except Unavailable as exc:
            raise Unavailable(scrub(str(exc), token, account)) from None
        ms = elapsed_ms(started)
        data = _parse(raw)
        if status != 200:
            raise self._error(status, resp_headers, data, token, account)
        if not isinstance(data, dict):
            raise Unavailable("the response is not a json object")
        if data.get("success") is False:
            raise self._error(200, resp_headers, data, token, account)
        usage = _find(data, "usage") or {}
        reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") \
            if isinstance(usage.get("completion_tokens_details"), dict) else None
        neurons = usage.get("neurons")
        version = data.get("model") if isinstance(data.get("model"), str) else _find(data, "model", (str,))
        return Reply(
            request=body, response_raw=data, text=_text_of(data), finish=_finish_of(data),
            tokens_in=_int(usage.get("prompt_tokens")), tokens_out=_int(usage.get("completion_tokens")),
            tokens_reasoning=_int(reasoning),
            neurons=neurons if isinstance(neurons, (int, float)) and not isinstance(neurons, bool) else None,
            model_version=version, ms=ms)

    def _error(self, status, headers, data, token, account):
        errors = data.get("errors") if isinstance(data, dict) else None
        first = errors[0] if isinstance(errors, list) and errors and isinstance(errors[0], dict) else {}
        code = first.get("code")
        message = scrub(str(first.get("message") or ""), token, account)[:200]
        text = f"HTTP {status}" + (f" code {code}" if code else "") + (f": {message}" if message else "")
        low = message.lower()
        if status == 429 or code == 4006:
            if code == 4006 or "daily" in low or "neurons" in low or "free allocation" in low:
                return DayLimit(text)
            return MinuteLimit(_retry_after(headers), text)
        if status in (401, 403):
            return InvalidKey(text)
        if status == 404 or code == 5007 or "no such model" in low:
            return ModelNotFound(text)
        if status >= 500:
            return Unavailable(text)
        return BadRequest(text)


def _parse(raw: bytes):
    try:
        return json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError:
        return None


def _retry_after(headers) -> float:
    try:
        value = float(headers.get("Retry-After"))
        return value if value >= 0 else RETRY_DEFAULT
    except (TypeError, ValueError, AttributeError):
        return RETRY_DEFAULT


HOST = CloudflareHost()
