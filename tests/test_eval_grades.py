"""Ratings v2: grades with best / worst resolved at read time, comparisons with old marks converted."""

import shutil
import unittest
from pathlib import Path

from evaluation.core.experiments.e0 import summary
from evaluation.core.server import bundle as bundle_mod
from evaluation.core.store import ratings, records as R
from evaluation.core.store.export import export
from evaluation.core.store.paths import Paths
from tests.test_eval_server import Base

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "evaluation_fixtures" / "v1"


def one(items, **match):
    found = [i for i in items if all(i.get(k) == v for k, v in match.items())]
    assert len(found) == 1, (match, found)
    return found[0]


class FixtureBase(Base):
    """A service on a copy of the frozen v1 fixture: two requests, three old marks."""

    def setUp(self):
        super().setUp()
        shutil.copytree(FIXTURE, self.home)
        self.paths = Paths(self.home)
        (self.test,) = R.read_state(self.paths.tests_file)[0]
        reqs = R.requests_state(self.paths, self.test)
        self.r1, self.r2 = list(reqs)[:2]

    def grades(self, **match):
        return ratings.read_grades(self.paths, self.test)

    def grade(self, svc, **kw):
        body = {"test": self.test, "request": self.r1, "unit": "s", "anchor": "p1.s1"}
        body.update(kw)
        return self.post(svc, "/api/grade", body)[1]

    def tbundle(self, svc):
        return self.find_test(svc, self.test)


class OldMarksTests(FixtureBase):
    def test_old_marks_read_as_comparisons_with_the_reference(self):
        comps = ratings.read_comparisons(self.paths, self.test)
        self.assertEqual(len(comps), 2)  # the `none` mark is not a score
        better = one(comps, anchor="p1.s1")
        worse = one(comps, anchor="p2")
        self.assertEqual((better["a"], better["b"], better["score"], better["from_mark"]),
                         (self.r1, "reference", 1, True))
        self.assertEqual((worse["unit"], worse["score"]), ("p", -1))

    def test_marks_vs_another_test_stay_legacy(self):
        R.add_mark(self.paths, self.test, self.r2, "s", "p1.s1", "worse", vs="some-other-test")
        comps = ratings.read_comparisons(self.paths, self.test)
        self.assertNotIn(self.r2, [c["a"] for c in comps])

    def test_a_newer_pair_line_hides_the_mark(self):
        R.add_pair(self.paths, self.test, self.r1, "reference", "s", "p1.s1", 2)
        comps = ratings.read_comparisons(self.paths, self.test)
        self.assertEqual([(c["anchor"], c["score"], c["from_mark"]) for c in comps if c["unit"] == "s"],
                         [("p1.s1", 2, False)])

    def test_old_comment_is_the_grade_comment_only_without_one(self):
        entry = one(self.grades(), request=self.r1, anchor="p1.s1")
        self.assertEqual((entry["comment"], entry["grade"], entry["rank"]), ("nice rhythm", None, None))
        R.add_grade(self.paths, self.test, self.r1, "s", "p1.s1", 1, None, "mine")
        self.assertEqual(one(self.grades(), request=self.r1, anchor="p1.s1")["comment"], "mine")

    def test_marks_file_is_not_changed_by_reading(self):
        path = self.paths.marks_file(self.test)
        before = path.read_bytes()
        ratings.read_comparisons(self.paths, self.test)
        ratings.read_grades(self.paths, self.test)
        bundle_mod.bundle(self.paths, hosts={})
        self.assertEqual(path.read_bytes(), before)

    def test_bundle_carries_converted_marks_and_grades(self):
        t = bundle_mod.bundle(self.paths, hosts={})["tests"][0]
        self.assertEqual(sorted(c["score"] for c in t["comparisons"]), [-1, 1])
        self.assertEqual(one(t["grades"], request=self.r1, anchor="p1.s1")["comment"], "nice rhythm")
        self.assertEqual(t["summary"]["score_ref"], {"mean": 0.0, "n": 2})

    def test_changing_an_old_mark_writes_a_pair_and_a_cleared_line(self):
        svc = self.service()
        marks_before = len(R.load_lines(self.paths.marks_file(self.test)).records)
        self.post(svc, "/api/pair", {"test": self.test, "a": self.r1, "b": "reference", "unit": "s",
                                      "anchor": "p1.s1", "score": 2})
        pairs = R.load_lines(self.paths.pairs_file(self.test)).records
        self.assertEqual([(p["a"], p["b"], p["score"]) for p in pairs], [(self.r1, "reference", 2)])
        lines = R.load_lines(self.paths.marks_file(self.test)).records
        self.assertEqual(len(lines), marks_before + 1)
        self.assertEqual((lines[-1]["op"], lines[-1]["reason"]), ("delete", "cleared"))
        t = self.tbundle(svc)
        self.assertEqual([c["score"] for c in t["comparisons"] if c["anchor"] == "p1.s1"], [2])
        # the old comment lives on as the grade comment
        self.assertEqual(one(t["grades"], request=self.r1, anchor="p1.s1")["comment"], "nice rhythm")
        # clearing the other old mark through the pair route removes it too
        self.post(svc, "/api/pair", {"test": self.test, "a": self.r1, "b": "reference", "unit": "p",
                                      "anchor": "p2", "score": "clear"})
        self.assertEqual([c["anchor"] for c in self.tbundle(svc)["comparisons"]], ["p1.s1"])


