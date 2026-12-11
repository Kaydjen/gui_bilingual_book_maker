import json
import shutil
import tempfile
import unittest
from pathlib import Path

from evaluation.core import build as B
from evaluation.core.server.bundle import DataPaths, bundle
from evaluation.core.store import records as R
from evaluation.core.store.export import LeakError
from evaluation.core.store.paths import Paths

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "evaluation_fixtures" / "v1"

PRIVATE_SENTENCES = (
    "Tamsin counted the camels twice and still came up one short.",
    "Тамсин дважды пересчитала верблюдов и всё равно не досчиталась одного.",
    "Караван подошёл к соляным пустошам, пока жара не спала.",
)
PUBLIC_SOURCE = "Old Marrow climbed the ladder with his oil can and his bad knee."
BUNDLE_KEYS = {"bundle_version", "readonly", "hosts", "models", "prompts", "texts", "passages", "experiment",
               "tests", "compare", "journal", "problems"}


def snapshot(root):
    root = Path(root)
    if not root.exists():
        return None
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        shutil.copytree(FIXTURE, self.home)
        self.paths = Paths(self.home)
        self.out = self.home / "dist"

    def test_build_output(self):
        report = B.build(self.paths)
        snap = snapshot(self.out)
        self.assertEqual(sorted(snap), report["files"])
        self.assertIn("index.html", snap)
        self.assertIn("bundle.json", snap)
        self.assertIn("shell.js", snap)
        html = snap["index.html"].decode("utf-8")
        self.assertIn('data-static="1"', html.split("<head>")[0])
        self.assertEqual(self.out.parent, self.home)
        self.assertEqual([p.name for p in self.home.iterdir() if ".tmp-" in p.name or ".old-" in p.name], [])
        everything = b"\n".join(snap.values()).decode("utf-8", errors="replace")
        for s in PRIVATE_SENTENCES:
            self.assertNotIn(s, everything)
        self.assertNotIn("Salt Road", everything)
        self.assertIn(PUBLIC_SOURCE, snap["bundle.json"].decode("utf-8"))

    def test_bundle_shape_and_private_text_has_numbers(self):
        B.build(self.paths)
        data = json.loads((self.out / "bundle.json").read_text(encoding="utf-8"))
        self.assertTrue(BUNDLE_KEYS <= set(data))
        self.assertTrue(data["readonly"])
        self.assertNotIn("queue", data)
        self.assertNotIn("status", data)
        names = [t["name"] for t in data["texts"]]
        self.assertIn("private text", names)
        self.assertIn("The Lantern Keeper", names)
        private = next(t for t in data["texts"] if t["name"] == "private text")
        for v in private["versions"].values():
            self.assertEqual(v["source"], [])
        (test,) = data["tests"]
        self.assertTrue(any(r.get("private") for r in test["requests"]))
        self.assertTrue(test["summary"])
        # the same shape the readonly bundle gives straight from data/
        self.assertEqual(set(data), set(bundle(DataPaths(self.home), readonly=True)))

    def test_planted_private_sentence_fails_and_dist_unchanged(self):
        B.build(self.paths)
        before = snapshot(self.out)
        R.add_prompt(self.paths, "planted", "Translate it. " + PRIVATE_SENTENCES[0])
        with self.assertRaises(LeakError):
            B.build(self.paths)
        self.assertEqual(snapshot(self.out), before)

    def test_planted_sentence_first_build_writes_nothing(self):
        R.add_prompt(self.paths, "planted", PRIVATE_SENTENCES[1])
        self.assertEqual(B.main(["--home", str(self.home)]), 2)
        self.assertFalse(self.out.exists())

    def test_second_check_catches_leak_in_copied_files(self):
        site = Path(self.tmp.name) / "site"
        shutil.copytree(B.SITE, site)
        (site / "shell.css").write_text("/* " + PRIVATE_SENTENCES[0] + " */", encoding="utf-8")
        old = B.SITE
        B.SITE = site
        self.addCleanup(setattr, B, "SITE", old)
        with self.assertRaises(LeakError):
            B.build(self.paths)
        self.assertFalse(self.out.exists())

    def test_cli_out_and_rebuild_is_identical(self):
        out = Path(self.tmp.name) / "elsewhere" / "site"
        out.parent.mkdir()
        self.assertEqual(B.main(["--home", str(self.home), "--out", str(out)]), 0)
        first = snapshot(out)
        self.assertEqual(B.main(["--home", str(self.home), "--out", str(out)]), 0)
        self.assertEqual(snapshot(out), first)
        self.assertEqual([p.name for p in out.parent.iterdir()], ["site"])


if __name__ == "__main__":
    unittest.main()
