"""Test life cycle of experiment E0 on top of the record files.

A test = arms (model + settings, 1..8) + prompt + passages + repeats. It expands into requests
(arms x passages x repeats), named "<test>.<passage>.<repeat>" (one arm) or "<test>.m<arm>.<passage>.<repeat>". One request is: a "sent" line, the host call, a result line.
Nothing is sent before its "sent" line is on disk; a "sent" line without result after a restart is
turned into "lost" and the work is done again as a NEW request.
"""
from ...store import records
from ...text import split as splitter
from . import builder as builders

FINAL = ("ok", "cut", "empty", "error")
TOKEN_KEYS = ("max_tokens", "max_output_tokens")


class TestError(ValueError):
    """A test cannot be created or continued as asked (the text says why)."""

    __test__ = False  # not a unittest case


# ---------------------------------------------------------------- lookups

def _state(path, uid, what):
    st = records.read_state(path)[0].get(uid)
    if st is None or st.get("deleted"):
        raise TestError("unknown %s %s" % (what, uid))
    return st


def host_of(hosts, model_state):
    host = hosts.get(model_state["host"])
    if host is None:
        raise TestError("no host %r (have: %s)" % (model_state["host"], ", ".join(sorted(hosts)) or "none"))
    return host


def token_key(host):
    """(key, schema max) of the host's output-token setting, or (None, None)."""
    for item in host.settings_schema():
        if item["key"] in TOKEN_KEYS:
            return item["key"], item.get("max")
    return None, None


# ---------------------------------------------------------------- create / expand

def next_name(paths):
    """Next free test name: a number as text."""
    used = [int(st["name"]) for st in records.read_state(paths.tests_file)[0].values()
            if str(st.get("name", "")).isdigit()]
    return str(max(used) + 1 if used else 1)


MAX_ARMS = 8


def create(paths, hosts, model_uid, settings, prompt_uid, passage_uids, repeats=1):
    """A new one-arm test (state "new"). Settings = host defaults <- model defaults <- `settings`."""
    return create_arms(paths, hosts, [{"model": model_uid, "settings": settings}], prompt_uid, passage_uids,
                       repeats)


def create_arms(paths, hosts, arms, prompt_uid, passage_uids, repeats=1):
    """A new test with 1..8 arms [{"model": uid, "settings": {...}}] (state "new").

    Each arm's settings are stored merged: host defaults <- model defaults <- the arm's own.
    """
    if not isinstance(arms, (list, tuple)) or not arms:
        raise TestError("a test needs at least one model")
    if len(arms) > MAX_ARMS:
        raise TestError("a test can have at most %d models" % MAX_ARMS)
    merged_arms = []
    for arm in arms:
        if not isinstance(arm, dict) or not arm.get("model"):
            raise TestError("every model of a test needs a model uid")
        model = _state(paths.models, arm["model"], "model")
        host = host_of(hosts, model)
        merged = dict(host.default_settings(model["model"]))
        merged.update(model.get("defaults") or {})
        merged.update(arm.get("settings") or {})
        merged_arms.append({"model": arm["model"], "settings": merged})
    _state(paths.prompts, prompt_uid, "prompt")
    passages = records.read_state(paths.passages)[0]
    if not passage_uids:
        raise TestError("a test needs at least one passage")
    for uid in passage_uids:
        if uid not in passages or passages[uid].get("deleted"):
            raise TestError("unknown passage %s" % uid)
    repeats = int(repeats)
    if repeats < 1:
        raise TestError("repeats must be at least 1")
    return records.add_test(paths, next_name(paths), None, None, prompt_uid, passage_uids, repeats,
                            arms=merged_arms)


def request_name(test, arm, passage_name, repeat):
    """"12.A.1" for a one-arm test, "12.m2.A.1" (arm index + 1) for several arms."""
    if len(records.arms_of(test)) > 1:
        return "%s.m%d.%s.%d" % (test["name"], arm + 1, passage_name, repeat)
    return "%s.%s.%d" % (test["name"], passage_name, repeat)


