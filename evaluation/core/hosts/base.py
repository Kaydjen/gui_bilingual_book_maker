"""The model-host contract, the reply record, the error classes and the registry.

A host is one provider of models (one module in this package). The package is the only list of hosts: a
module that defines `HOST = <instance of Host>` at module level is found by `discover()`; nothing else
has to be edited to add a provider.
"""

from __future__ import annotations

import importlib
import json
import pkgutil
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass


# -- errors ----------------------------------------------------------------------
class HostError(Exception):
    """Base of every error a host raises. Messages never contain a key, a token or an account id."""

    kind = "error"


class MinuteLimit(HostError):
    """A per-minute limit: ask again after `retry_after` seconds (None: unknown)."""

    kind = "minute"

    def __init__(self, retry_after: float | None = None, message: str = ""):
        self.retry_after = retry_after
        super().__init__(message or (f"per-minute limit (retry in {retry_after:g} s)" if retry_after is not None
                                     else "per-minute limit"))


class DayLimit(HostError):
    """The daily allowance (neurons, requests) is used up."""

    kind = "day"


class Throttled(HostError):
    """The service refuses this client for every key (a 429 without quota details, dense). Sending is
    paused for `retry_after` seconds; with `abort` the pauses added up to the limit and the run should stop."""

    kind = "throttled"

    def __init__(self, retry_after: float | None = None, abort: bool = False, message: str = ""):
        self.retry_after = retry_after
        self.abort = abort
        super().__init__(message or ("the service keeps refusing every request" if abort
                                     else f"sending is paused (retry in {retry_after:g} s)" if retry_after is not None
                                     else "sending is paused"))


class Unavailable(HostError):
    """5xx, a network error or a timeout: the same request is worth repeating later."""

    kind = "unavailable"


class InvalidKey(HostError):
    """The credentials are missing, unreadable or refused."""

    kind = "invalid_key"


class ModelNotFound(HostError):
    kind = "model_not_found"


class BadRequest(HostError):
    """The request itself was refused (settings, size, content)."""

    kind = "bad_request"


class AppBusy(HostError):
    """The translation app holds its run lock: a host that shares its keys must not send now."""

    kind = "app_busy"


# -- reply -----------------------------------------------------------------------
@dataclass
class Reply:
    """One answer. `request` is the body sent (never a key); `response_raw` the parsed response body.
    `finish` is "stop", "length" (the answer was cut) or the provider's own value."""

    request: dict
    response_raw: dict
    text: str
    finish: str
    tokens_in: int | None = None
    tokens_out: int | None = None
    tokens_reasoning: int | None = None
    neurons: float | None = None
    model_version: str | None = None
    ms: int = 0


# -- the contract ----------------------------------------------------------------
class Host:
    """What every provider module implements and exposes as `HOST`."""

    id: str = ""            # "cloudflare"
    title: str = ""         # "Cloudflare Workers AI"
    limit_kind: str = ""    # "neurons_day" | "requests_day"
    custom_model: bool = True   # any other model id may be typed by hand

    def settings_schema(self) -> list[dict]:
        """[{"key", "type": "number"|"int"|"choice"|"json", "default", "min", "max", "step", "choices"}, ...]"""
        raise NotImplementedError

    def list_models(self, cfg: dict) -> list[dict]:
        """[{"model": <provider id>, "name": <short name>, "defaults": {...settings}}, ...]"""
        raise NotImplementedError

    def default_settings(self, model: str) -> dict:
        """Settings of a model id (also one typed by hand)."""
        return {s["key"]: s.get("default") for s in self.settings_schema()}

    def send(self, cfg: dict, model: str, settings: dict, system: str, user: str) -> Reply:
        """One HTTP call. Raises a HostError subclass; a cut or an empty answer is a Reply, not an error."""
        raise NotImplementedError


# -- helpers shared by the providers --------------------------------------------
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _opener(url: str):
    host = urllib.parse.urlsplit(url).hostname or ""
    return _DIRECT if host in ("127.0.0.1", "localhost", "::1") else urllib.request.build_opener()


def http_call(url: str, headers: dict, body: dict | None, timeout: float, method: str = "POST"):
    """(status, response headers, raw bytes). An HTTP error status is returned, not raised; a network
    error or a timeout raises `Unavailable` (its message names only the error type, never the address)."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=dict(headers))
    try:
        with _opener(url).open(req, timeout=timeout) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read()
        except Exception:
            raw = b""
        return exc.code, exc.headers, raw
    except (socket.timeout, TimeoutError):
        raise Unavailable("network: timeout") from None
    except urllib.error.URLError as exc:
        if isinstance(getattr(exc, "reason", None), (socket.timeout, TimeoutError)):
            raise Unavailable("network: timeout") from None
        raise Unavailable(f"network: {type(exc.reason).__name__}") from None
    except Exception as exc:
        raise Unavailable(f"network: {type(exc).__name__}") from None


def scrub(text: str, *secrets: str) -> str:
    """`text` with every secret value replaced by ***."""
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    return text


def elapsed_ms(started: float) -> int:
    return int(round((time.monotonic() - started) * 1000))


# -- registry --------------------------------------------------------------------
broken: dict[str, str] = {}  # module name -> error text of a host module that failed to import


def discover(package: str | None = None) -> dict[str, Host]:
    """{host id: host} of every module of the package (default: the package of this file) except
    `base` and modules whose name starts with an underscore, that defines a module-level `HOST`.
    A module that fails to import is skipped and noted in `broken`."""
    name = package or __package__
    pkg = importlib.import_module(name)
    found: dict[str, Host] = {}
    for info in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda i: i.name):
        if info.name == "base" or info.name.startswith("_"):
            continue
        try:
            module = importlib.import_module(f"{name}.{info.name}")
        except Exception as exc:
            broken[f"{name}.{info.name}"] = f"{type(exc).__name__}: {exc}"
            continue
        host = getattr(module, "HOST", None)
        if host is not None and getattr(host, "id", ""):
            found[host.id] = host
    return found


def get(host_id: str, package: str | None = None) -> Host:
    hosts = discover(package)
    if host_id not in hosts:
        raise KeyError(f"no host {host_id!r} (have: {', '.join(sorted(hosts))})")
    return hosts[host_id]
