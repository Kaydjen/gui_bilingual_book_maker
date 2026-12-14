"""Build evaluation/data/ (public data) from evaluation/private/.

Rules (see data/README.md): a half of a text (source or reference) that is not
labelled "public" never leaves private/; requests on passages of a text whose
source is private keep numbers only; comments and notes of tests that touch a
private text are dropped. Before anything is written, every sentence of the
private halves (and every reply to a private-source passage) is searched in all
exported bytes; one hit raises LeakError and data/ stays as it was.

The output is deterministic: the same private/ gives byte-identical files.
The tree is built in a temporary folder next to data/ and swapped in at the
end (this module is the only place of the store that removes or renames).
"""
import json
import os
import re
import shutil

from . import jsonl
from .ids import new_ulid
from .paths import Paths
from .records import load_lines, fold, read_state

PRIVATE_TEXT_NAME = "private text"
PRIVATE_PASSAGE_TITLE = "private passage"
MIN_SENTENCE = 25

# Fields kept on a request line whose passage belongs to a private-source text.
NUMBERS_ONLY = ("v", "uid", "at", "op", "name", "passage", "repeat", "arm", "host", "model", "settings_sent",
                "builder", "status", "finish", "tokens_in", "tokens_out", "tokens_reasoning",
                "neurons", "ms", "retries", "model_version", "replaces")

README = """# data/

Public data of the evaluation hub, generated from the private store. Do not edit by hand:
it is rebuilt by the export and a rebuild of unchanged data gives identical bytes.

Every `*.jsonl` file is append-only history: one JSON object per line with `v` (schema
version), `uid`, `at` (UTC time), `op` (add, set, retire, restore, delete, move, replace).
The latest line per `uid` is the current state.

- `models.jsonl`, `prompts.jsonl`, `passages.jsonl`: models with their limits, prompt texts, chosen passages.
- `texts/<uid>/text.jsonl`: one record per text. A text with a private half is listed as
  "private text" and has no files for that half.
- `texts/<uid>/alignments.jsonl`: sentence groups matched by hand (numbers only); present only for a text whose
  both halves are public.
- `texts/<uid>/v<N>/source.txt`, `reference.txt`: paragraphs separated by one empty line;
  `split.json`: the sentence split of the exported halves.
- `experiments/<id>/experiment.jsonl`, `tests.jsonl`, `journal.jsonl`.
- `experiments/<id>/tests/<uid>/requests.jsonl`: what was sent and what came back. For passages
  of a private source only numbers are kept (`"private": true`).
- `experiments/<id>/tests/<uid>/marks.jsonl`: old ratings; comments of tests that touch private texts are removed.
- `experiments/<id>/tests/<uid>/grades.jsonl`: grades (like / so-so / dislike) and best / worst ranks of replies;
  comments of tests that touch private texts are removed.
- `experiments/<id>/tests/<uid>/pairs.jsonl`: comparisons (-2..2) of a reply with the reference or with another reply.
"""


class LeakError(Exception):
    """Private text was found in the data about to be exported."""

    def __init__(self, leaks):
        super().__init__("export refused: %d private sentence(s) would be exported; first: %s"
                         % (len(leaks), "; ".join("%s <- %s" % (w, o) for w, o in leaks[:5])))
        self.leaks = leaks


# ---------------------------------------------------------------- helpers

def _dump(records):
    return "".join(jsonl.dumps_line(r) + "\n" for r in records).encode("utf-8")


def _sentences(text):
    """Rough sentence units used for the leak check (independent of the stored split)."""
    out = set()
    for para in re.split(r"\n\s*\n", text):
        for line in para.split("\n"):
            for s in re.split(r"(?<=[.!?\u2026\u00bb\u201d\"\u2019])\s+", line):
                s = " ".join(s.split())
                if len(s) >= MIN_SENTENCE:
                    out.add(s)
    return out


