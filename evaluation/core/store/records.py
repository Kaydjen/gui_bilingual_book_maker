"""Typed helpers over the append-only files of private/.

Every line: {"v":1,"uid":...,"at":...,"op":...,<fields>}. State of a uid is the
fold of its lines in file order: later fields win, `retire`/`restore` flip
`retired`, `delete` sets `deleted` (+ `reason`); history stays in the file.
Nothing here removes, renames or rewrites a file.
"""
import json
import re
import time
from collections import OrderedDict

from . import jsonl
from .hashing import sha256_text, sha256_file
from .ids import new_ulid
from .schema import SCHEMA_VERSION, upgrade_line, SchemaError

OPS = ("add", "set", "retire", "restore", "delete", "undelete", "move", "replace")
LABELS = ("private", "public")
MARK_VALUES = ("better", "worse", "none")
PAIR_SCORES = (-2, -1, 0, 1, 2)
GRADES = (-1, 0, 1, None)
RANKS = ("best", "worst", None)
REFERENCE = "reference"   # `b` of a comparison with the reference text
TEST_STATES = ("new", "queued", "running", "paused", "done", "failed")
RESULT_STATUSES = ("ok", "cut", "empty", "error", "lost")
DICT_MERGE_FIELDS = ("notes",)
BUILDER_DEFAULT = "e0-builder@1"


class HashMismatch(ValueError):
    """A text file on disk no longer matches the hash recorded for it."""


def now_iso():
    t = time.time()
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % int((t % 1) * 1000)


def make_line(op, uid=None, **fields):
    if op not in OPS:
        raise ValueError("unknown op %r" % (op,))
    line = {"v": SCHEMA_VERSION, "uid": uid or new_ulid(), "at": now_iso(), "op": op}
    for key in ("v", "uid", "at", "op"):
        if key in fields:
            raise ValueError("field %r is reserved" % key)
    line.update(fields)
    return line


def append_op(path, op, uid=None, **fields):
    line = make_line(op, uid, **fields)
    jsonl.append_line(path, line)
    return line


def add_line(path, fields, uid=None):
    return append_op(path, "add", uid, **fields)


def set_line(path, uid, fields):
    return append_op(path, "set", uid, **fields)


def retire_line(path, uid, reason=""):
    return append_op(path, "retire", uid, reason=reason)


def restore_line(path, uid):
    return append_op(path, "restore", uid)


def delete_line(path, uid, reason):
    return append_op(path, "delete", uid, reason=reason)


def undelete_line(path, uid):
    return append_op(path, "undelete", uid)


def move_line(path, uid, fields):
    return append_op(path, "move", uid, **fields)


def replace_line(path, uid, fields):
    return append_op(path, "replace", uid, **fields)


# ---------------------------------------------------------------- reading

def load_lines(path):
    """Read a file, upgrade each line in memory. Unusable lines become problems."""
    res = jsonl.read_lines(path)
    records = []
    problems = list(res.problems)
    for rec in res.records:
        try:
            records.append(upgrade_line(rec))
        except SchemaError:
            problems.append(jsonl.Problem(0, "schema", json.dumps(rec, ensure_ascii=False)))
    return jsonl.ReadResult(records, problems)


def fold(lines):
    """uid -> state dict, in order of first appearance."""
    states = OrderedDict()
    for line in lines:
        uid = line.get("uid")
        if not uid:
            continue
        st = states.get(uid)
        if st is None:
            st = states[uid] = {"uid": uid, "created_at": line.get("at"), "retired": False,
                                "deleted": False, "lines": 0}
        st["lines"] += 1
        st["updated_at"] = line.get("at")
        op = line.get("op")
        if op == "retire":
            st["retired"] = True
        elif op == "restore":
            st["retired"] = False
        elif op == "delete":
            st["deleted"] = True
        elif op == "undelete":
            st["deleted"] = False
            st.pop("reason", None)
        for key, value in line.items():
            if key in ("v", "uid", "at", "op"):
                continue
            if key in DICT_MERGE_FIELDS and isinstance(value, dict) and isinstance(st.get(key), dict):
                st[key] = dict(st[key], **value)
            else:
                st[key] = value
    return states


