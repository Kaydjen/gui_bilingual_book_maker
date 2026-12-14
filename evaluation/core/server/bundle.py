"""The bundle: everything the page needs, as one JSON-able dict.

    {
      "bundle_version": 1, "readonly": bool,
      "hosts":   [{"id", "title", "limit_kind", "custom_model", "settings_schema": [...],
                   "models": [{"model","name","defaults","avail": "ok"|"unknown"|null}], "models_error": str|None,
                   "check": {"state": "idle"|"queued"|"running", "at": ISO|null, "error": str|null,
                             "done": n, "total": m}   (only for a host that has an availability check, not readonly)}],
      "models":  [{"uid","name","host","model","defaults":{...},"limits":{...}}],
      "prompts": [{"uid","name","from","text"}],
      "texts":   [{"uid","name","src_lang","tgt_lang","label_source","label_reference","version","origin",
                   "source_author","source_links","reference_author","reference_links",
                   "versions": {"<n>": {"source": [paragraph], "reference": [paragraph],
                                        "split": {"splitter","source","reference"} | None,
                                        "pairs": [{"p", "pairs": [{"id","ids","source","reference"}] | "whole"}],
                                        "error": str (only when a file is unreadable)}},
                   "align": {"<version>": {"<paragraph>": [{"uid","src":[a,b],"ref":[c,d]}]}}   (live manual groups)}],
      "passages": [{"uid","name","title","from","text","text_v","sentences":[ids],"retired"}],
      "experiment": {...} | None,
      "tests":   [{"uid","name","arms":[{"model": model uid,"settings"}],"prompt","passages":[uid],"repeats","state","notes",
                   "rerun_cut": {request uid: max tokens},
                   "request_counts": {"sent","answered","failed"}   (one count per request uid; failed = error or lost),
                   "requests": [folded request lines WITHOUT response_raw, "arm" (0 when absent), plus "replaced": bool],
                   "marks":    [{"uid","request","unit","anchor","value","vs","comment"}]   (old marks, legacy),
                   "pairs":    [{"uid","a","b","unit","anchor","score","blind"}]   (raw live pair lines),
                   "grades":   [{"request","unit","anchor","grade": -1|0|1|null,"rank": "best"|"worst"|null,"comment"}]
                               (resolved: one best / worst per passage+unit+anchor among live requests; old mark comments
                               fill in empty comments),
                   "comparisons": [{"uid","test","a","b": request uid | "reference","unit","anchor","score": -2..2,
                               "blind","from_mark": bool}]  (pairs + old better/worse marks vs reference as +1 / -1),
                   "summary":  summary.test_summary(...) of the whole test (keys: requests, ms, tokens_*, neurons, marks
                               (legacy), marks_by_vs, grades {like, so_so, dislike, best, worst},
                               score_ref {mean, n}, capacity),
                   "arm_summaries": [summary.test_summary(...) of the requests and marks of each arm]}],
      "compare": {"by_model": {model uid: mark counts}, "by_prompt": {prompt uid: mark counts},
                  "grades_by_model": {model uid: grade counts}, "grades_by_prompt": {prompt uid: grade counts}},
      "queue":   [test uid]                       (absent when readonly)
      "journal": last 200 journal lines,
      "status":  {"running": {"test","request"} | null, "paused": bool, "paused_reason": str,
                  "not_pushed": int, "google_blocked_by_app": bool, "stopping": str | null,
                  "problems": [str]}                (absent when readonly)
      "problems": [str]   torn or unreadable lines found while reading
    }

Deleted records are left out. `response_raw` is not in the bundle (large): GET /api/raw?test=&request=.
A data/-shaped root (the public export) is read with readonly=True: same shape without queue and status.
"""
from ..experiments.e0 import summary
from ..store import ratings, records
from ..store.paths import Paths
from ..text import pair

BUNDLE_VERSION = 1
JOURNAL_TAIL = 200
HEAVY = ("response_raw",)


class DataPaths(Paths):
    """Paths of a data/-shaped folder: the same tree as private/, one level up."""

    @property
    def private(self):
        return self.data


def _live(states):
    return [st for st in states.values() if not st.get("deleted")]


def _read(path, problems):
    states, probs = records.read_state(path)
    for p in probs:
        problems.append("%s line %s: %s" % (path.name, p.line_no, p.kind))
    return states


