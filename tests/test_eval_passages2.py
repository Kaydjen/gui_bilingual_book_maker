"""Passages without texts: Add passage, cut, rename, the one-time whole-text migration, author and links."""

import json
import unittest

from evaluation.core.server import bundle as bundle_mod
from evaluation.core.store import passages as passage_tools, records as R
from evaluation.core.store.export import export
from tests.test_eval_server import Base, REFERENCE, SENTENCES, SOURCE


class PassageBase(Base):
    def add(self, svc, name="Lamp", **kw):
        body = {"name": name, "source": SOURCE, "reference": REFERENCE,
                "label_source": "public", "label_reference": "public"}
        body.update(kw)
        self.post(svc, "/api/passage/new", body)
        return svc.bundle()

    def live_passages(self, svc):
        return svc.bundle()["passages"]


class AddPassageTests(PassageBase):
    def test_creates_the_text_and_a_whole_passage(self):
        svc = self.service()
        b = self.add(svc)
        (text,) = b["texts"]
        (p,) = b["passages"]
        self.assertEqual(text["name"], "Lamp")
        self.assertEqual((p["title"], p["text"], p["text_v"], p["from"]), ("Lamp", text["uid"], 1, None))
        self.assertEqual(p["sentences"], SENTENCES)
        self.assertIsNotNone(text["versions"]["1"]["split"])

    def test_empty_text_is_refused_and_nothing_is_written(self):
        svc = self.service()
        code, _ = self.post(svc, "/api/passage/new", {"name": "x", "source": " ", "reference": REFERENCE}, ok=False)
        self.assertEqual(code, 400)
        self.assertEqual(svc.bundle()["texts"], [])

    def test_author_and_links_are_stored_per_half(self):
        svc = self.service()
        b = self.add(svc, source_author="A. Writer", source_links=[" https://example.org/a ", ""],
                     reference_author="T. Translator", reference_links=["https://example.org/r1",
                                                                        "https://example.org/r2"])
        (text,) = b["texts"]
        self.assertEqual((text["source_author"], text["source_links"]), ("A. Writer", ["https://example.org/a"]))
        self.assertEqual(text["reference_links"], ["https://example.org/r1", "https://example.org/r2"])
        line = R.load_lines(svc.paths.text_file(text["uid"])).records[0]
        self.assertEqual(line["reference_author"], "T. Translator")
        self.post(svc, "/api/text/meta", {"text": text["uid"], "source_author": "B. Writer"})
        (text,) = svc.bundle()["texts"]
        self.assertEqual((text["source_author"], text["reference_author"]), ("B. Writer", "T. Translator"))

    def test_no_author_reads_as_empty(self):
        svc = self.service()
        (text,) = self.add(svc)["texts"]
        self.assertEqual((text["source_author"], text["source_links"], text["reference_author"],
                          text["reference_links"]), ("", [], "", []))

    def test_bad_author_or_links_are_refused(self):
        svc = self.service()
        for kw in ({"source_author": 5}, {"source_links": "https://x"}, {"reference_links": [1]}):
            code, _ = self.post(svc, "/api/passage/new", dict({"name": "x", "source": SOURCE,
                                                                "reference": REFERENCE}, **kw), ok=False)
            self.assertEqual(code, 400, kw)
        self.assertEqual(svc.bundle()["texts"], [])


class CutTests(PassageBase):
    def cut(self, svc, parent, sentences, **kw):
        return self.post(svc, "/api/passage/cut", dict({"from": parent, "sentences": sentences}, **kw), ok=False)

    def test_stores_from_text_and_sentences_with_an_auto_title(self):
        svc = self.service()
        parent = self.add(svc)["passages"][0]
        self.assertEqual(self.cut(svc, parent["uid"], ["p1.s2", "p1.s1"])[0], 200)
        self.cut(svc, parent["uid"], ["p2.s1"])
        self.cut(svc, parent["uid"], ["p1.s1", "p2.s1"])
        self.cut(svc, parent["uid"], ["p1.s1"])
        _, a, b, c, d = svc.bundle()["passages"]
        self.assertEqual((a["title"], a["sentences"], a["from"], a["text"], a["text_v"]),
                         ("Lamp · ¶1", ["p1.s1", "p1.s2"], parent["uid"], parent["text"], 1))
        self.assertEqual(b["title"], "Lamp · ¶2")
        self.assertEqual(c["title"], "Lamp · 2 sentences")
        self.assertEqual(d["title"], "Lamp · 1 sentence")
        self.assertEqual(len({p["name"] for p in svc.bundle()["passages"]}), 5)

    def test_title_given_wins_and_a_cut_can_be_cut_again(self):
        svc = self.service()
        parent = self.add(svc)["passages"][0]
        self.cut(svc, parent["uid"], ["p1.s1", "p1.s2"], title="My part")
        child = svc.bundle()["passages"][-1]
        self.assertEqual(child["title"], "My part")
        self.cut(svc, child["uid"], ["p1.s2"])
        self.assertEqual(svc.bundle()["passages"][-1]["title"], "My part · 1 sentence")

    def test_sentences_must_belong_to_the_parent(self):
        svc = self.service()
        parent = self.add(svc)["passages"][0]
        self.cut(svc, parent["uid"], ["p1.s1"])
        child = svc.bundle()["passages"][-1]
        for sentences in (["p2.s1"], ["p9.s1"], [], ["bad"]):
            self.assertEqual(self.cut(svc, child["uid"], sentences)[0], 400, sentences)
        self.assertEqual(self.cut(svc, "nope", ["p1.s1"])[0], 400)
        self.assertEqual(len(svc.bundle()["passages"]), 2)