def read_state(path):
    """(states by uid, problems) of one file."""
    res = load_lines(path)
    return fold(res.records), res.problems


# ---------------------------------------------------------------- text normalisation

def paragraphs(text):
    """Paragraphs of a text: blank-line separated, trimmed, no empty ones."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return [p.strip() for p in re.split(r"\n[ \t]*\n", text) if p.strip()]


def normalize_text(text):
    """File form of a text: paragraphs joined by one empty line, LF, final newline."""
    paras = paragraphs(text)
    return "\n\n".join(paras) + "\n" if paras else ""


# ---------------------------------------------------------------- models, prompts

def add_model(paths, name, host, model, defaults=None, limits=None):
    return add_line(paths.models, {"name": name, "host": host, "model": model,
                                   "defaults": defaults or {}, "limits": limits or {}})["uid"]


def set_model_limits(paths, uid, limits):
    return set_line(paths.models, uid, {"limits": limits})


def add_prompt(paths, name, text, from_uid=None):
    return add_line(paths.prompts, {"name": name, "from": from_uid, "text": text})["uid"]


# ---------------------------------------------------------------- texts

def _check_label(label):
    if label not in LABELS:
        raise ValueError("label must be one of %r" % (LABELS,))


def _write_version(paths, uid, version, source, reference, split):
    src, ref = normalize_text(source), normalize_text(reference)
    vdir = paths.version_dir(uid, version)
    jsonl.create_new_file(vdir / "source.txt", src.encode("utf-8"))
    jsonl.create_new_file(vdir / "reference.txt", ref.encode("utf-8"))
    if split is not None:
        body = dict({"v": 1}, **split)
        jsonl.create_new_file(vdir / "split.json",
                              (json.dumps(body, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    return sha256_text(src), sha256_text(ref)


META_FIELDS = ("source_author", "source_links", "reference_author", "reference_links")


def clean_meta(meta):
    """Only the known author / links fields, checked: author = text, links = list of texts (blanks dropped)."""
    out = {}
    for key, value in (meta or {}).items():
        if key not in META_FIELDS:
            raise ValueError("unknown field %r" % (key,))
        if key.endswith("_author"):
            if value is None:
                value = ""
            if not isinstance(value, str):
                raise ValueError("%s must be text" % key)
            out[key] = value.strip()
        else:
            if value is None:
                value = []
            if not isinstance(value, (list, tuple)) or not all(isinstance(x, str) for x in value):
                raise ValueError("%s must be a list of links" % key)
            out[key] = [x.strip() for x in value if x.strip()]
    return out


def add_text(paths, name, src_lang, tgt_lang, source, reference, label_source="private",
             label_reference="private", split=None, origin="", meta=None):
    """Create a text (version 1). Files first, then the record. Returns the uid.

    `meta` = optional author / links of each half (`META_FIELDS`)."""
    _check_label(label_source)
    _check_label(label_reference)
    meta = clean_meta(meta)
    uid = new_ulid()
    sha_s, sha_r = _write_version(paths, uid, 1, source, reference, split)
    add_line(paths.text_file(uid), dict({"name": name, "src_lang": src_lang, "tgt_lang": tgt_lang,
                                         "label_source": label_source, "label_reference": label_reference,
                                         "version": 1, "sha_source": sha_s, "sha_reference": sha_r,
                                         "origin": origin}, **meta), uid=uid)
    return uid


def set_text_meta(paths, uid, meta):
    """Change author / links of a text (only the fields given)."""
    meta = clean_meta(meta)
    if not meta:
        raise ValueError("nothing to change")
    return set_line(paths.text_file(uid), uid, meta)


def add_text_version(paths, uid, source, reference, split=None, origin=None):
    """A change of a text is a new version. Returns the new version number."""
    state = read_state(paths.text_file(uid))[0].get(uid)
    if state is None:
        raise KeyError("unknown text %s" % uid)
    version = state["version"] + 1
    sha_s, sha_r = _write_version(paths, uid, version, source, reference, split)
    fields = {"version": version, "sha_source": sha_s, "sha_reference": sha_r}
    if origin is not None:
        fields["origin"] = origin
    set_line(paths.text_file(uid), uid, fields)
    return version


def set_text_label(paths, uid, half, label):
    if half not in ("source", "reference"):
        raise ValueError("half must be 'source' or 'reference'")
    _check_label(label)
    return set_line(paths.text_file(uid), uid, {"label_" + half: label})


def text_versions(paths, uid):
    """{version: {"sha_source":..., "sha_reference":...}} from the history lines."""
    out = {}
    for line in load_lines(paths.text_file(uid)).records:
        if "version" in line:
            entry = out.setdefault(line["version"], {})
            for key in ("sha_source", "sha_reference"):
                if key in line:
                    entry[key] = line[key]
    return out


def verify_text_version(paths, uid, version=None):
    """Raise HashMismatch if a text file differs from its recorded hash."""
    versions = text_versions(paths, uid)
    version = version if version is not None else max(versions)
    for half in ("source", "reference"):
        want = versions[version].get("sha_" + half)
        have = sha256_file(paths.version_dir(uid, version) / (half + ".txt"))
        if want != have:
            raise HashMismatch("%s v%d %s changed on disk" % (uid, version, half))
    return True


def read_text_half(paths, uid, version, half, check=True):
    """Text of one half; refuses a file whose hash differs from the record."""
    path = paths.version_dir(uid, version) / (half + ".txt")
    want = text_versions(paths, uid)[version].get("sha_" + half)
    if check and want is not None and sha256_file(path) != want:
        raise HashMismatch("%s v%d %s changed on disk" % (uid, version, half))
    return path.read_text(encoding="utf-8")


def read_split(paths, uid, version):
    path = paths.version_dir(uid, version) / "split.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def texts_state(paths):
    """uid -> state for every text folder (text.jsonl of each)."""
    out = OrderedDict()
    if not paths.texts_dir.is_dir():
        return out
    for d in sorted(p for p in paths.texts_dir.iterdir() if p.is_dir()):
        st = read_state(d / "text.jsonl")[0].get(d.name)
        if st is not None:
            out[d.name] = st
    return out


# ---------------------------------------------------------------- manual sentence matching

def add_alignment(paths, text_uid, version, p, src, ref):
    """One matched group of a paragraph: sentences src[0]..src[1] of the source are the translation of
    ref[0]..ref[1] of the reference (1-based, inclusive). Undo = `delete_line` on the returned uid."""
    return add_line(paths.alignments_file(text_uid), {"text": text_uid, "version": version, "p": p,
                                                      "src": list(src), "ref": list(ref)})["uid"]


def live_alignments(paths, text_uid):
    """Live groups of a text: [{"uid","version","p","src","ref"}] in file order (deleted ones are left out)."""
    out = []
    for st in read_state(paths.alignments_file(text_uid))[0].values():
        if st.get("deleted") or st.get("op") == "delete" or "p" not in st:
            continue
        out.append({"uid": st["uid"], "version": st.get("version"), "p": st.get("p"),
                    "src": list(st.get("src") or []), "ref": list(st.get("ref") or [])})
    return out


def groups_by_paragraph(groups, version):
    """{paragraph number: [{"uid","src","ref"}, ...]} of the groups of one text version, ordered by source."""
    out = {}
    for g in groups:
        if g["version"] == version:
            out.setdefault(g["p"], []).append({"uid": g["uid"], "src": g["src"], "ref": g["ref"]})
    for items in out.values():
        items.sort(key=lambda x: x["src"][0])
    return out


# ---------------------------------------------------------------- model availability checks

def add_model_check(paths, host, results, ok, error=""):
    """One finished run of the availability check of a host's models. `results` = {model: state}."""
    return add_line(paths.model_checks, {"host": host, "results": dict(results), "ok": bool(ok),
                                         "error": error or ""})["uid"]