class GradeTests(FixtureBase):
    def setUp(self):
        super().setUp()
        # another repeat on the SAME passage as r1: best / worst compete only within one passage
        passage = R.requests_state(self.paths, self.test)[self.r1]["passage"]
        self.rs = R.add_sent(self.paths, self.test, "1.A.2", passage, 2, "cloudflare", "m", {}, {}, "sha")
        R.set_result(self.paths, self.test, self.rs, "ok", reply="x")

    def test_two_best_lines_in_different_requests_only_the_latest_counts(self):
        R.add_grade(self.paths, self.test, self.r1, "s", "p1.s2", 1, "best")
        R.add_grade(self.paths, self.test, self.rs, "s", "p1.s2", 1, "best")
        g = self.grades()
        self.assertEqual((one(g, request=self.r1, anchor="p1.s2")["grade"],
                          one(g, request=self.r1, anchor="p1.s2")["rank"]), (1, None))
        self.assertEqual((one(g, request=self.rs, anchor="p1.s2")["grade"],
                          one(g, request=self.rs, anchor="p1.s2")["rank"]), (1, "best"))
        # another anchor is independent
        R.add_grade(self.paths, self.test, self.r1, "s", "p2.s1", None, "best")
        self.assertEqual(one(self.grades(), request=self.r1, anchor="p2.s1")["rank"], "best")
        # nothing was written to clear the first one
        self.assertEqual(len(R.load_lines(self.paths.grades_file(self.test)).records), 3)

    def test_worst_has_grade_minus_one(self):
        R.add_grade(self.paths, self.test, self.r1, "s", "p1.s2", 1, "worst")
        e = one(self.grades(), request=self.r1, anchor="p1.s2")
        self.assertEqual((e["grade"], e["rank"]), (-1, "worst"))
        R.add_grade(self.paths, self.test, self.rs, "s", "p1.s2", 0, "worst")
        e = one(self.grades(), request=self.r1, anchor="p1.s2")
        self.assertEqual((e["grade"], e["rank"]), (-1, None))  # the older worst reads as dislike

    def test_a_line_without_rank_removes_the_best(self):
        R.add_grade(self.paths, self.test, self.r1, "s", "p1.s2", 1, "best")
        R.add_grade(self.paths, self.test, self.r1, "s", "p1.s2", 1, None)
        e = one(self.grades(), request=self.r1, anchor="p1.s2")
        self.assertEqual((e["grade"], e["rank"]), (1, None))

    def test_taking_best_away_does_not_hand_it_back(self):
        R.add_grade(self.paths, self.test, self.r1, "s", "p1.s2", 1, "best")
        R.add_grade(self.paths, self.test, self.rs, "s", "p1.s2", 1, "best")
        R.add_grade(self.paths, self.test, self.rs, "s", "p1.s2", 1, None)
        g = self.grades()
        self.assertIsNone(one(g, request=self.r1, anchor="p1.s2")["rank"])
        self.assertIsNone(one(g, request=self.rs, anchor="p1.s2")["rank"])

    def test_best_of_another_passage_on_the_same_anchor_stays(self):
        other = R.add_sent(self.paths, self.test, "2.A.1", "other-passage", 1, "cloudflare", "m", {}, {}, "sha")
        R.set_result(self.paths, self.test, other, "ok")
        R.add_grade(self.paths, self.test, self.r1, "s", "p1.s2", 1, "best")
        R.add_grade(self.paths, self.test, other, "s", "p1.s2", 1, "best")
        g = self.grades()
        self.assertEqual(one(g, request=self.r1, anchor="p1.s2")["rank"], "best")
        self.assertEqual(one(g, request=other, anchor="p1.s2")["rank"], "best")

    def test_a_rank_on_a_request_that_is_no_longer_live_does_not_count(self):
        new = R.add_sent(self.paths, self.test, "1.A.1", "p", 1, "cloudflare", "m", {}, {}, "sha")
        R.set_line(self.paths.requests_file(self.test), new, {"replaces": self.r1, "status": "ok"})
        R.add_grade(self.paths, self.test, self.r1, "s", "p1.s2", 1, "best")  # old reply, replaced
        e = one(self.grades(), request=self.r1, anchor="p1.s2")
        self.assertEqual((e["grade"], e["rank"]), (1, None))
        R.add_grade(self.paths, self.test, new, "s", "p1.s2", 1, "best")
        R.add_grade(self.paths, self.test, self.r1, "s", "p1.s2", 1, "best")  # later, but not live
        g = self.grades()
        self.assertEqual(one(g, request=new, anchor="p1.s2")["rank"], "best")
        self.assertIsNone(one(g, request=self.r1, anchor="p1.s2")["rank"])

    def test_route_writes_and_keeps_fields(self):
        svc = self.service()
        self.grade(svc, grade=1, comment="good")
        e = one(self.tbundle(svc)["grades"], request=self.r1, anchor="p1.s1")
        self.assertEqual((e["grade"], e["rank"], e["comment"]), (1, None, "good"))
        self.grade(svc, rank="best")
        self.grade(svc, comment="still good")  # a comment-only write keeps grade and rank
        e = one(self.tbundle(svc)["grades"], request=self.r1, anchor="p1.s1")
        self.assertEqual((e["grade"], e["rank"], e["comment"]), (1, "best", "still good"))
        self.grade(svc, grade=-1)  # dislike on a best reply clears the best
        e = one(self.tbundle(svc)["grades"], request=self.r1, anchor="p1.s1")
        self.assertEqual((e["grade"], e["rank"]), (-1, None))
        self.grade(svc, rank="worst")
        self.assertEqual(one(self.tbundle(svc)["grades"], request=self.r1, anchor="p1.s1")["rank"], "worst")
        self.grade(svc, grade=None, rank=None)
        e = one(self.tbundle(svc)["grades"], request=self.r1, anchor="p1.s1")
        self.assertEqual((e["grade"], e["rank"]), (None, None))

    def test_route_best_moves_between_replies(self):
        svc = self.service()
        self.grade(svc, rank="best")
        self.grade(svc, request=self.rs, rank="best")
        t = self.tbundle(svc)
        self.assertEqual(one(t["grades"], request=self.r1, anchor="p1.s1")["rank"], None)
        self.assertEqual(one(t["grades"], request=self.rs, anchor="p1.s1")["rank"], "best")
        self.grade(svc, request=self.r1, comment="x")  # not a second best by accident
        t = self.tbundle(svc)
        self.assertEqual(one(t["grades"], request=self.rs, anchor="p1.s1")["rank"], "best")
        self.assertEqual(t["summary"]["grades"]["best"], 1)

    def test_route_refuses_bad_input(self):
        svc = self.service()
        for kw in ({"grade": 2}, {"grade": True}, {"grade": "like"}, {"rank": "top"}, {"comment": 5},
                   {"unit": "w"}, {"request": "nope"}, {"test": "nope"}):
            code, _out = self.post(svc, "/api/grade", dict({"test": self.test, "request": self.r1, "unit": "s",
                                                             "anchor": "p1.s1", "grade": 1}, **kw), ok=False)
            self.assertEqual(code, 400, kw)
        self.assertFalse(self.paths.grades_file(self.test).exists())