def expand(test, passages):
    """[{"name", "arm", "passage", "repeat"}, ...] of a test state: arms x passages x repeats.

    `passages` = uid -> passage state.
    """
    out = []
    for arm in range(len(records.arms_of(test))):
        for puid in test["passages"]:
            for r in range(1, int(test.get("repeats", 1)) + 1):
                out.append({"name": request_name(test, arm, passages[puid]["name"], r), "arm": arm,
                            "passage": puid, "repeat": r})
    return out


def pending(paths, test_uid):
    """Work still to do for a test: planned requests without a final result, then reruns of cut ones."""
    test = _state(paths.tests_file, test_uid, "test")
    passages = records.read_state(paths.passages)[0]
    reqs = records.requests_state(paths, test_uid)
    done = {r.get("name") for r in reqs.values() if r.get("status") in FINAL}
    items = [i for i in expand(test, passages) if i["name"] not in done]
    for old_uid, new_max in (test.get("rerun_cut") or {}).items():
        old = reqs.get(old_uid)
        if old is None:
            continue
        taken = any(r.get("replaces") == old_uid and r.get("status") in FINAL for r in reqs.values())
        if not taken:
            items.append({"name": old["name"], "arm": old.get("arm") or 0, "passage": old["passage"],
                          "repeat": old["repeat"], "replaces": old_uid, "max_tokens": new_max,
                          "builder": old.get("builder"), "settings_sent": old.get("settings_sent")})
    return items


def recover_lost(paths):
    """After a restart: every request whose last status is "sent" becomes "lost". Returns the count."""
    count = 0
    tests = records.read_state(paths.tests_file)[0]
    for test_uid in tests:
        if not paths.requests_file(test_uid).exists():
            continue
        for uid, req in records.requests_state(paths, test_uid).items():
            if req.get("status") == "sent":
                records.set_result(paths, test_uid, uid, "lost", error="interrupted: no answer was recorded")
                count += 1
    return count


# ---------------------------------------------------------------- one request

class Prepared:
    """A request whose "sent" line is written: what the call needs and what the result line needs."""

    def __init__(self, test_uid, uid, host, model, cfg_settings, system, user, item):
        self.test_uid, self.uid, self.host, self.model = test_uid, uid, host, model
        self.settings, self.system, self.user, self.item = cfg_settings, system, user, item


def begin(paths, hosts, test_uid, item):
    """Write the "sent" line (BEFORE the call) and return what is needed to call the host."""
    test = _state(paths.tests_file, test_uid, "test")
    arm = int(item.get("arm") or 0)
    arms = records.arms_of(test)
    if arm >= len(arms):
        raise TestError("test %s has no model number %d" % (test["name"], arm + 1))
    model = _state(paths.models, arms[arm]["model"], "model")
    host = host_of(hosts, model)
    prompt = _state(paths.prompts, test["prompt"], "prompt")
    passage = _state(paths.passages, item["passage"], "passage")
    build = builders.get_builder(item.get("builder") or builders.BUILDER)
    split = records.read_split(paths, passage["text"], passage["text_v"])
    if split is None:
        raise TestError("text %s v%s has no split" % (passage["text"], passage["text_v"]))
    system, user, sha = build(prompt["text"], passage, split)
    settings = dict(item.get("settings_sent") or arms[arm]["settings"])
    if item.get("max_tokens") is not None:
        key, _cap = token_key(host)
        if key:
            settings[key] = item["max_tokens"]
    fields = {"name": item["name"], "passage": item["passage"], "repeat": item["repeat"], "host": host.id,
              "model": model["model"], "settings_sent": settings,
              "request": {"system": system, "user": user}, "sha_passage": sha,
              "builder": item.get("builder") or builders.BUILDER}
    uid = records.add_sent(paths, test_uid, fields["name"], fields["passage"], fields["repeat"], fields["host"],
                           fields["model"], settings, fields["request"], sha, fields["builder"], arm)
    if item.get("replaces"):
        records.set_line(paths.requests_file(test_uid), uid, {"replaces": item["replaces"]})
    return Prepared(test_uid, uid, host, model["model"], settings, system, user, item)