def model_check_runs(paths, host):
    """The runs of one host, oldest first: [{"at","results","ok","error"}]."""
    return [{"at": st.get("created_at"), "results": st.get("results") or {}, "ok": bool(st.get("ok")),
             "error": st.get("error") or ""}
            for st in read_state(paths.model_checks)[0].values() if st.get("host") == host]


# ---------------------------------------------------------------- passages

def add_passage(paths, name, title, text_uid, text_v, sentences, from_uid=None):
    return add_line(paths.passages, {"name": name, "title": title, "from": from_uid, "text": text_uid,
                                     "text_v": text_v, "sentences": list(sentences),
                                     "retired": False})["uid"]


# ---------------------------------------------------------------- experiment, tests

def set_experiment(paths, **fields):
    states = read_state(paths.experiment_file)[0]
    if not states:
        return add_line(paths.experiment_file, fields)["uid"]
    uid = next(iter(states))
    set_line(paths.experiment_file, uid, fields)
    return uid


def add_test(paths, name, model, settings, prompt, passages, repeats=1, arms=None):
    """A new test line. `arms` = [{"model", "settings"}, ...]; without it one arm is made of `model`/`settings`."""
    if arms is None:
        arms = [{"model": model, "settings": settings}]
    return add_line(paths.tests_file, {"name": name, "arms": [dict(a) for a in arms],
                                       "prompt": prompt, "passages": list(passages),
                                       "repeats": repeats, "state": "new", "notes": {}})["uid"]


