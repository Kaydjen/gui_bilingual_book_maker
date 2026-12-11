"""Read side of the ratings: grades (+ best / worst) and comparisons, resolved from the files of one test.

grades.jsonl is a history: the latest line per (request, unit, anchor) is that reply's own state.
One best and one worst per (passage, unit, anchor) of a test is decided HERE, at read time: among the test's live
requests the latest best line wins, the latest worst line wins, and only while it is still that reply's
own state (taking best away leaves the slot empty, it does not go back to an earlier one). Every other best line reads as grade 1 and
every other worst line as grade -1, without a rank. A rank on a request that is not live does not count.
Nothing is ever cleared by writing other lines.

Old marks (marks.jsonl) are read as comparisons with the reference: a live `better` is +1, `worse` is -1
(only when no newer pair line exists for the same request, unit, anchor and b = "reference"). Other old marks
(vs another test, or `none`) are not shown as scores. A mark comment is shown as the grade comment when the
reply has no grade comment of its own.
"""
from . import records

GRADE_NAMES = {1: "like", 0: "so_so", -1: "dislike"}
MARK_SCORE = {"better": 1, "worse": -1}


def _key(line):
    return line.get("request"), line.get("unit"), line.get("anchor")


def _slot(rank, key, requests):
    """Where one best / one worst stands: a sentence or paragraph of one passage (anchors such as "p1.s1"
    repeat in every passage, so the passage is part of the place)."""
    return rank, (requests.get(key[0]) or {}).get("passage"), key[1], key[2]


def _own_grade(line):
    """Grade of a stored line with the rank rule applied (best = 1, worst = -1)."""
    rank = line.get("rank")
    if rank == "best":
        return 1
    if rank == "worst":
        return -1
    return line.get("grade")


def read_grades(paths, test_uid, requests=None, marks=None):
    """[{"request","unit","anchor","grade","rank","comment"}] resolved for one test.

    `requests` = folded requests of the test (read when omitted); `marks` = folded old marks (read when omitted).
    Only replies with a grade, a rank or a comment are listed.
    """
    if requests is None:
        requests = records.requests_state(paths, test_uid)
    live = records.live_request_uids(requests)
    latest = {}
    wins = {}   # (rank, unit, anchor) -> (order, key) of the latest rank line of a live request
    for order, line in enumerate(records.load_lines(paths.grades_file(test_uid)).records):
        if line.get("op") != "add":
            continue
        key = _key(line)
        latest[key] = (order, line)
        rank = line.get("rank")
        if rank in ("best", "worst") and key[0] in live:
            wins[_slot(rank, key, requests)] = (order, key)
    # a rank counts only while it is the latest one given in its slot and still the reply's own state:
    # taking best away from B does not hand it back to an earlier A
    wins = {slot: (order, key) for slot, (order, key) in wins.items() if latest[key][0] == order}
    out = {}
    for key, (order, line) in latest.items():
        rank = line.get("rank")
        if rank in ("best", "worst") and wins.get(_slot(rank, key, requests), (None, None))[1] != key:
            rank = None
        elif rank not in ("best", "worst"):
            rank = None
        out[key] = {"request": key[0], "unit": key[1], "anchor": key[2], "grade": _own_grade(line),
                    "rank": rank, "comment": line.get("comment") or ""}
    # comments of old marks fill in where the reply has none
    if marks is None:
        marks = records.marks_state(paths, test_uid)
    for m in marks.values():
        if m.get("deleted") or not m.get("comment"):
            continue
        key = _key(m)
        entry = out.get(key)
        if entry is None:
            out[key] = {"request": key[0], "unit": key[1], "anchor": key[2], "grade": None, "rank": None,
                        "comment": m["comment"]}
        elif not entry["comment"]:
            entry["comment"] = m["comment"]
    return [e for e in out.values() if e["grade"] is not None or e["rank"] or e["comment"]]


def own_state(grades, request, unit, anchor):
    """The resolved entry of one reply from `read_grades`, or an empty one."""
    for e in grades:
        if (e["request"], e["unit"], e["anchor"]) == (request, unit, anchor):
            return e
    return {"request": request, "unit": unit, "anchor": anchor, "grade": None, "rank": None, "comment": ""}


def read_comparisons(paths, test_uid, pairs=None, marks=None):
    """Live comparisons of the replies of one test:
    [{"uid","test","a","b","unit","anchor","score","blind","from_mark"}].

    `b` is a request uid or "reference". Old marks are converted (see the module text); their `uid` is the
    mark's uid and `from_mark` is true."""
    if pairs is None:
        pairs = records.pairs_state(paths, test_uid)
    if marks is None:
        marks = records.marks_state(paths, test_uid)
    out = []
    newest = {}   # (a, unit, anchor) of pairs with b == reference (live or cleared) -> latest write time
    for p in pairs.values():
        if p.get("b") == records.REFERENCE:
            k = (p.get("a"), p.get("unit"), p.get("anchor"))
            newest[k] = max(newest.get(k, ""), p.get("updated_at") or "")
        if p.get("deleted"):
            continue
        out.append({"uid": p["uid"], "test": test_uid, "a": p.get("a"), "b": p.get("b"), "unit": p.get("unit"),
                    "anchor": p.get("anchor"), "score": p.get("score"), "blind": bool(p.get("blind")),
                    "from_mark": False})
    for m in marks.values():
        score = MARK_SCORE.get(m.get("value"))
        if m.get("deleted") or score is None or (m.get("vs") or records.REFERENCE) != records.REFERENCE:
            continue
        if newest.get(_key(m), "") >= (m.get("updated_at") or ""):
            continue
        out.append({"uid": m["uid"], "test": test_uid, "a": m.get("request"), "b": records.REFERENCE,
                    "unit": m.get("unit"), "anchor": m.get("anchor"), "score": score, "blind": False,
                    "from_mark": True})
    return out


def live_marks_vs_reference(marks, request, unit, anchor):
    """Live old marks of a reply against the reference (the ones a new comparison replaces)."""
    return [m for m in marks.values()
            if not m.get("deleted") and _key(m) == (request, unit, anchor)
            and (m.get("vs") or records.REFERENCE) == records.REFERENCE]