class RenameTests(PassageBase):
    def test_rename_of_a_used_passage_works_and_edit_still_refuses(self):
        svc = self.service()
        ids = self.seed(svc)
        code, out = self.post(svc, "/api/passage/edit", {"uid": ids["passage"], "title": "x"}, ok=False)
        self.assertEqual(code, 409)
        self.post(svc, "/api/passage/rename", {"uid": ids["passage"], "title": "  New title "})
        p = next(p for p in svc.bundle()["passages"] if p["uid"] == ids["passage"])
        self.assertEqual((p["title"], p["sentences"]), ("New title", SENTENCES))
        code, _ = self.post(svc, "/api/passage/delete", {"uid": ids["passage"]}, ok=False)
        self.assertEqual(code, 409)

    def test_bad_rename(self):
        svc = self.service()
        uid = self.add(svc)["passages"][0]["uid"]
        for body in ({"uid": uid, "title": ""}, {"uid": uid, "title": 5}, {"uid": "nope", "title": "x"}):
            self.assertEqual(self.post(svc, "/api/passage/rename", body, ok=False)[0], 400)


class MigrationTests(PassageBase):
    def text_only(self, svc, name="Old"):
        self.post(svc, "/api/text", {"name": name, "source": SOURCE, "reference": REFERENCE,
                                      "label_source": "public", "label_reference": "public"})
        return svc.bundle()["texts"][-1]["uid"]

    def test_a_never_passaged_text_gets_one_whole_passage_only_once(self):
        svc = self.service()
        uid = self.text_only(svc)
        self.assertEqual(svc.bundle()["passages"], [])
        self.assertEqual(len(passage_tools.ensure_whole_passages(svc.paths)), 1)
        self.assertEqual(passage_tools.ensure_whole_passages(svc.paths), [])
        (p,) = svc.bundle()["passages"]
        self.assertEqual((p["text"], p["title"], p["sentences"]), (uid, "Old", SENTENCES))
        svc.finalize()
        again = self.service()  # a restart runs the migration again
        self.assertEqual(len(again.bundle()["passages"]), 1)
        self.assertEqual(len(R.load_lines(again.paths.passages).records), 1)

    def test_deleting_the_only_passage_and_restarting_does_not_bring_it_back(self):
        svc = self.service()
        self.text_only(svc)
        svc.migrate()
        (p,) = svc.bundle()["passages"]
        self.post(svc, "/api/passage/delete", {"uid": p["uid"]})
        self.assertEqual(svc.bundle()["passages"], [])
        svc.finalize()
        again = self.service()
        self.assertEqual(again.bundle()["passages"], [])
        self.assertEqual(passage_tools.ensure_whole_passages(again.paths), [])
        self.assertEqual(len(R.load_lines(again.paths.passages).records), 2)  # the add and the delete only

    def test_a_text_with_a_passage_gets_nothing_and_a_deleted_text_is_skipped(self):
        svc = self.service()
        self.add(svc)
        gone = self.text_only(svc, "Gone")
        R.delete_line(svc.paths.text_file(gone), gone, "x")
        self.assertEqual(passage_tools.ensure_whole_passages(svc.paths), [])


class PrivateHalfTests(PassageBase):
    def test_export_drops_author_and_links_of_a_private_half_only(self):
        svc = self.service()
        meta = dict(source_author="Pub Author", source_links=["https://example.org/s"],
                    reference_author="Priv Translator", reference_links=["https://example.org/secret"])
        self.add(svc, label_reference="private", **meta)
        export(svc.paths)
        (uid,) = [p.name for p in (svc.paths.data / "texts").iterdir()]
        line = (svc.paths.data / "texts" / uid / "text.jsonl").read_text(encoding="utf-8")
        self.assertIn("Pub Author", line)
        self.assertIn("https://example.org/s", line)
        self.assertNotIn("Priv Translator", line)
        self.assertNotIn("secret", line)
        # the static page reads the public half's author from data/
        (text,) = bundle_mod.bundle(svc.paths, readonly=True)["texts"]
        self.assertEqual((text["source_author"], text["reference_author"], text["reference_links"]),
                         ("Pub Author", "", []))
        # the private store keeps everything
        (own,) = svc.bundle()["texts"]
        self.assertEqual(own["reference_author"], "Priv Translator")

    def test_private_source_drops_the_source_ones(self):
        svc = self.service()
        self.add(svc, label_source="private", label_reference="public", source_author="Priv Author",
                 source_links=["https://example.org/s"], reference_author="Pub Translator")
        export(svc.paths)
        (uid,) = [p.name for p in (svc.paths.data / "texts").iterdir()]
        line = json.loads((svc.paths.data / "texts" / uid / "text.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertNotIn("source_author", line)
        self.assertNotIn("source_links", line)
        self.assertEqual(line["reference_author"], "Pub Translator")


if __name__ == "__main__":
    unittest.main()
