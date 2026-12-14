"""Guard: SCHEMA.md documents every field the real writers put on disk; the frozen v1 fixture still loads."""

import importlib.util
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from evaluation.core.experiments.e0 import tests as e0tests
from evaluation.core.hosts import base
from evaluation.core.server import bundle as bundle_mod
from evaluation.core.store import jsonl, records
from evaluation.core.store.export import export
from evaluation.core.store.paths import Paths

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "evaluation" / "SCHEMA.md"
FIXTURE_V1 = ROOT / "tests" / "evaluation_fixtures" / "v1"
FAKEHOST = ROOT / "tests" / "eval_fake_host" / "fakehost.py"

# file kind -> (regex of the path relative to private/ or data/, path named in the SCHEMA.md heading)
KINDS = [
    ("models", r"models\.jsonl", "private/models.jsonl"),
    ("prompts", r"prompts\.jsonl", "private/prompts.jsonl"),
    ("passages", r"passages\.jsonl", "private/passages.jsonl"),
    ("text", r"texts/[^/]+/text\.jsonl", "private/texts/<uid>/text.jsonl"),
    ("alignments", r"texts/[^/]+/alignments\.jsonl", "private/texts/<uid>/alignments.jsonl"),
    ("split", r"texts/[^/]+/v\d+/split\.json", "private/texts/<uid>/v<N>/split.json"),
    ("experiment", r"experiments/[^/]+/experiment\.jsonl", "private/experiments/e0/experiment.jsonl"),
    ("tests", r"experiments/[^/]+/tests\.jsonl", "private/experiments/e0/tests.jsonl"),
    ("requests", r"experiments/[^/]+/tests/[^/]+/requests\.jsonl",
     "private/experiments/e0/tests/<test uid>/requests.jsonl"),
    ("marks", r"experiments/[^/]+/tests/[^/]+/marks\.jsonl",
     "private/experiments/e0/tests/<test uid>/marks.jsonl"),
    ("grades", r"experiments/[^/]+/tests/[^/]+/grades\.jsonl",
     "private/experiments/e0/tests/<test uid>/grades.jsonl"),
    ("pairs", r"experiments/[^/]+/tests/[^/]+/pairs\.jsonl",
     "private/experiments/e0/tests/<test uid>/pairs.jsonl"),
    ("journal", r"experiments/[^/]+/journal\.jsonl", "private/experiments/e0/journal.jsonl"),
    ("queue", r"state/queue\.jsonl", "private/state/queue.jsonl"),
    ("lock", r"state/lock\.json", "private/state/lock.json"),
    ("model_checks", r"model_checks\.jsonl", "private/model_checks.jsonl"),
    ("config", r"config\.json", "private/config.json"),
]
COMMON_HEADING = "Common fields of every JSONL line"
DATA_HEADING = "Files of data/"


def parse_sections(markdown):
    """[(level, heading text, body text up to the next heading of any level)]."""
    sections = []
    for line in markdown.splitlines():
        m = re.match(r"^(#+)\s+(.*)$", line)
        if m:
            sections.append([len(m.group(1)), m.group(2).strip(), []])
        elif sections:
            sections[-1][2].append(line)
    return [(lvl, title, "\n".join(body)) for lvl, title, body in sections]


def section_text(sections, title_part):
    """Body of the first heading that contains `title_part`, including its deeper subsections."""
    for i, (level, title, body) in enumerate(sections):
        if title_part in title:
            parts = [body]
            for lvl2, _t, body2 in sections[i + 1:]:
                if lvl2 <= level:
                    break
                parts.append(body2)
            return "\n".join(parts)
    return None


def documented_names(text):
    return set(re.findall(r"`([^`\s]+)`", text))


def kind_of(rel):
    for kind, pattern, _heading in KINDS:
        if re.fullmatch(pattern, rel):
            return kind
    return None


def fields_in(path):
    """Top-level field names of every record in a .jsonl / .json file."""
    names = set()
    raw = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        for line in raw.splitlines():
            if line.strip():
                names.update(json.loads(line))
    else:
        names.update(json.loads(raw))
    return names


def load_fake_host():
    """tests/eval_fake_host/fakehost.py as a module of the hosts package (it uses a relative import)."""
    name = "evaluation.core.hosts.fakehost_schema_doc"
    spec = importlib.util.spec_from_file_location(name, FAKEHOST)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module, name


class SchemaDocTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.paths = Paths(Path(self.tmp.name) / "home")
        module, name = load_fake_host()
        self.addCleanup(sys.modules.pop, name, None)
        host = module.HOST

        class TokenHost(type(host)):
            """The fake host with an output-token setting, so that cut requests can be rerun."""
            def settings_schema(self):
                return super().settings_schema() + [{"key": "max_tokens", "type": "int", "max": 1000, "default": 50}]

        self.host = TokenHost()
        self.hosts = {"fake": self.host}

    # ------------------------------------------------------------ the real writers
    def write_everything(self):
        P = self.paths
        R = records
        split = {"splitter": "split@1",
                 "source": [["The lamp went out at nine, as it always did.", "Marrow climbed the ladder."]],
                 "reference": [["Lampa pogasla v devyat, kak vsegda.", "Marrow vzobralsya po lestnice."]]}
        public = R.add_text(P, "Public", "en", "ru", "The lamp went out at nine, as it always did. "
                            "Marrow climbed the ladder.", "Lampa pogasla v devyat, kak vsegda. "
                            "Marrow vzobralsya po lestnice.", "public", "public", split=split, origin="a note")
        mixed = R.add_text(P, "Mixed", "en", "ru", "A public source half that is long enough to see.",
                           "Private reference half that is long enough to see.", "public", "private")
        private = R.add_text(P, "Private", "en", "ru", "The salt road ran past the dry wells at noon.",
                             "Solyanaya doroga shla mimo suhih kolodcev v polden.", split={
                                 "splitter": "split@1", "source": [["The salt road ran past the dry wells at noon."]],
                                 "reference": [["Solyanaya doroga shla mimo suhih kolodcev v polden."]]})
        R.add_text_version(P, public, "The lamp went out at nine, as it always did. Marrow climbed the ladder.",
                           "Lampa pogasla v devyat, kak vsegda. Marrow vzobralsya po lestnice.", split=split,
                           origin="second version")
        R.set_text_label(P, private, "source", "private")
        R.set_text_label(P, mixed, "reference", "private")

        model = R.add_model(P, "fake-1", "fake", "fake-1", {"temperature": 0.5}, {"rpd": 100})
        R.set_model_limits(P, model, {"rpd": 200, "rpm": 5})
        p1 = R.add_prompt(P, "P1", "Translate.")
        R.add_prompt(P, "P2", "Translate with care.", p1)
        pass_pub = R.add_passage(P, "A", "lamp", public, 2, ["p1.s1", "p1.s2"])
        pass_priv = R.add_passage(P, "B", "road", private, 1, ["p1.s1"], from_uid=pass_pub)
        spare = R.add_passage(P, "C", "spare", public, 2, ["p1.s1"])
        R.retire_line(P.passages, spare, "not needed")
        R.restore_line(P.passages, spare)
        R.delete_line(P.passages, spare, "typo")
        R.set_experiment(P, question="Which prompt is best?", wanted_texts=["one public"])
        R.set_experiment(P, question="Which prompt is best, really?")

        t1 = e0tests.create(P, self.hosts, model, {}, p1, [pass_pub, pass_priv], repeats=2)
        t2 = e0tests.create(P, self.hosts, model, {"max_tokens": 20}, p1, [pass_pub])
        R.set_test_note(P, t1, "overall", "a note")
        R.set_test_note(P, t1, "goal", "see whether the new prompt keeps the names")
        group = R.add_alignment(P, public, 1, 1, [1, 2], [1, 2])
        R.delete_line(P.alignments_file(public), R.add_alignment(P, public, 1, 1, [1, 1], [1, 1]), "undone")
        R.add_alignment(P, private, 1, 1, [1, 1], [1, 1])
        R.add_model_check(P, "google", {"gemini-2.5-flash": "ok", "gemini-old": "gone"}, True)
        R.add_model_check(P, "google", {}, False, "control model gemini-2.5-flash answered 'unknown' after the check")
        R.set_test_state(P, t1, "running")
        for item in e0tests.pending(P, t1):
            e0tests.run_request(P, self.hosts, {}, t1, item)
        R.set_test_state(P, t1, "done")

        # a cut request, its rerun with room, an error, an abandoned and a lost request
        item = e0tests.pending(P, t2)[0]
        prep = e0tests.begin(P, self.hosts, t2, item)
        e0tests.complete(P, prep, base.Reply(request={"m": 1}, response_raw={"a": 1}, text="Cut off",
                                             finish="length", tokens_in=3, tokens_out=20, tokens_reasoning=2,
                                             neurons=1.5, model_version="v1", ms=7), retries=1)
        e0tests.rerun_cut(P, self.hosts, t2)
        for item in e0tests.pending(P, t2):
            e0tests.run_request(P, self.hosts, {}, t2, item)
        t3 = e0tests.create(P, self.hosts, model, {}, p1, [pass_pub, pass_priv])
        first, second = e0tests.pending(P, t3)
        e0tests.fail(P, e0tests.begin(P, self.hosts, t3, first), "boom", retries=2, ms=5)
        e0tests.abandon(P, e0tests.begin(P, self.hosts, t3, second), "network gone", retries=1)
        e0tests.begin(P, self.hosts, t3, second)  # sent, no result
        self.assertEqual(e0tests.recover_lost(P), 1)

        reqs = R.requests_state(P, t1)
        some = next(iter(reqs))
        mark = R.add_mark(P, t1, some, "s", "p1.s1", "better", comment="nice")
        R.set_line(P.marks_file(t1), mark, {"value": "worse"})
        R.add_mark(P, t1, some, "p", "p1", "none", vs=t2)
        R.delete_line(P.marks_file(t1), mark, "cleared")
        R.add_grade(P, t1, some, "s", "p1.s1", 1, None, "nice")
        R.add_grade(P, t1, some, "p", "p1", None, "best")
        R.add_pair(P, t1, some, "reference", "s", "p1.s2", -2)
        R.set_text_meta(P, public, {"source_author": "A. Writer", "source_links": ["https://example.org/a"],
                                    "reference_author": "T. Translator", "reference_links": []})
        R.set_text_meta(P, mixed, {"reference_author": "Hidden", "reference_links": ["https://example.org/r"]})
        pair = R.add_pair(P, t1, some, "other", "s", "p1.s1", 1, blind=True)
        R.set_line(P.pairs_file(t1), pair, {"a": "other", "b": some, "score": -2})
        R.delete_line(P.pairs_file(t1), pair, "cleared")

        R.journal(P, t1, "done", "2 requests")
        R.fail_test(P, t3, "disk full")
        R.queue_add(P, t1)
        R.queue_add(P, t2)
        R.queue_move(P, t2, None)
        R.queue_remove(P, t1)

        lock = jsonl.WriterLock(P.lock, 4321)
        lock.acquire()
        lock.release()
        lock.acquire()
        self.addCleanup(lock.release)
        P.config.parent.mkdir(parents=True, exist_ok=True)
        P.config.write_text(json.dumps({
            "cloudflare_credentials": "c.json", "google_settings": "s.json", "remote": "",
            "google_pace": 5, "google_rpm": 15}), encoding="utf-8")
        export(P)

    def collect(self):
        """{kind: {"private": set of fields, "data": set of fields}} for every file under private/ and data/."""
        found = {}
        for where, root in (("private", self.paths.private), ("data", self.paths.data)):
            for path in sorted(root.rglob("*")):
                if not path.is_file() or ".git" in path.relative_to(root).parts:
                    continue
                rel = path.relative_to(root).as_posix()
                if where == "data" and rel in ("README.md",):
                    continue
                if path.suffix not in (".json", ".jsonl"):
                    continue
                kind = kind_of(rel)
                self.assertIsNotNone(kind, "%s/%s is a file kind that SCHEMA.md does not know" % (where, rel))
                found.setdefault(kind, {"private": set(), "data": set()})[where] |= fields_in(path)
        return found

    # ------------------------------------------------------------ checks
    def test_every_written_field_is_documented(self):
        self.write_everything()
        sections = parse_sections(SCHEMA.read_text(encoding="utf-8"))
        common = section_text(sections, COMMON_HEADING)
        data_rules = section_text(sections, DATA_HEADING)
        self.assertIsNotNone(common, "SCHEMA.md has no '%s' section" % COMMON_HEADING)
        self.assertIsNotNone(data_rules, "SCHEMA.md has no '%s' section" % DATA_HEADING)
        found = self.collect()
        heading_of = {kind: heading for kind, _p, heading in KINDS}
        self.assertEqual(sorted(found), sorted(k for k, _p, _h in KINDS), "a file kind was not exercised")
        missing = []
        for kind, per_side in sorted(found.items()):
            body = section_text(sections, "`%s`" % heading_of[kind])
            self.assertIsNotNone(body, "SCHEMA.md has no heading for `%s`" % heading_of[kind])
            known = documented_names(body) | documented_names(common)
            for where, names in per_side.items():
                allowed = known | (documented_names(data_rules) if where == "data" else set())
                for name in sorted(names - allowed):
                    missing.append("%s (%s/): field %r" % (heading_of[kind], where, name))
        self.assertEqual(missing, [], "fields written but not documented in SCHEMA.md")

    def test_ops_and_statuses_are_documented(self):
        sections = parse_sections(SCHEMA.read_text(encoding="utf-8"))
        ops = section_text(sections, "Ops")
        for op in records.OPS:
            self.assertIn("`%s`" % op, ops)
        body = section_text(sections, "`%s`" % "private/experiments/e0/tests/<test uid>/requests.jsonl")
        for status in records.RESULT_STATUSES + ("sent",):
            self.assertIn(status, body)
        tests_body = section_text(sections, "`private/experiments/e0/tests.jsonl`")
        for state in records.TEST_STATES:
            self.assertIn(state, tests_body)


class FixtureV1Test(unittest.TestCase):
    def test_v1_fixture_loads_without_problems(self):
        paths = Paths(FIXTURE_V1)
        self.assertTrue(paths.private.is_dir())
        files = [p for p in paths.private.rglob("*.jsonl")]
        self.assertTrue(files)
        for path in files:
            res = records.load_lines(path)
            self.assertEqual(res.problems, [], str(path))
            self.assertTrue(all(line["v"] == 1 for line in res.records), str(path))
        texts = records.texts_state(paths)
        self.assertEqual(len(texts), 2)
        for uid, st in texts.items():
            self.assertTrue(records.verify_text_version(paths, uid))
            self.assertIsNotNone(records.read_split(paths, uid, st["version"]))
        data = bundle_mod.bundle(paths, hosts={})
        self.assertEqual(data["problems"], [])
        self.assertEqual(len(data["tests"]), 1)
        self.assertTrue(data["tests"][0]["requests"])
        self.assertTrue(data["tests"][0]["marks"])


if __name__ == "__main__":
    unittest.main()
