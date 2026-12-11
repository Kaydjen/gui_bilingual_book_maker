"""Passage helpers: names, whole-text passages, cut passages and the one-time migration.

A passage is a chosen set of source sentence ids of one text version (passages.jsonl, see records.py).
"""
from . import records


def sentence_ids(split):
    """Every source sentence id of a split, in text order: ["p1.s1", "p1.s2", "p2.s1", ...]."""
    return ["p%d.s%d" % (p, s) for p, para in enumerate(split.get("source") or [], 1)
            for s in range(1, len(para) + 1)]


def paragraph_ids(split, number):
    """Sentence ids of source paragraph `number` (from 1); empty when there is no such paragraph."""
    paras = split.get("source") or []
    if number < 1 or number > len(paras):
        return []
    return ["p%d.s%d" % (number, s) for s in range(1, len(paras[number - 1]) + 1)]


def next_name(paths):
    """Next free short name: A..Z, then A2..Z2, ..."""
    used = {st.get("name") for st in records.read_state(paths.passages)[0].values()}
    n = 0
    while True:
        name = chr(65 + n % 26) + (str(n // 26 + 1) if n >= 26 else "")
        if name not in used:
            return name
        n += 1


def cut_title(parent_title, split, ids):
    """Title of a passage cut from `parent_title`: "<parent> · ¶N" when `ids` are exactly one whole paragraph N
    of the source, else "<parent> · N sentences" ("1 sentence" for one)."""
    chosen = set(ids)
    paras = {int(i.split(".")[0][1:]) for i in chosen}
    if len(paras) == 1:
        number = next(iter(paras))
        if chosen == set(paragraph_ids(split, number)):
            return "%s · ¶%d" % (parent_title, number)
    n = len(chosen)
    return "%s · %d sentence%s" % (parent_title, n, "" if n == 1 else "s")


def texts_with_history(paths):
    """Uids of texts that have (or had) at least one passage line, deleted ones included."""
    return {st.get("text") for st in records.read_state(paths.passages)[0].values()}


def ensure_whole_passages(paths):
    """A text that NEVER had a passage line gets one passage with all its sentences (title = the text name).

    Idempotent: the passage is a real line, so the next call finds the history. A text whose passages were
    all deleted has lines (deleted), so it gets none. Returns the uids of the passages written."""
    seen = texts_with_history(paths)
    made = []
    for uid, st in records.texts_state(paths).items():
        if st.get("deleted") or uid in seen:
            continue
        version = st.get("version")
        try:
            split = records.read_split(paths, uid, version)
        except (OSError, ValueError):
            split = None
        ids = sentence_ids(split) if split else []
        if not ids:
            continue
        made.append(records.add_passage(paths, next_name(paths), st.get("name") or "", uid, version, ids))
    return made
