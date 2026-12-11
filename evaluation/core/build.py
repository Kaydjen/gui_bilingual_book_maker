"""Static build of the page: python -m evaluation.core.build [--home DIR] [--out DIR]

Steps: 1) export data/ from private/ (a LeakError stops everything, exit code 2);
2) bundle.json = the read-only bundle of data/; 3) a second leak check: every private
sentence is searched in bundle.json and in every file about to be copied; 4) the page
(core/site/) is copied with index.html marked static. The tree is built in a temporary
folder next to the output and swapped in at the end, so a failed build leaves the
previous output untouched. Serve the folder over http (the page loads ./bundle.json).
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

from .server import hostlookup
from .server.bundle import DataPaths, bundle
from .store import jsonl
from .store.export import LeakError, build_outputs, export, find_leaks
from .store.ids import new_ulid
from .store.paths import Paths

SITE = Path(__file__).resolve().parent / "site"
MARK_FROM = '<html lang="en">'
MARK_TO = '<html lang="en" data-static="1">'
SKIP = ("__pycache__",)


class BuildError(Exception):
    pass


def _site_files():
    out = {}
    for root, dirs, files in os.walk(SITE):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for f in files:
            p = Path(root) / f
            out[p.relative_to(SITE).as_posix()] = p.read_bytes()
    return out


def _json_bytes(data):
    import json
    return (json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")


def build(paths=None, out=None):
    """Returns {"out": str, "files": [...]}. Raises LeakError or BuildError; the output is untouched then."""
    paths = paths or Paths()
    out = Path(out) if out is not None else paths.home / "dist"
    export(paths)  # LeakError propagates, nothing written to out
    files = _site_files()
    html = files.get("index.html", b"").decode("utf-8")
    if MARK_FROM not in html:
        raise BuildError("index.html has no %s to mark as static" % MARK_FROM)
    files["index.html"] = html.replace(MARK_FROM, MARK_TO, 1).encode("utf-8")
    files["bundle.json"] = _json_bytes(bundle(DataPaths(paths.home, paths.experiment), readonly=True,
                                              hosts=hostlookup.all_hosts()))  # schemas: code, no keys
    _outputs, secrets = build_outputs(paths)
    leaks = find_leaks(files, secrets)
    if leaks:
        raise LeakError(leaks)
    token = new_ulid()
    tmp = out.parent / (out.name + ".tmp-" + token)
    old = out.parent / (out.name + ".old-" + token)
    try:
        for rel in sorted(files):
            target = tmp / rel
            os.makedirs(target.parent, exist_ok=True)
            with open(target, "wb") as f:
                f.write(files[rel])
        if out.exists():
            os.rename(out, old)
        try:
            os.rename(tmp, out)
        except OSError:
            if old.exists():
                os.rename(old, out)
            raise
        shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"out": str(out), "files": sorted(files)}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="evaluation.core.build")
    ap.add_argument("--home", help="evaluation root (default: env EVALHUB_HOME or the evaluation folder)")
    ap.add_argument("--out", help="output folder (default: <home>/dist)")
    args = ap.parse_args(argv)
    try:
        report = build(Paths(args.home), args.out)
    except LeakError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except BuildError as exc:
        print("build failed: " + str(exc), file=sys.stderr)
        return 1
    print("built %d files into %s" % (len(report["files"]), report["out"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
