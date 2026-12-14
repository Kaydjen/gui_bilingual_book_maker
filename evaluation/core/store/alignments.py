"""Manual sentence matching: what a new group must satisfy, and when a group may be undone.

A group = source sentences src[0]..src[1] match reference sentences ref[0]..ref[1] of paragraph p of one
text version (1-based, inclusive). Groups are lines of `texts/<uid>/alignments.jsonl`; an undo is a delete line.
"""
from . import ratings, records


class AlignError(ValueError):
    """The group cannot be added or undone; the message says why."""


def _range(value, name, size):
    if (not isinstance(value, (list, tuple)) or len(value) != 2
            or any(isinstance(x, bool) or not isinstance(x, int) for x in value)):
        raise AlignError("%s must be two sentence numbers [first, last]" % name)
    a, b = value
    if a < 1 or b < a:
        raise AlignError("%s: the first sentence must be at least 1 and not after the last" % name)
    if b > size:
        raise AlignError("%s: sentence %d is not in the paragraph (it has %d)" % (name, b, size))
    return [a, b]


def check_new_group(split, live_groups, p, src, ref):
    """The cleaned (src, ref) of a new group of paragraph `p`, or AlignError.

    `split` = the split of the text version, `live_groups` = its live groups of this paragraph."""
    if isinstance(p, bool) or not isinstance(p, int) or p < 1:
        raise AlignError("p must be a paragraph number from 1")
    n_src, n_ref = len(split.get("source") or []), len(split.get("reference") or [])
    if p > n_src or p > n_ref:
        raise AlignError("paragraph %d is not on both sides of the text" % p)
    sentences_src, sentences_ref = split["source"][p - 1], split["reference"][p - 1]
    if len(sentences_src) == len(sentences_ref) and sentences_src:
        raise AlignError("paragraph %d already pairs sentence by sentence" % p)
    src = _range(src, "src", len(sentences_src))
    ref = _range(ref, "ref", len(sentences_ref))
    for g in live_groups:
        if src[0] <= g["src"][1] and g["src"][0] <= src[1]:
            raise AlignError("source sentences %d-%d are already matched" % (g["src"][0], g["src"][1]))
        if ref[0] <= g["ref"][1] and g["ref"][0] <= ref[1]:
            raise AlignError("reference sentences %d-%d are already matched" % (g["ref"][0], g["ref"][1]))
        after_src = src[0] > g["src"][1]
        after_ref = ref[0] > g["ref"][1]
        if after_src != after_ref:
            raise AlignError("the order does not fit the groups already matched (groups must not cross)")
    return src, ref


def rated_ids(paths, text_uid, version):
    """Source sentence ids of this text version that have a live grade, rank or comparison in any live test."""
    passages = records.read_state(paths.passages)[0]
    hit = set()
    for test in records.read_state(paths.tests_file)[0].values():
        if test.get("deleted"):
            continue
        reqs = records.requests_state(paths, test["uid"])

        def mine(request):
            passage = passages.get((reqs.get(request) or {}).get("passage")) or {}
            return passage.get("text") == text_uid and passage.get("text_v") == version

        for g in ratings.read_grades(paths, test["uid"], reqs):
            if g["unit"] == "s" and (g["grade"] is not None or g["rank"]) and mine(g["request"]):
                hit.add(g["anchor"])
        for c in ratings.read_comparisons(paths, test["uid"]):
            if c["unit"] == "s" and c["score"] is not None and mine(c["a"]):
                hit.add(c["anchor"])
    return hit


def check_undo(paths, text_uid, group):
    """Raise AlignError when a sentence of the group (its anchor is the first one) has a live rating."""
    ids = {"p%d.s%d" % (group["p"], j) for j in range(group["src"][0], group["src"][1] + 1)}
    if ids & rated_ids(paths, text_uid, group["version"]):
        raise AlignError("this group is already rated in a test, so it cannot be undone")