def reply_split(text):
    return [splitter.split_paragraph(p) for p in records.paragraphs(text)]


def classify(reply):
    """Status of an answer: cut (finish "length"), empty (no text), else ok."""
    if reply.finish == "length":
        return "cut"
    if not (reply.text or "").strip():
        return "empty"
    return "ok"


def complete(paths, prep, reply, retries=0):
    """Result line of an answer. Returns the status."""
    status = classify(reply)
    text = reply.text or ""
    records.set_result(
        paths, prep.test_uid, prep.uid, status, request=reply.request, reply=text,
        reply_split=reply_split(text), finish=reply.finish, tokens_in=reply.tokens_in,
        tokens_out=reply.tokens_out, tokens_reasoning=reply.tokens_reasoning, neurons=reply.neurons,
        ms=reply.ms, retries=retries, model_version=reply.model_version, response_raw=reply.response_raw)
    return status


def fail(paths, prep, error, retries=0, ms=None):
    """Result line "error" (the request is final; the test goes on)."""
    records.set_result(paths, prep.test_uid, prep.uid, "error", error=str(error), retries=retries, ms=ms)


def abandon(paths, prep, reason, retries=0):
    """The request was not answered and is not final: "lost", it will be run again as a new request."""
    records.set_result(paths, prep.test_uid, prep.uid, "lost", error=str(reason), retries=retries)


def run_request(paths, hosts, cfg, test_uid, item):
    """begin + one host call + result line. A host error is written as "error" and re-raised."""
    from ...hosts.base import HostError
    prep = begin(paths, hosts, test_uid, item)
    try:
        reply = prep.host.send(cfg, prep.model, prep.settings, prep.system, prep.user)
    except HostError as exc:
        fail(paths, prep, exc)
        raise
    return complete(paths, prep, reply)


# ---------------------------------------------------------------- rerun of cut requests

def rerun_cut(paths, hosts, test_uid, max_tokens=None):
    """Plan new requests for the cut ones of a test (they run when the test is queued and continued).

    Each keeps its own settings_sent with the token key raised to `max_tokens` (default: twice its own),
    capped by the host's maximum. Returns the uids of the cut requests that will be replaced.
    """
    test = _state(paths.tests_file, test_uid, "test")
    arms = records.arms_of(test)
    keys = []  # per arm: (token key, cap) of the host of its model
    for arm in arms:
        host = host_of(hosts, _state(paths.models, arm["model"], "model"))
        keys.append(token_key(host))
    if all(key is None for key, _cap in keys):
        raise TestError("no host of this test has an output-token setting")
    reqs = records.requests_state(paths, test_uid)
    replaced = {r.get("replaces") for r in reqs.values() if r.get("replaces")}
    plan = dict(test.get("rerun_cut") or {})
    chosen = []
    for uid, req in reqs.items():
        if req.get("status") != "cut" or uid in replaced or uid in plan:
            continue
        builders.get_builder(req.get("builder") or builders.BUILDER)  # refuses an unknown builder
        arm = int(req.get("arm") or 0)
        key, cap = keys[arm] if arm < len(keys) else (None, None)
        if key is None:
            continue
        current = int((req.get("settings_sent") or {}).get(key) or 0)
        new = int(max_tokens) if max_tokens else current * 2
        if cap:
            new = min(new, int(cap))
        if new <= current:
            continue
        plan[uid] = new
        chosen.append(uid)
    if not chosen:
        raise TestError("no cut request can get more room (none cut, or already at the maximum)")
    records.set_line(paths.tests_file, test_uid, {"rerun_cut": plan})
    return chosen
