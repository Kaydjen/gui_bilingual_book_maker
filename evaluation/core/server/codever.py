"""Version of the code a server runs: a hash of every file under evaluation/core.

A newer EvalHub.bat start compares it with the running server's and replaces a server
that still runs older code, so the page and the server never come from different versions.
"""
import hashlib
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent
_SKIP = {"__pycache__"}


def compute(root=CORE):
    h = hashlib.sha1()
    for path in sorted(p for p in root.rglob("*") if p.is_file() and not _SKIP.intersection(p.parts)):
        h.update(path.relative_to(root).as_posix().encode("utf-8"))
        h.update(b"\0")
        h.update(path.read_bytes())
        h.update(b"\0")
    return h.hexdigest()[:16]


CODE = compute()


_seen = {"at": 0.0, "stale": False}


def stale(now, every_s=5.0):
    """True once the files on disk differ from the code this server started with (checked at most every few seconds)."""
    if not _seen["stale"] and now - _seen["at"] >= every_s:
        _seen["at"] = now
        _seen["stale"] = compute() != CODE
    return _seen["stale"]