def arms_of(test):
    """Arms of a test state: [{"model", "settings"}, ...]. An old line (top-level model + settings,
    no arms) reads as one arm; the file is not changed."""
    arms = test.get("arms")
    if arms:
        return [{"model": a.get("model"), "settings": a.get("settings") or {}} for a in arms]
    return [{"model": test.get("model"), "settings": test.get("settings") or {}}]


def set_test_state(paths, uid, state):
    if state not in TEST_STATES:
        raise ValueError("unknown test state %r" % (state,))
    return set_line(paths.tests_file, uid, {"state": state})


def set_test_note(paths, uid, field, text):
    return set_line(paths.tests_file, uid, {"notes": {field: text}})


# ---------------------------------------------------------------- requests, marks

def add_sent(paths, test_uid, name, passage, repeat, host, model, settings_sent, request,
             sha_passage, builder=BUILDER_DEFAULT, arm=0):
    """The "sent" line, written BEFORE the API call. Returns the request uid."""
    return add_line(paths.requests_file(test_uid), {
        "name": name, "passage": passage, "repeat": repeat, "host": host, "model": model,
        "settings_sent": settings_sent, "builder": builder, "request": request,
        "sha_passage": sha_passage, "status": "sent", "arm": arm})["uid"]


def set_result(paths, test_uid, request_uid, status, **fields):
    if status not in RESULT_STATUSES:
        raise ValueError("unknown result status %r" % (status,))
    return set_line(paths.requests_file(test_uid), request_uid, dict(fields, status=status))


def requests_state(paths, test_uid):
    return read_state(paths.requests_file(test_uid))[0]


def request_counts(requests):
    """{"sent","answered","failed"} of the folded requests of a test: one count per request uid (a retry inside
    a request does not make another one). answered = ok, cut or empty; failed = error or lost."""
    sent = answered = failed = 0
    for st in requests.values():
        if st.get("deleted") or not st.get("status"):
            continue
        sent += 1
        if st["status"] in ("ok", "cut", "empty"):
            answered += 1
        elif st["status"] in ("error", "lost"):
            failed += 1
    return {"sent": sent, "answered": answered, "failed": failed}


def add_mark(paths, test_uid, request, unit, anchor, value, vs="reference", comment=""):
    if unit not in ("s", "p"):
        raise ValueError("unit must be 's' or 'p'")
    if value not in MARK_VALUES:
        raise ValueError("value must be one of %r" % (MARK_VALUES,))
    return add_line(paths.marks_file(test_uid), {"request": request, "unit": unit, "anchor": anchor,
                                                 "value": value, "vs": vs, "comment": comment})["uid"]