class SummaryTests(unittest.TestCase):
    def test_counts_and_mean(self):
        grades = [{"grade": 1, "rank": "best"}, {"grade": 1, "rank": None}, {"grade": 0, "rank": None},
                  {"grade": -1, "rank": "worst"}, {"grade": None, "rank": None, "comment": "x"}]
        self.assertEqual(summary.grade_counts(grades),
                         {"like": 2, "so_so": 1, "dislike": 1, "best": 1, "worst": 1})
        comps = [{"b": "reference", "score": 2}, {"b": "reference", "score": -1}, {"b": "other", "score": 2}]
        self.assertEqual(summary.score_vs_reference(comps), {"mean": 0.5, "n": 2})
        self.assertEqual(summary.score_vs_reference([]), {"mean": None, "n": 0})


class GradeExportTests(FixtureBase):
    def test_export_drops_a_private_grade_comment_and_keeps_the_rest(self):
        R.add_grade(self.paths, self.test, self.r1, "s", "p1.s1", 1, "best", "secret thought")
        export(self.paths)
        lines = R.load_lines(self.paths.data / "experiments/e0/tests" / self.test / "grades.jsonl").records
        self.assertEqual(len(lines), 1)
        self.assertNotIn("comment", lines[0])
        self.assertEqual((lines[0]["grade"], lines[0]["rank"], lines[0]["request"]), (1, "best", self.r1))

    def test_comment_kept_for_a_public_only_test(self):
        passages = R.read_state(self.paths.passages)[0]
        pa = next(u for u, p in passages.items() if p["name"] == "A")
        mid = next(iter(R.read_state(self.paths.models)[0]))
        pid = next(iter(R.read_state(self.paths.prompts)[0]))
        t2 = R.add_test(self.paths, "2", mid, {}, pid, [pa], 1)
        R.add_grade(self.paths, t2, "r", "s", "p1.s1", 0, None, "public comment")
        export(self.paths)
        lines = R.load_lines(self.paths.data / "experiments/e0/tests" / t2 / "grades.jsonl").records
        self.assertEqual(lines[0]["comment"], "public comment")


if __name__ == "__main__":
    unittest.main()