def _text_versions(paths, uid, state, problems, groups):
    out = {}
    versions = records.text_versions(paths, uid)
    for n in sorted(versions):
        entry = {"source": [], "reference": [], "split": None, "pairs": []}
        for half in ("source", "reference"):
            path = paths.version_dir(uid, n) / (half + ".txt")
            if not path.exists():
                continue
            try:
                entry[half] = records.paragraphs(records.read_text_half(paths, uid, n, half))
            except (records.HashMismatch, OSError, ValueError) as exc:
                entry["error"] = str(exc)
                problems.append("text %s v%d %s: %s" % (state.get("name"), n, half, exc))
        try:
            entry["split"] = records.read_split(paths, uid, n)
        except (OSError, ValueError) as exc:
            problems.append("text %s v%d split: %s" % (state.get("name"), n, exc))
        if entry["split"]:
            entry["pairs"] = pair.pair_text(entry["split"].get("source") or [], entry["split"].get("reference") or [],
                                            records.groups_by_paragraph(groups, n))
        out[str(n)] = entry
    return out


def _texts(paths, problems):
    out = []
    for uid, st in records.texts_state(paths).items():
        if st.get("deleted"):
            continue
        item = {k: st.get(k) for k in ("uid", "name", "src_lang", "tgt_lang", "label_source", "label_reference",
                                       "version", "origin")}
        for key in records.META_FIELDS:
            item[key] = st.get(key) or ([] if key.endswith("_links") else "")
        groups = records.live_alignments(paths, uid)
        item["versions"] = _text_versions(paths, uid, st, problems, groups)
        item["align"] = {}
        for g in groups:
            item["align"].setdefault(str(g["version"]), {}).setdefault(str(g["p"]), []).append(
                {"uid": g["uid"], "src": g["src"], "ref": g["ref"]})
        for per_p in item["align"].values():
            for items in per_p.values():
                items.sort(key=lambda x: x["src"][0])
        out.append(item)
    return out


def _requests(paths, test_uid, problems):
    states = _read(paths.requests_file(test_uid), problems)
    replaced = records.replaced_uids(states)
    out = []
    for uid, r in states.items():
        item = {k: v for k, v in r.items() if k not in HEAVY}
        item["replaced"] = uid in replaced
        item["arm"] = int(item.get("arm") or 0)
        out.append(item)
    return out


def _model_entries(models, run):
    """The models of a host with the result of the last good availability check: a model the check found
    unusable ("no", "gone") is left out; one the check did not reach (new) or could not tell keeps `avail` null."""
    if run is None:
        return [dict(m, avail=None) for m in models]
    out = []
    for m in models:
        state = run["results"].get(m.get("model"))
        if state in ("no", "gone"):
            continue
        out.append(dict(m, avail=state if state in ("ok", "unknown") else None))
    return out


def _check_entry(paths, hid, running):
    runs = records.model_check_runs(paths, hid)
    good = [r for r in runs if r["ok"]]
    live = running or {}
    entry = {"state": live.get("state") or "idle", "at": good[-1]["at"] if good else None,
             "error": runs[-1]["error"] if runs and not runs[-1]["ok"] else None}
    if live.get("state") == "running":
        entry["done"], entry["total"] = live.get("done", 0), live.get("total", 0)
    return entry, (good[-1] if good else None)


def _host_entries(paths, hosts, host_models, used_hosts, checks=None):
    out = []
    if hosts is None:
        return [{"id": h, "title": h, "limit_kind": None, "custom_model": True, "settings_schema": [],
                 "models": [], "models_error": None} for h in sorted(used_hosts)]
    host_models = host_models or {}
    for hid in sorted(hosts):
        h = hosts[hid]
        got = host_models.get(hid) or {}
        item = {"id": hid, "title": h.title, "limit_kind": h.limit_kind,
                "custom_model": bool(getattr(h, "custom_model", True)),
                "settings_schema": h.settings_schema(), "models": got.get("models") or [],
                "models_error": got.get("error")}
        if checks is not None and hasattr(h, "check_models"):
            item["check"], run = _check_entry(paths, hid, checks.get(hid))
            item["models"] = _model_entries(item["models"], run)
        out.append(item)
    return out