def _flatten(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _flatten(v)
    elif isinstance(value, list):
        for v in value:
            yield from _flatten(v)


def _is_private_label(label):
    return label != "public"  # missing or unknown = private


class _Context:
    def __init__(self, paths):
        self.paths = paths
        self.priv = paths.private
        self.text_halves = {}      # text uid -> (source_private, reference_private)
        self.texts = {}
        if (self.priv / "texts").is_dir():
            for d in sorted(p for p in (self.priv / "texts").iterdir() if p.is_dir()):
                st = read_state(d / "text.jsonl")[0].get(d.name, {})
                self.texts[d.name] = st
                self.text_halves[d.name] = (_is_private_label(st.get("label_source")),
                                            _is_private_label(st.get("label_reference")))
        self.passages = fold(load_lines(self.priv / "passages.jsonl").records)

    def passage_text(self, passage_uid):
        st = self.passages.get(passage_uid)
        return st.get("text") if st else None

    def passage_source_private(self, passage_uid):
        halves = self.text_halves.get(self.passage_text(passage_uid))
        return True if halves is None else halves[0]

    def passage_any_private(self, passage_uid):
        halves = self.text_halves.get(self.passage_text(passage_uid))
        return True if halves is None else any(halves)


def _versions(text_dir):
    found = []
    for d in text_dir.iterdir():
        m = re.fullmatch(r"v(\d+)", d.name)
        if d.is_dir() and m:
            found.append((int(m.group(1)), d))
    return sorted(found)


# ---------------------------------------------------------------- build

def _export_text(ctx, uid, outputs, secrets):
    text_dir = ctx.priv / "texts" / uid
    src_priv, ref_priv = ctx.text_halves[uid]
    st = ctx.texts[uid]
    lines = load_lines(text_dir / "text.jsonl").records
    out = []
    for line in lines:
        line = dict(line)
        if "label_source" in line:
            line["label_source"] = st.get("label_source", "private")
        if "label_reference" in line:
            line["label_reference"] = st.get("label_reference", "private")
        if src_priv or ref_priv:
            line["name"] = PRIVATE_TEXT_NAME
            line.pop("origin", None)
        if src_priv:
            line.pop("sha_source", None)
            line.pop("source_author", None)
            line.pop("source_links", None)
        if ref_priv:
            line.pop("sha_reference", None)
            line.pop("reference_author", None)
            line.pop("reference_links", None)
        out.append(line)
    if out:
        outputs["texts/%s/text.jsonl" % uid] = _dump(out)
    if not (src_priv or ref_priv):
        groups = load_lines(text_dir / "alignments.jsonl").records
        if groups:
            outputs["texts/%s/alignments.jsonl" % uid] = _dump(groups)
    for number, vdir in _versions(text_dir):
        rel = "texts/%s/v%d/" % (uid, number)
        split = None
        if (vdir / "split.json").is_file():
            try:
                split = json.loads((vdir / "split.json").read_text(encoding="utf-8"))
            except ValueError:
                split = None
        for half, private in (("source", src_priv), ("reference", ref_priv)):
            path = vdir / (half + ".txt")
            if not path.is_file():
                continue
            data = path.read_bytes()
            if private:
                text = data.decode("utf-8", errors="replace")
                for s in _sentences(text):
                    secrets.append((s, "%s v%d %s" % (uid, number, half)))
                if isinstance(split, dict):
                    for para in split.get(half, []) or []:
                        for s in para:
                            if isinstance(s, str) and len(s.strip()) >= MIN_SENTENCE:
                                secrets.append((" ".join(s.split()), "%s v%d %s split" % (uid, number, half)))
            else:
                outputs[rel + half + ".txt"] = data
        if isinstance(split, dict):
            kept = {k: v for k, v in split.items() if k not in ("source", "reference")}
            if not src_priv and "source" in split:
                kept["source"] = split["source"]
            if not ref_priv and "reference" in split:
                kept["reference"] = split["reference"]
            if "source" in kept or "reference" in kept:
                outputs[rel + "split.json"] = (jsonl.dumps_line(kept) + "\n").encode("utf-8")


def _export_requests(ctx, rel_dir, test_dir, outputs, secrets):
    lines = load_lines(test_dir / "requests.jsonl").records
    passage_of = {}
    for line in lines:
        if line.get("passage") and line.get("uid"):
            passage_of[line["uid"]] = line["passage"]
    out = []
    for line in lines:
        passage = line.get("passage") or passage_of.get(line.get("uid"))
        if passage is None or ctx.passage_source_private(passage):
            if isinstance(line.get("reply"), str):
                for s in _sentences(line["reply"]):
                    secrets.append((s, "reply of request %s" % line.get("uid")))
            for para in line.get("reply_split") or []:
                for s in para if isinstance(para, list) else []:
                    if isinstance(s, str) and len(s.strip()) >= MIN_SENTENCE:
                        secrets.append((" ".join(s.split()), "reply of request %s" % line.get("uid")))
            line = {k: line[k] for k in NUMBERS_ONLY if k in line}
            line["private"] = True
        out.append(line)
    if out:
        outputs[rel_dir + "requests.jsonl"] = _dump(out)


def _export_experiment(ctx, exp_dir, outputs, secrets):
    rel = "experiments/%s/" % exp_dir.name
    for name in ("experiment.jsonl", "journal.jsonl"):
        records = load_lines(exp_dir / name).records
        if records:
            outputs[rel + name] = _dump(records)
    tests = fold(load_lines(exp_dir / "tests.jsonl").records)

    def test_private(uid):
        st = tests.get(uid)
        if st is None:
            return True
        return any(ctx.passage_any_private(p) for p in st.get("passages") or [])

    records = []
    for line in load_lines(exp_dir / "tests.jsonl").records:
        if test_private(line.get("uid")):
            line = {k: v for k, v in line.items() if k != "notes"}
        records.append(line)
    if records:
        outputs[rel + "tests.jsonl"] = _dump(records)
    tests_dir = exp_dir / "tests"
    if tests_dir.is_dir():
        for tdir in sorted(p for p in tests_dir.iterdir() if p.is_dir()):
            trel = "%stests/%s/" % (rel, tdir.name)
            _export_requests(ctx, trel, tdir, outputs, secrets)
            marks = load_lines(tdir / "marks.jsonl").records
            if test_private(tdir.name):
                marks = [{k: v for k, v in m.items() if k != "comment"} for m in marks]
            if marks:
                outputs[trel + "marks.jsonl"] = _dump(marks)
            grades = load_lines(tdir / "grades.jsonl").records
            if test_private(tdir.name):
                grades = [{k: v for k, v in g.items() if k != "comment"} for g in grades]
            if grades:
                outputs[trel + "grades.jsonl"] = _dump(grades)
            pairs = load_lines(tdir / "pairs.jsonl").records
            if pairs:
                outputs[trel + "pairs.jsonl"] = _dump(pairs)


def build_outputs(paths):
    """({relative posix path: bytes}, [(secret sentence, origin)]) - nothing is written."""
    ctx = _Context(paths)
    outputs, secrets = {}, []
    for name in ("models.jsonl", "prompts.jsonl"):
        records = load_lines(ctx.priv / name).records
        if records:
            outputs[name] = _dump(records)
    passages = []
    for line in load_lines(ctx.priv / "passages.jsonl").records:
        if "title" in line and ctx.passage_source_private(line.get("uid")):
            line = dict(line, title=PRIVATE_PASSAGE_TITLE)
        passages.append(line)
    if passages:
        outputs["passages.jsonl"] = _dump(passages)
    for uid in ctx.texts:
        _export_text(ctx, uid, outputs, secrets)
    exps = ctx.priv / "experiments"
    if exps.is_dir():
        for exp_dir in sorted(p for p in exps.iterdir() if p.is_dir()):
            _export_experiment(ctx, exp_dir, outputs, secrets)
    outputs["README.md"] = README.encode("utf-8")
    return outputs, secrets


def find_leaks(outputs, secrets):
    """[(file, origin)] for every secret sentence found in any output."""
    seen = {}
    for sentence, origin in secrets:
        seen.setdefault(" ".join(sentence.split()), origin)
    leaks = []
    for rel in sorted(outputs):
        raw = outputs[rel].decode("utf-8", errors="replace")
        hay = [" ".join(raw.split())]
        if rel.endswith(".jsonl") or rel.endswith(".json"):
            leaves = []
            for line in raw.splitlines():
                try:
                    leaves.extend(_flatten(json.loads(line)))
                except ValueError:
                    pass
            hay.append("\x00".join(" ".join(x.split()) for x in leaves))
        for sentence, origin in seen.items():
            if any(sentence in h for h in hay):
                leaks.append((rel, origin))
    return leaks


# ---------------------------------------------------------------- write + swap

def _matches_disk(data_dir, outputs):
    if not data_dir.is_dir():
        return False
    on_disk = {}
    for root, _dirs, files in os.walk(data_dir):
        for f in files:
            p = os.path.join(root, f)
            on_disk[os.path.relpath(p, data_dir).replace(os.sep, "/")] = p
    if set(on_disk) != set(outputs):
        return False
    for rel, p in on_disk.items():
        with open(p, "rb") as fh:
            if fh.read() != outputs[rel]:
                return False
    return True


def export(paths=None):
    """Rebuild data/ from private/. Returns {"changed": bool, "files": [...]}.

    Raises LeakError (data/ untouched) if private text would be exported.
    """
    paths = paths or Paths()
    outputs, secrets = build_outputs(paths)
    leaks = find_leaks(outputs, secrets)
    if leaks:
        raise LeakError(leaks)
    files = sorted(outputs)
    if _matches_disk(paths.data, outputs):
        return {"changed": False, "files": files}
    token = new_ulid()
    tmp = paths.home / ("data.tmp-" + token)
    old = paths.home / ("data.old-" + token)
    try:
        for rel in files:
            target = tmp / rel
            os.makedirs(target.parent, exist_ok=True)
            with open(target, "wb") as f:
                f.write(outputs[rel])
                f.flush()
                os.fsync(f.fileno())
        if paths.data.exists():
            os.rename(paths.data, old)
        try:
            os.rename(tmp, paths.data)
        except OSError:
            if old.exists():
                os.rename(old, paths.data)
            raise
        shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"changed": True, "files": files}
