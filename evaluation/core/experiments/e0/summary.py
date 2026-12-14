"""Aggregates of E0 over plain data (no files, no server): used by the server bundle and by the static build.

Inputs are folded record states (dicts), as the bundle carries them:
  requests: list of request dicts (status, finish, ms, tokens_in/out/reasoning, neurons, passage, ...)
  marks:    list of old mark dicts (value, vs, ...), deleted ones already left out (legacy counts)
  grades:   list of resolved grade dicts (grade, rank, ...), see store/ratings.py
  comparisons: list of comparison dicts (b, score, ...); old marks are already converted into them
  passages: {passage uid: {"sentences": [...]}}
  model:    {"host", "limits": {...}}
"""

DROP_BELOW = 4000
NEURONS_DAY = 10000   # Cloudflare's free daily allocation (all models of an account share it)
FINAL = ("ok", "cut", "empty", "error")
STATUSES = ("ok", "cut", "empty", "error", "lost", "sent")
MARK_VALUES = ("better", "worse", "none")
NO_LIMIT = "no limit typed"


def _avg(values):
    return sum(values) / len(values) if values else None


def _num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _stat(requests, key):
    values = [v for v in (_num(r.get(key)) for r in requests) if v is not None]
    if not values:
        return {"avg": None, "min": None, "max": None, "sum": 0, "n": 0}
    return {"avg": sum(values) / len(values), "min": min(values), "max": max(values), "sum": sum(values),
            "n": len(values)}


def mark_counts(marks):
    """{"better": n, "worse": n, "none": n}"""
    out = {v: 0 for v in MARK_VALUES}
    for m in marks:
        if m.get("value") in out:
            out[m["value"]] += 1
    return out


GRADE_KEYS = {1: "like", 0: "so_so", -1: "dislike"}


def grade_counts(grades):
    """{"like": n, "so_so": n, "dislike": n, "best": n, "worst": n} over resolved grades."""
    out = {"like": 0, "so_so": 0, "dislike": 0, "best": 0, "worst": 0}
    for g in grades:
        key = GRADE_KEYS.get(g.get("grade"))
        if key:
            out[key] += 1
        if g.get("rank") in ("best", "worst"):
            out[g["rank"]] += 1
    return out


def score_vs_reference(comparisons):
    """{"mean": average score of the comparisons with the reference or None, "n": how many}."""
    scores = [c["score"] for c in comparisons
              if c.get("b") == "reference" and isinstance(c.get("score"), int) and not isinstance(c.get("score"), bool)]
    return {"mean": _avg(scores), "n": len(scores)}


def grades_by_key(tests, key):
    """Grade counts grouped by "model" or "prompt": `tests` = [{"model", "prompt", "grades": [...]}]."""
    groups = {}
    for t in tests:
        groups.setdefault(t.get(key), []).extend(t.get("grades") or [])
    return {uid: grade_counts(items) for uid, items in groups.items()}


def marks_by_vs(marks):
    """{vs: counts} (vs = "reference" or a test uid)."""
    groups = {}
    for m in marks:
        groups.setdefault(m.get("vs") or "reference", []).append(m)
    return {vs: mark_counts(items) for vs, items in sorted(groups.items())}


def marks_by_key(tests, key):
    """Mark counts grouped by `key` ("model" or "prompt") of the test the marks belong to.

    `tests`: [{"model":..., "prompt":..., "marks": [...]}]. Returns {uid: {"better":..,"worse":..,"none":..}}.
    """
    groups = {}
    for t in tests:
        groups.setdefault(t.get(key), []).extend(t.get("marks") or [])
    return {uid: mark_counts(items) for uid, items in groups.items()}


def capacity(requests, passages, model, limit_kind=None):
    """Sentences per day by the requests that ended with finish "stop"; cut ones (not yet replaced) are only counted."""
    limits = (model or {}).get("limits") or {}
    cut = sum(1 for r in requests if r.get("status") == "cut" and not r.get("replaced"))
    good = [r for r in requests if r.get("status") == "ok" and r.get("finish") == "stop"]
    kind = limit_kind or ("neurons_day" if (model or {}).get("host") == "cloudflare" else "requests_day")
    out = {"per_day": None, "reason": None, "drop": False, "drop_reason": None, "cut": cut,
           "counted": len(good), "kind": kind}
    if not good:
        out["reason"] = "no finished request yet"
        return out
    per_request = _avg([len(passages.get(r.get("passage"), {}).get("sentences") or []) for r in good])
    out["sentences_per_request"] = per_request
    if kind == "neurons_day":
        limit = _num(limits.get("neurons_day"))
        if limit is None:
            limit = NEURONS_DAY
        neurons = _avg([v for v in (_num(r.get("neurons")) for r in good) if v is not None])
        if not neurons:
            out["reason"] = "no neurons recorded"
        else:
            out["per_day"] = limit / neurons * per_request
    else:
        options = []
        rpd, tpd = _num(limits.get("rpd")), _num(limits.get("tpd"))
        if rpd is not None:
            options.append(rpd * per_request)
        if tpd is not None:
            totals = [sum(_num(r.get(k)) or 0 for k in ("tokens_in", "tokens_out", "tokens_reasoning")) for r in good]
            avg_tokens = _avg(totals)
            if avg_tokens:
                options.append(tpd / avg_tokens * per_request)
        if options:
            out["per_day"] = min(options)
        else:
            out["reason"] = NO_LIMIT if rpd is None and tpd is None else "no tokens recorded"
    if out["per_day"] is not None and out["per_day"] < DROP_BELOW:
        out["drop"] = True
        out["drop_reason"] = "below %d sentences a day (%d)" % (DROP_BELOW, out["per_day"])
    return out


def mixed_capacity(requests):
    """Capacity of a test with several models: not one number (see the summary of each arm)."""
    cut = sum(1 for r in requests if r.get("status") == "cut" and not r.get("replaced"))
    return {"per_day": None, "reason": "several models: see each model", "drop": False, "drop_reason": None,
            "cut": cut, "counted": 0, "kind": None}


def test_summary(requests, marks, passages, model, limit_kind=None, mixed=False, grades=None, comparisons=None):
    done = [r for r in requests if r.get("status") in FINAL]
    by_status = {s: 0 for s in STATUSES}
    for r in requests:
        if r.get("status") in by_status:
            by_status[r["status"]] += 1
    return {
        "requests": by_status,
        "ms": _stat(done, "ms"),
        "tokens_in": _stat(done, "tokens_in"),
        "tokens_out": _stat(done, "tokens_out"),
        "tokens_reasoning": _stat(done, "tokens_reasoning"),
        "neurons": _stat(done, "neurons"),
        "marks": mark_counts(marks),
        "grades": grade_counts(grades or []),
        "score_ref": score_vs_reference(comparisons or []),
        "marks_by_vs": marks_by_vs(marks),
        "capacity": mixed_capacity(requests) if mixed else capacity(requests, passages, model, limit_kind),
    }
