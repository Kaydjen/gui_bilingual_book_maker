"""Pair marks: /api/pair, pairs.jsonl, the bundle and the export."""

import json
import unittest

from evaluation.core.server import bundle as bundle_mod
from evaluation.core.store import records
from evaluation.core.store.export import build_outputs
from tests.test_eval_server import Base


class PairTests(Base):
    def seed_arms(self, svc, repeats):
        ids = self.seed(svc, model="ok")
        models = []
        for _ in range(2):
            self.post(svc, "/api/model", {"host": "cloudflare", "model": "ok", "name": "ok", "limits": {}})
            models.append(svc.bundle()["models"][-1]["uid"])
        self.post(svc, "/api/test", {"arms": [{"model": m, "settings": {}} for m in models],
                                      "prompt": ids["prompt"], "passages": [ids["passage"]], "repeats": repeats})
        ids["arms_test"] = svc.bundle()["tests"][-1]["uid"]
        return ids

    def setup_pairs(self):
        svc = self.service()
        ids = self.seed_arms(svc, repeats=2)
        self.run_test(svc, ids["arms_test"])
        t = self.find_test(svc, ids["arms_test"])
        by_arm = {}
        for r in t["requests"]:
            by_arm.setdefault(r["arm"], r["uid"])
        self.test, self.x, self.y = ids["arms_test"], by_arm[0], by_arm[1]
        return svc

    def body(self, **kw):
        body = {"test": self.test, "a": self.x, "b": self.y, "unit": "s", "anchor": "p1.s1", "score": 1}
        body.update(kw)
        return body

    def pairs(self, svc):
        return self.find_test(svc, self.test)["pairs"]

    def refused(self, svc, **kw):
        code, out = self.post(svc, "/api/pair", self.body(**kw), ok=False)
        self.assertNotEqual(code, 200, out)

    def test_write(self):
        svc = self.setup_pairs()
        self.post(svc, "/api/pair", self.body(score=2, blind=True))
        (p,) = self.pairs(svc)
        self.assertEqual((p["a"], p["b"], p["unit"], p["anchor"], p["score"], p["blind"]),
                         (self.x, self.y, "s", "p1.s1", 2, True))
        self.post(svc, "/api/pair", self.body(score=0))
        (p,) = self.pairs(svc)
        self.assertEqual((p["score"], p["blind"]), (0, False))

    def test_reverse_orientation_replaces(self):
        svc = self.setup_pairs()
        self.post(svc, "/api/pair", self.body(score=1))
        self.post(svc, "/api/pair", self.body(a=self.y, b=self.x, score=-2, blind=True))
        (p,) = self.pairs(svc)
        self.assertEqual((p["a"], p["b"], p["score"], p["blind"]), (self.y, self.x, -2, True))
        live = [q for q in records.pairs_state(svc.paths, self.test).values() if not q.get("deleted")]
        self.assertEqual(len(live), 1)

    def test_other_anchor_or_unit_is_another_record(self):
        svc = self.setup_pairs()
        self.post(svc, "/api/pair", self.body())
        self.post(svc, "/api/pair", self.body(anchor="p1.s2"))
        self.post(svc, "/api/pair", self.body(unit="p", anchor="p1"))
        self.assertEqual(len(self.pairs(svc)), 3)

    def test_clear(self):
        svc = self.setup_pairs()
        self.post(svc, "/api/pair", self.body())
        self.post(svc, "/api/pair", self.body(a=self.y, b=self.x, score="clear"))
        self.assertEqual(self.pairs(svc), [])
        (st,) = records.pairs_state(svc.paths, self.test).values()
        self.assertEqual((st["deleted"], st["reason"]), (True, "cleared"))
        self.post(svc, "/api/pair", self.body(score="clear"))
        self.post(svc, "/api/pair", self.body(score=1))
        self.assertEqual(len(self.pairs(svc)), 1)

    def test_refusals(self):
        svc = self.setup_pairs()
        t = self.find_test(svc, self.test)
        same_arm = next(r["uid"] for r in t["requests"] if r["arm"] == 0 and r["uid"] != self.x)
        self.refused(svc, b=self.x)
        self.refused(svc, b="nope")
        self.refused(svc, a="nope")
        self.refused(svc, b=same_arm)
        self.refused(svc, unit="w")
        for score in (3, -3, True, 1.5, "1", "best", None):
            self.refused(svc, score=score)
        self.refused(svc, blind="yes")
        self.refused(svc, test="nope")
        self.assertEqual(self.pairs(svc), [])

    def test_request_of_another_test_is_allowed_unknown_is_refused(self):
        svc = self.setup_pairs()
        other = self.seed(svc)["test"]
        self.run_test(svc, other)
        foreign = self.find_test(svc, other)["requests"][0]["uid"]
        self.refused(svc, b="01NOSUCHREQUEST")
        self.post(svc, "/api/pair", self.body(b=foreign, score=2))
        (p,) = self.pairs(svc)
        self.assertEqual((p["a"], p["b"], p["score"]), (self.x, foreign, 2))

    def test_reference_as_b(self):
        svc = self.setup_pairs()
        self.post(svc, "/api/pair", self.body(b="reference", score=-2))
        self.post(svc, "/api/pair", self.body(b="reference", score=1))
        (p,) = self.pairs(svc)
        self.assertEqual((p["a"], p["b"], p["score"]), (self.x, "reference", 1))
        self.post(svc, "/api/pair", self.body(b="reference", score="clear"))
        self.assertEqual(self.pairs(svc), [])

    def test_bundle_and_export(self):
        svc = self.setup_pairs()
        self.post(svc, "/api/pair", self.body(score=-1))
        data = bundle_mod.bundle(svc.paths, hosts={})
        t = next(t for t in data["tests"] if t["uid"] == self.test)
        self.assertEqual([(p["a"], p["b"], p["score"]) for p in t["pairs"]], [(self.x, self.y, -1)])
        self.assertEqual(set(t["pairs"][0]), {"uid", "a", "b", "unit", "anchor", "score", "blind"})
        outputs, _secrets = build_outputs(svc.paths)
        key = "experiments/e0/tests/%s/pairs.jsonl" % self.test
        self.assertIn(key, outputs)
        self.assertEqual(outputs[key].decode("utf-8"),
                         svc.paths.pairs_file(self.test).read_bytes().decode("utf-8").replace("\r\n", "\n"))
        self.assertEqual(json.loads(outputs[key].decode("utf-8").splitlines()[0])["score"], -1)


if __name__ == "__main__":
    unittest.main()