def bundle(paths, readonly=False, hosts=None, host_models=None, runtime=None):
    """Build the bundle. `hosts` = {id: host} for schemas, `host_models` = {id: {"models","error"}}
    (cached by the caller: listing models is a network call), `runtime` = {"queue", "status"}."""
    if readonly and not isinstance(paths, DataPaths):
        paths = DataPaths(paths.home, paths.experiment)
    problems = []
    models = [{k: st.get(k) for k in ("uid", "name", "host", "model", "defaults", "limits")}
              for st in _live(_read(paths.models, problems))]
    prompts = [{k: st.get(k) for k in ("uid", "name", "from", "text")}
               for st in _live(_read(paths.prompts, problems))]
    passages_all = _read(paths.passages, problems)
    passages = [{k: st.get(k) for k in ("uid", "name", "title", "from", "text", "text_v", "sentences", "retired")}
                for st in _live(passages_all)]
    passage_by_uid = {p["uid"]: p for p in passages}
    model_by_uid = {m["uid"]: m for m in models}
    exp_states = list(_read(paths.experiment_file, problems).values())
    host_objs = hosts or {}

    tests = []
    compare_items = []
    for st in _live(_read(paths.tests_file, problems)):
        reqs = _requests(paths, st["uid"], problems)
        marks_all = _read(paths.marks_file(st["uid"]), problems)
        pairs_all = _read(paths.pairs_file(st["uid"]), problems)
        marks = [{k: m.get(k) for k in ("uid", "request", "unit", "anchor", "value", "vs", "comment")}
                 for m in _live(marks_all)]
        pairs = [{k: p.get(k) for k in ("uid", "a", "b", "unit", "anchor", "score", "blind")}
                 for p in _live(pairs_all)]
        req_states = _read(paths.requests_file(st["uid"]), [])
        _read(paths.grades_file(st["uid"]), problems)
        grades = ratings.read_grades(paths, st["uid"], req_states, marks_all)
        comparisons = ratings.read_comparisons(paths, st["uid"], pairs_all, marks_all)
        arms = records.arms_of(st)
        arm_of_request = {r["uid"]: r["arm"] for r in reqs}
        by_arm = []
        for i, arm in enumerate(arms):
            model = model_by_uid.get(arm["model"]) or {}
            arm_reqs = [r for r in reqs if r["arm"] == i]
            arm_marks = [m for m in marks if arm_of_request.get(m["request"], 0) == i]
            arm_grades = [g for g in grades if arm_of_request.get(g["request"], 0) == i]
            arm_comps = [c for c in comparisons if arm_of_request.get(c["a"], 0) == i]
            by_arm.append({"model": arm["model"], "prompt": st.get("prompt"), "marks": arm_marks,
                           "grades": arm_grades,
                           "summary": summary.test_summary(arm_reqs, arm_marks, passage_by_uid, model,
                                                           getattr(host_objs.get(model.get("host")), "limit_kind", None),
                                                           grades=arm_grades, comparisons=arm_comps)})
        if len(arms) == 1:
            whole = by_arm[0]["summary"]
        else:
            whole = summary.test_summary(reqs, marks, passage_by_uid, {}, None, mixed=True, grades=grades,
                                         comparisons=comparisons)
        compare_items.extend(by_arm)
        tests.append({
            "uid": st["uid"], "name": st.get("name"), "arms": arms,
            "prompt": st.get("prompt"), "passages": st.get("passages"), "repeats": st.get("repeats"),
            "state": st.get("state"), "notes": st.get("notes") or {}, "rerun_cut": st.get("rerun_cut") or {},
            "request_counts": records.request_counts(req_states),
            "requests": reqs, "marks": marks, "pairs": pairs, "grades": grades, "comparisons": comparisons,
            "summary": whole,
            "arm_summaries": [a["summary"] for a in by_arm],
        })
    journal = records.load_lines(paths.journal).records[-JOURNAL_TAIL:]

    out = {
        "bundle_version": BUNDLE_VERSION, "readonly": bool(readonly),
        "hosts": _host_entries(paths, hosts, host_models, {m["host"] for m in models},
                               None if readonly else (runtime or {}).get("checks") or {}),
        "models": models, "prompts": prompts, "texts": _texts(paths, problems), "passages": passages,
        "experiment": ({k: v for k, v in exp_states[0].items() if k not in ("lines",)} if exp_states else None),
        "tests": tests,
        "compare": {"by_model": summary.marks_by_key(compare_items, "model"),
                    "by_prompt": summary.marks_by_key(compare_items, "prompt"),
                    "grades_by_model": summary.grades_by_key(compare_items, "model"),
                    "grades_by_prompt": summary.grades_by_key(compare_items, "prompt")},
        "journal": journal, "problems": problems,
    }
    if not readonly:
        runtime = runtime or {}
        out["queue"] = list(runtime.get("queue") or [])
        status = dict({"running": None, "paused": True, "paused_reason": "", "not_pushed": 0,
                       "google_blocked_by_app": False, "stopping": None, "problems": []},
                      **(runtime.get("status") or {}))
        out["status"] = status
    return out