def marks_state(paths, test_uid):
    return read_state(paths.marks_file(test_uid))[0]


def replaced_uids(requests):
    """Uids of requests superseded by a rerun (another request names them in `replaces`)."""
    return {r.get("replaces") for r in requests.values() if r.get("replaces")}


def live_request_uids(requests):
    """Requests of a test that count for ratings: not deleted and not replaced by a rerun."""
    gone = replaced_uids(requests)
    return {uid for uid, r in requests.items() if not r.get("deleted") and uid not in gone}


def add_grade(paths, test_uid, request, unit, anchor, grade, rank=None, comment=""):
    """One line of the grade history of a reply. The latest line per (request, unit, anchor) is the
    reply's own state; which rank counts is decided when reading (see ratings.py)."""
    if unit not in ("s", "p"):
        raise ValueError("unit must be 's' or 'p'")
    if grade not in GRADES or isinstance(grade, bool):
        raise ValueError("grade must be one of %r" % (GRADES,))
    if rank not in RANKS:
        raise ValueError("rank must be one of %r" % (RANKS,))
    if rank == "best":
        grade = 1
    elif rank == "worst":
        grade = -1
    if not isinstance(comment, str):
        raise ValueError("comment must be text")
    return add_line(paths.grades_file(test_uid), {"request": request, "unit": unit, "anchor": anchor,
                                                  "grade": grade, "rank": rank, "comment": comment})["uid"]


def add_pair(paths, test_uid, a, b, unit, anchor, score, blind=False):
    """Comparison of reply `a` (of this test) against `b` = a request uid (same or another test) or
    "reference"; positive score = `a` is better."""
    if unit not in ("s", "p"):
        raise ValueError("unit must be 's' or 'p'")
    if isinstance(score, bool) or score not in PAIR_SCORES:
        raise ValueError("score must be one of %r" % (PAIR_SCORES,))
    return add_line(paths.pairs_file(test_uid), {"a": a, "b": b, "unit": unit, "anchor": anchor,
                                                 "score": score, "blind": bool(blind)})["uid"]


def pairs_state(paths, test_uid):
    return read_state(paths.pairs_file(test_uid))[0]


# ---------------------------------------------------------------- journal, queue

def journal(paths, test_uid, event, detail=""):
    return add_line(paths.journal, {"test": test_uid, "event": event, "detail": detail})["uid"]


def fail_test(paths, test_uid, error):
    """Turn a write error into state "failed" + a journal line.

    Never raises: returns the list of steps that could not be written, so the
    caller can still show the failure in memory.
    """
    lost = []
    for what, action in (("journal", lambda: journal(paths, test_uid, "write_error", str(error))),
                         ("state", lambda: set_test_state(paths, test_uid, "failed"))):
        try:
            action()
        except (OSError, ValueError):
            lost.append(what)
    return lost


def queue_add(paths, test_uid):
    return add_line(paths.queue, {"test": test_uid})["uid"]


def queue_move(paths, test_uid, after=None):
    """Move a test behind `after` (a test uid) or to the front (None)."""
    return move_line(paths.queue, new_ulid(), {"test": test_uid, "after": after})["uid"]


def queue_remove(paths, test_uid):
    return append_op(paths.queue, "delete", None, test=test_uid, reason="removed")["uid"]


def live_queue(paths):
    """Replay queue.jsonl into the list of test uids still waiting."""
    order = []
    for line in load_lines(paths.queue).records:
        test = line.get("test")
        op = line.get("op")
        if op == "add":
            if test not in order:
                order.append(test)
        elif op == "delete":
            order = [t for t in order if t != test]
        elif op == "move" and test in order:
            order = [t for t in order if t != test]
            after = line.get("after")
            order.insert(order.index(after) + 1 if after in order else 0, test)
    return order
