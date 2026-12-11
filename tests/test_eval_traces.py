"""Guard: the files of the evaluation hub carry no working-notes vocabulary."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Built from parts so that this file does not contain the words itself.
FORBIDDEN = [".a" + "i/", ".a" + "i\\", "cla" + "ude", "a" + "i agent", "anthro" + "pic"]
SKIP_DIRS = {"private", "data", "dist", "__pycache__"}
SUFFIXES = {".py", ".md", ".txt", ".json", ".jsonl", ".html", ".css", ".js", ".bat", ".sh", ".yml", ".yaml"}


def _walk(base, skip_dirs=()):
    for path in sorted(base.rglob("*")):
        rel_parts = path.relative_to(base).parts
        if any(part in skip_dirs for part in rel_parts[:-1]):
            continue
        if path.is_file() and path.suffix.lower() in SUFFIXES:
            yield path


def files_to_check():
    found = list(_walk(ROOT / "evaluation", SKIP_DIRS))
    tests = ROOT / "tests"
    for path in sorted(tests.iterdir()):
        if path.is_file() and (path.name.startswith("eval") or path.name.startswith("test_eval")):
            found.append(path)
    for sub in ("evaluation_fixtures", "eval_fake_host"):
        found.extend(_walk(tests / sub, {"__pycache__"}))
    return [p for p in found if p.resolve() != Path(__file__).resolve()]


class TracesTest(unittest.TestCase):
    def test_no_forbidden_words(self):
        files = files_to_check()
        self.assertTrue(files, "no files were found to check")
        hits = []
        for path in files:
            text = path.read_text(encoding="utf-8", errors="replace")
            for no, line in enumerate(text.splitlines(), 1):
                low = line.lower()
                for word in FORBIDDEN:
                    if word in low:
                        hits.append("%s:%d: %r" % (path.relative_to(ROOT).as_posix(), no, word))
        for hit in hits:
            print(hit)
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
