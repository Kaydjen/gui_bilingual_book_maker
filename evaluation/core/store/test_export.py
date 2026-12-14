"""Download of one test: its ratings and comments without any text, or everything of it in one archive.

`export_data` = one JSON file built from an allow-list of fields: the test, its prompt, passage titles and
sentence ids, numbers of every request, grades, comparisons, old marks, the owner's own comments and notes,
ids of hand-matched groups. No source, reference, reply, request body, raw response or split text is copied.

`export_all` = a zip: `test.json` (the same content plus the texts, every reply with the request body and the raw
response, the split) and `raw/` = byte copies of the stored files, laid out like private/ (a history file holds
only the lines of this test and of the records it uses). Nothing is written to the store; a deleted test is
exportable.
"""
import io
import json
import re
import time
import unicodedata
import zipfile

from . import ratings, records
from .export import NUMBERS_ONLY

FORMAT_VERSION = 1
KINDS = ("data", "all")
TEST_FILES = ("requests", "grades", "pairs", "marks")
# fields of a request that go into the data export (numbers and ids only)
REQUEST_FIELDS = tuple(k for k in NUMBERS_ONLY if k not in ("v", "at", "op"))
# fields of a folded request left out of the "all" export (bookkeeping of the fold)
FOLD_ONLY = ("lines", "retired", "updated_at")
ZIP_ROOT_FILE = "test.json"


class UnknownTest(LookupError):
    """No test with this uid in the store."""


def _now():
    t = time.time()
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % int((t % 1) * 1000)


