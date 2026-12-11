"""python -m evaluation.core.server [--no-browser] [--home DIR]

Starts the server of this evaluation root, or only opens the page of the one already running."""
import argparse
import os
import sys
import webbrowser

from ..store import jsonl
from ..store.paths import Paths
from . import codever
from .app import App, find_running, replace_running, running_code


def main(argv=None):
    ap = argparse.ArgumentParser(prog="evaluation.core.server")
    ap.add_argument("--no-browser", action="store_true", help="do not open the page")
    ap.add_argument("--home", help="evaluation root (default: env EVALHUB_HOME or the evaluation folder)")
    args = ap.parse_args(argv)
    if sys.stdout is None:  # started without a console (pythonw)
        sys.stdout = sys.stderr = open(os.devnull, "w")
    paths = Paths(args.home)
    url = find_running(paths)
    port = 0
    if url and running_code(url) != codever.CODE:
        print("the running server has older code: replacing it")
        if not replace_running(paths, url):
            print("the old server did not stop in time: " + url)
            return 2
        port = int(url.rstrip("/").rsplit(":", 1)[1])
        url = None
    if url:
        if not args.no_browser:
            webbrowser.open(url)
        print("already running: " + url)
        return 0
    try:
        app = App(home=args.home, open_browser=not args.no_browser, port=port)
        print("listening on " + app.url)
        app.run()
    except jsonl.LockHeld as exc:
        print(str(exc))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
