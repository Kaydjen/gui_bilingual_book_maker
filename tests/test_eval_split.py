import json
import os
import unittest

from evaluation.core.store.records import paragraphs
from evaluation.core.text.pair import WHOLE, pair_paragraph, pair_text, sentence_id
from evaluation.core.text.split import SPLITTER, joins_back, split_paragraph, split_text

SAMPLES = os.environ.get("EVAL_SPLIT_SAMPLES")


class SplitCasesTest(unittest.TestCase):
    CASES = [
        ("plain english", "One thing. Two things! Three things?", ["One thing.", "Two things!", "Three things?"]),
        ("plain russian", "Он пришёл. Она ушла! Кто остался?", ["Он пришёл.", "Она ушла!", "Кто остался?"]),
        ("no terminator", "Just a heading", ["Just a heading"]),
        ("curly quotes close", "\u201cYes.\u201d \u201cNo.\u201d He left.", ["\u201cYes.\u201d", "\u201cNo.\u201d", "He left."]),
        ("quote then tag lowercase", "\u201cReally?\u201d he asked. Nobody answered.",
         ["\u201cReally?\u201d he asked.", "Nobody answered."]),
        ("straight quotes", 'He said "Go." Then he left.', ['He said "Go."', "Then he left."]),
        ("guillemets", "\u00abЭто он.\u00bb \u00abНет.\u00bb Тишина.", ["\u00abЭто он.\u00bb", "\u00abНет.\u00bb", "Тишина."]),
        ("guillemet question then capital", "\u00abКто там?\u00bb Никто не ответил.",
         ["\u00abКто там?\u00bb", "Никто не ответил."]),
        ("dialogue dash lines inline", "\u2014 Привет. \u2014 Привет. \u2014 Как дела?",
         ["\u2014 Привет.", "\u2014 Привет.", "\u2014 Как дела?"]),
        ("dash then lowercase author words", "\u2014 Ты придёшь? \u2014 спросила она. \u2014 Да.",
         ["\u2014 Ты придёшь? \u2014 спросила она.", "\u2014 Да."]),
        ("exclamation with author words", "\u2014 Стой! \u2014 крикнул он. Она остановилась.",
         ["\u2014 Стой! \u2014 крикнул он.", "Она остановилась."]),
        ("ellipsis lowercase continues", "He waited\u2026 nobody came. Then night fell.",
         ["He waited\u2026 nobody came.", "Then night fell."]),
        ("ellipsis capital splits", "Я думал\u2026 Потом ушёл.", ["Я думал\u2026", "Потом ушёл."]),
        ("three dots", "Well... Maybe. Who knows...", ["Well...", "Maybe.", "Who knows..."]),
        ("mr mrs dr", "Mr. Smith met Mrs. Jones and Dr. Brown. They talked.",
         ["Mr. Smith met Mrs. Jones and Dr. Brown.", "They talked."]),
        ("st and initials", "We went to St. Peter. J. R. Tolkien wrote it.",
         ["We went to St. Peter.", "J. R. Tolkien wrote it."]),
        ("eg ie", "Use tools, e.g. a hammer. That is, i.e. a tool. Done.",
         ["Use tools, e.g. a hammer.", "That is, i.e. a tool.", "Done."]),
        ("russian abbreviations", "Это было давно, т.е. в детстве. Мы жили на ул. Ленина. Потом уехали.",
         ["Это было давно, т.е. в детстве.", "Мы жили на ул. Ленина.", "Потом уехали."]),
        ("russian etc", "Яблоки, груши и т.д. Потом ели.", ["Яблоки, груши и т.д.", "Потом ели."]),
        ("decimal and version", "It costs 3.5 dollars. See v1.2 now.", ["It costs 3.5 dollars.", "See v1.2 now."]),
        ("sentence starting with digit", "Wait. 3 men came.", ["Wait.", "3 men came."]),
        ("closing paren", "(He left.) Nobody cared.", ["(He left.)", "Nobody cared."]),
        ("apostrophe quotes", "\u2018Go,\u2019 she said. \u2018Now.\u2019 He went.", ["\u2018Go,\u2019 she said.", "\u2018Now.\u2019", "He went."]),
        ("semicolon stays", "It is one; it is two. Three.", ["It is one; it is two.", "Three."]),
        ("empty", "", []),
        ("spaces only", "   ", []),
    ]

    def test_cases(self):
        for label, text, want in self.CASES:
            with self.subTest(label):
                got = split_paragraph(text)
                self.assertEqual(got, want)
                self.assertTrue(joins_back(text, got))

    def test_splitter_name_is_versioned(self):
        self.assertEqual(SPLITTER, "split@1")

    def test_split_text_per_paragraph(self):
        self.assertEqual(split_text(["A b. C d.", "E f."]), [["A b.", "C d."], ["E f."]])

    def test_joins_back_detects_loss(self):
        self.assertTrue(joins_back("A b.  C\nd.", ["A b.", "C d."]))
        self.assertFalse(joins_back("A b. C d.", ["A b."]))

    def test_random_prose_always_joins_back(self):
        pieces = ["Hello", "world.", "\u201cOk?\u201d", "he said", "\u2014", "Да.", "т.е.", "Mr.", "Smith", "\u2026", "3.5",
                  "\u00abГде?\u00bb", "!", "etc."]
        import random
        rng = random.Random(7)
        for _ in range(300):
            text = " ".join(rng.choice(pieces) for _ in range(rng.randint(1, 25)))
            self.assertTrue(joins_back(text, split_paragraph(text)), text)