def _dump(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _lines_of(path, keep):
    """Raw bytes (line ends kept) of the lines of a JSONL file for which keep(record) is true."""
    if not path.is_file():
        return b""
    out = []
    for raw in path.read_bytes().splitlines(keepends=True):
        try:
            rec = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
        if isinstance(rec, dict) and keep(rec):
            out.append(raw if raw.endswith(b"\n") else raw + b"\n")
    return b"".join(out)


def _state(path, uid):
    return records.read_state(path)[0].get(uid)


def _find_test(paths, test_uid):
    st = _state(paths.tests_file, test_uid) if test_uid else None
    if st is None:
        raise UnknownTest("unknown test %s" % test_uid)
    return st


def _sentence_list(split_half):
    """[[sentences of paragraph 1], ...] -> [{"id": "p1.s1", "text": ...}, ...]."""
    return [{"id": "p%d.s%d" % (p, s), "text": text}
            for p, para in enumerate(split_half or [], 1) for s, text in enumerate(para, 1)]


def _read_half(paths, uid, version, half):
    try:
        return records.read_text_half(paths, uid, version, half, check=False)
    except (OSError, KeyError, ValueError):
        return ""


def _split_of(paths, uid, version):
    """The stored split of a text version; an old text without one reads as one sentence per paragraph."""
    try:
        split = records.read_split(paths, uid, version)
    except (OSError, ValueError):
        split = None
    if split:
        return split
    return {"splitter": None,
            "source": [[p] for p in records.paragraphs(_read_half(paths, uid, version, "source"))],
            "reference": [[p] for p in records.paragraphs(_read_half(paths, uid, version, "reference"))]}


def _paragraph_of(sid):
    m = re.match(r"p(\d+)", sid or "")
    return int(m.group(1)) if m else None


class _Facts:
    """What one test touches, read once."""

    def __init__(self, paths, test_uid):
        self.paths = paths
        self.uid = test_uid
        self.test = _find_test(paths, test_uid)
        self.arms = records.arms_of(self.test)
        self.models = records.read_state(paths.models)[0]
        self.prompt_uid = self.test.get("prompt")
        self.prompt = records.read_state(paths.prompts)[0].get(self.prompt_uid)
        passages = records.read_state(paths.passages)[0]
        self.passages = [passages.get(u) or {"uid": u, "missing": True} for u in self.test.get("passages") or []]
        self.requests = records.requests_state(paths, test_uid)
        self.replaced = records.replaced_uids(self.requests)
        self.texts = records.texts_state(paths)
        # (text uid, version) of every passage in use, in order of first use
        self.used = []
        for p in self.passages:
            key = (p.get("text"), p.get("text_v"))
            if p.get("text") and key not in self.used:
                self.used.append(key)

    def model_uids(self):
        out = []
        for a in self.arms:
            if a.get("model") and a["model"] not in out:
                out.append(a["model"])
        return out


def _model_entry(facts, uid):
    st = facts.models.get(uid) or {}
    return {"uid": uid, **{k: st.get(k) for k in ("name", "host", "model", "defaults", "limits")}}


def _passage_entry(facts, p):
    if p.get("missing"):
        return {"uid": p["uid"], "missing": True}
    ids = list(p.get("sentences") or [])
    text = facts.texts.get(p.get("text")) or {}
    return {"uid": p["uid"], "name": p.get("name"), "title": p.get("title"), "from": p.get("from"),
            "text": p.get("text"), "text_name": text.get("name"), "text_version": p.get("text_v"),
            "sentence_ids": ids, "sentence_count": len(ids),
            "paragraphs": sorted({_paragraph_of(i) for i in ids if _paragraph_of(i)})}


def _request_numbers(facts, uid, st):
    out = {"uid": uid}
    for key in REQUEST_FIELDS:
        if key != "uid" and key in st:
            out[key] = st[key]
    out["arm"] = int(st.get("arm") or 0)
    out["created_at"] = st.get("created_at")
    out["deleted"] = bool(st.get("deleted"))
    out["replaced"] = uid in facts.replaced
    return out


def _request_full(facts, uid, st):
    out = {k: v for k, v in st.items() if k not in FOLD_ONLY}
    out["arm"] = int(st.get("arm") or 0)
    out["replaced"] = uid in facts.replaced
    return out


def _grades(facts):
    return [{k: g.get(k) for k in ("request", "unit", "anchor", "grade", "rank", "comment")}
            for g in ratings.read_grades(facts.paths, facts.uid, facts.requests)]


def _pairs(facts):
    return [{"uid": uid, **{k: st.get(k) for k in ("a", "b", "unit", "anchor", "score", "blind")}}
            for uid, st in records.pairs_state(facts.paths, facts.uid).items() if not st.get("deleted")]


def _marks(facts):
    return [{"uid": uid, **{k: st.get(k) for k in ("request", "unit", "anchor", "value", "vs", "comment")}}
            for uid, st in records.marks_state(facts.paths, facts.uid).items() if not st.get("deleted")]


def _hand_matches(facts):
    out = []
    for text_uid, version in facts.used:
        groups = [{"uid": g["uid"], "p": g["p"], "src": g["src"], "ref": g["ref"]}
                  for g in records.live_alignments(facts.paths, text_uid) if g["version"] == version]
        if groups:
            out.append({"text": text_uid, "version": version, "groups": groups})
    return out


def _test_entry(facts):
    t = facts.test
    entry = {"uid": facts.uid, "name": t.get("name"), "state": t.get("state"), "repeats": t.get("repeats"),
             "created_at": t.get("created_at"), "deleted": bool(t.get("deleted"))}
    if t.get("deleted"):
        entry["deleted_reason"] = t.get("reason") or ""
    entry["notes"] = dict(t.get("notes") or {})
    entry["rerun_cut"] = dict(t.get("rerun_cut") or {})
    entry["arms"] = [{"arm": i, "settings": a["settings"], "model": _model_entry(facts, a["model"])}
                     for i, a in enumerate(facts.arms)]
    entry["prompt"] = ({"uid": facts.prompt_uid, "name": facts.prompt.get("name"), "text": facts.prompt.get("text")}
                       if facts.prompt else {"uid": facts.prompt_uid, "missing": True})
    return entry


def _content(facts, kind, now):
    full = kind == "all"
    doc = {"export": {"kind": kind, "format": FORMAT_VERSION, "exported_at": now, "test": facts.uid},
           "test": _test_entry(facts),
           "passages": [_passage_entry(facts, p) for p in facts.passages]}
    pick = _request_full if full else _request_numbers
    doc["requests"] = [pick(facts, uid, st) for uid, st in facts.requests.items() if st.get("status")]
    doc["grades"] = _grades(facts)
    doc["pairs"] = _pairs(facts)
    doc["marks"] = _marks(facts)
    doc["hand_matches"] = _hand_matches(facts)
    if full:
        texts = []
        for text_uid, version in facts.used:
            st = facts.texts.get(text_uid) or {}
            split = _split_of(facts.paths, text_uid, version)
            texts.append({"uid": text_uid, "name": st.get("name"), "src_lang": st.get("src_lang"),
                          "tgt_lang": st.get("tgt_lang"), "version": version, "split": split,
                          "source": _sentence_list(split.get("source")),
                          "reference": _sentence_list(split.get("reference"))})
        doc["texts"] = texts
        by_key = {(t["uid"], t["version"]): t for t in texts}
        for entry, p in zip(doc["passages"], facts.passages):
            text = by_key.get((p.get("text"), p.get("text_v")))
            if p.get("missing") or text is None:
                continue
            ids = set(p.get("sentences") or [])
            paras = {_paragraph_of(i) for i in ids}
            entry["source"] = [s for s in text["source"] if s["id"] in ids]
            entry["reference"] = [s for s in text["reference"] if _paragraph_of(s["id"]) in paras]
    return doc


def export_data(paths, test_uid, now=None):
    """JSON bytes: ratings, comments and numbers of one test, no text of any passage, reference or reply."""
    return _dump(_content(_Facts(paths, test_uid), "data", now or _now()))


# ---------------------------------------------------------------- raw copies

def _raw_files(facts):
    """{path inside raw/: bytes}, mirroring private/."""
    paths = facts.paths
    priv = paths.private
    out = {}

    def rel(path):
        return path.relative_to(priv).as_posix()

    def put(path, data):
        if data:
            out[rel(path)] = data

    for kind in TEST_FILES:
        path = getattr(paths, kind + "_file")(facts.uid)
        if path.is_file():
            put(path, path.read_bytes())
    put(paths.tests_file, _lines_of(paths.tests_file, lambda r: r.get("uid") == facts.uid))
    put(paths.journal, _lines_of(paths.journal, lambda r: r.get("test") == facts.uid))
    used_passages = {p["uid"] for p in facts.passages}
    put(paths.passages, _lines_of(paths.passages, lambda r: r.get("uid") in used_passages))
    put(paths.prompts, _lines_of(paths.prompts, lambda r: r.get("uid") == facts.prompt_uid))
    used_models = set(facts.model_uids())
    put(paths.models, _lines_of(paths.models, lambda r: r.get("uid") in used_models))
    for text_uid, version in facts.used:
        for path in (paths.text_file(text_uid), paths.alignments_file(text_uid)):
            if path.is_file():
                put(path, path.read_bytes())
        vdir = paths.version_dir(text_uid, version)
        if vdir.is_dir():
            for path in sorted(p for p in vdir.rglob("*") if p.is_file()):
                put(path, path.read_bytes())
    return out


def export_all(paths, test_uid, now=None):
    """Zip bytes: `test.json` (everything readable) and `raw/` (byte copies of the stored files)."""
    facts = _Facts(paths, test_uid)
    now = now or _now()
    stamp = time.strptime(now[:19], "%Y-%m-%dT%H:%M:%S")[:6]
    files = [(ZIP_ROOT_FILE, _dump(_content(facts, "all", now)))]
    files += [("raw/" + name, data) for name, data in sorted(_raw_files(facts).items())]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files:
            info = zipfile.ZipInfo(name, date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    return buf.getvalue()


def build(paths, test_uid, kind):
    """(bytes, content type, file name suffix) of one export kind."""
    if kind == "data":
        return export_data(paths, test_uid), "application/json; charset=utf-8", "-ratings.json"
    if kind == "all":
        return export_all(paths, test_uid), "application/zip", "-everything.zip"
    raise ValueError("kind must be one of %r" % (KINDS,))


def file_name(test_name, test_uid, suffix):
    """(ASCII-safe name, UTF-8 name) of the download: the test name as a slug (the uid when nothing is left)."""
    base = str(test_name or "").strip()
    ascii_part = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", ascii_part).strip("-.")
    return (slug or test_uid) + suffix, (base or test_uid) + suffix