class PairTest(unittest.TestCase):
    def test_pair_paragraph_by_count(self):
        self.assertEqual(pair_paragraph(["a", "b"], ["x", "y"]), [("a", "x"), ("b", "y")])
        self.assertEqual(pair_paragraph(["a", "b"], ["x"]), WHOLE)
        self.assertEqual(pair_paragraph([], []), WHOLE)
        self.assertEqual(pair_paragraph(["a"], []), WHOLE)
        self.assertEqual(WHOLE, "whole")

    def test_sentence_id(self):
        self.assertEqual(sentence_id(3, 2), "p3.s2")

    def test_pair_text_mixes_pairs_and_whole(self):
        src = [["A1.", "A2."], ["B1."], ["C1.", "C2."]]
        ref = [["a1.", "a2."], ["b1.", "b2."]]
        out = pair_text(src, ref)
        self.assertEqual([e["p"] for e in out], [1, 2, 3])
        self.assertEqual([p["id"] for p in out[0]["pairs"]], ["p1.s1", "p1.s2"])
        self.assertEqual(out[0]["pairs"][1], {"id": "p1.s2", "ids": ["p1.s2"], "source": "A2.", "reference": "a2."})
        self.assertEqual(out[1]["pairs"], WHOLE)
        self.assertEqual(out[2]["pairs"], WHOLE)  # missing on the reference side


@unittest.skipUnless(SAMPLES, "EVAL_SPLIT_SAMPLES is not set")
class SplitSamplesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(SAMPLES, encoding="utf-8") as f:
            cls.items = json.load(f)
        cls.replies = [i["translation"] for i in cls.items if i.get("translation")]
        cls.source = cls.items[0]["source_text"]

    def check_text(self, text):
        paras = paragraphs(text)
        split = split_text(paras)
        self.assertEqual(len(split), len(paras))
        for para, sentences in zip(paras, split):
            self.assertTrue(sentences)
            self.assertTrue(all(s == s.strip() and s for s in sentences))
            self.assertTrue(joins_back(para, sentences), para)
        return split

    def test_there_are_thirteen_or_more_replies(self):
        self.assertGreaterEqual(len(self.replies), 13)

    def test_source_splits_and_joins_back(self):
        split = self.check_text(self.source)
        self.assertEqual([len(p) for p in split][:2], [4, 6])

    def test_every_reply_pairs_or_is_whole_and_joins_back(self):
        src_split = split_text(paragraphs(self.source))
        paired = total = 0
        for reply in self.replies:
            ref_split = self.check_text(reply)
            for i, entry in enumerate(pair_text(src_split, ref_split)):
                total += 1
                if entry["pairs"] == WHOLE:
                    continue
                paired += 1
                self.assertEqual(len(src_split[i]), len(ref_split[i]))
                self.assertEqual([p["id"] for p in entry["pairs"]],
                                 [sentence_id(i + 1, j + 1) for j in range(len(src_split[i]))])
        self.assertGreater(paired / total, 0.5)


if __name__ == "__main__":
    unittest.main()
