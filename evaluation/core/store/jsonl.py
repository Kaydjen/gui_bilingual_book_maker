"""Append-only JSONL files and the one-writer lock.

Rules: a line is written with open(..., "a"), one write, flush, fsync. A torn
last line (a crash in the middle of a write) is skipped and reported on read,
never repaired; the next append starts on a fresh line.
"""
import json
import os
import time
from pathlib import Path


class StoreWriteError(OSError):
    """A write to the store failed; `path` is the file that was being written."""

    def __init__(self, path, cause):
        super().__init__("cannot write %s: %s" % (path, cause))
        self.path = str(path)
        self.cause = cause


class LockHeld(RuntimeError):
    """Another live process holds the writer lock."""

    def __init__(self, path, info):
        super().__init__("writer lock %s is held by pid %s (port %s)"
                         % (path, info.get("pid"), info.get("port")))
        self.path = str(path)
        self.info = info


def dumps_line(record):
    """Serialise one record the way every file in the store does."""
    return json.dumps(record, ensure_ascii=False, separators=(",", ":"))


def _sync_dir_create(path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)


def append_line(path, record):
    """Append one record as one line; durable when the call returns."""
    line = dumps_line(record)
    if "\n" in line or "\r" in line:  # json.dumps escapes them; guard anyway
        raise ValueError("record serialises to more than one line")
    data = (line + "\n").encode("utf-8")
    try:
        _sync_dir_create(path)
        if os.path.exists(path) and os.path.getsize(path) > 0:
            with open(path, "rb") as probe:
                probe.seek(-1, os.SEEK_END)
                if probe.read(1) != b"\n":
                    data = b"\n" + data  # end the torn line, keep it as is
        with open(path, "ab") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except OSError as exc:
        raise StoreWriteError(path, exc) from exc


def create_new_file(path, data):
    """Create a file that must not exist yet (bytes), durable on return."""
    try:
        _sync_dir_create(path)
        with open(path, "xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        raise
    except OSError as exc:
        raise StoreWriteError(path, exc) from exc


class Problem:
    """A line that could not be used: its number (from 1), kind, raw text."""

    def __init__(self, line_no, kind, raw):
        self.line_no, self.kind, self.raw = line_no, kind, raw

    def __repr__(self):
        return "Problem(%d, %r)" % (self.line_no, self.kind)


class ReadResult:
    def __init__(self, records, problems):
        self.records = records
        self.problems = problems

    @property
    def torn(self):
        return [p for p in self.problems if p.kind == "torn"]


def read_lines(path):
    """Read a JSONL file. Missing file = empty result.

    A last line that does not parse is reported as kind "torn"; an unparsable
    line elsewhere is kind "bad". Both are skipped.
    """
    p = Path(path)
    if not p.exists():
        return ReadResult([], [])
    raw = p.read_bytes()
    chunks = raw.split(b"\n")
    ends_with_newline = raw.endswith(b"\n") or raw == b""
    if ends_with_newline and chunks:
        chunks.pop()
    records, problems = [], []
    for i, chunk in enumerate(chunks, 1):
        if not chunk.strip():
            continue
        text = chunk.decode("utf-8", errors="replace")
        last = i == len(chunks)
        try:
            rec = json.loads(text)
            if not isinstance(rec, dict):
                raise ValueError("not an object")
            records.append(rec)
        except ValueError:
            problems.append(Problem(i, "torn" if last else "bad", text))
    return ReadResult(records, problems)


# ---------------------------------------------------------------- lock

def pid_alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() == 5  # access denied: alive, not ours
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


class WriterLock:
    """One server at a time: private/state/lock.json = {pid, port, started}.

    A lock whose pid is dead (or that was released, pid 0) is taken over.
    The lock is state, not data: it is rewritten in place, and release only
    marks it free (pid 0), nothing is removed.
    """

    def __init__(self, path, port=0):
        self.path = Path(path)
        self.port = port
        self.held = False

    def read(self):
        try:
            info = json.loads(self.path.read_text(encoding="utf-8"))
            return info if isinstance(info, dict) else None
        except (OSError, ValueError):
            return None

    def _payload(self, pid):
        return json.dumps({"pid": pid, "port": self.port if pid else 0,
                           "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})

    def acquire(self):
        if self.held:
            return self
        _sync_dir_create(self.path)
        mine = os.getpid()
        try:
            with open(self.path, "x", encoding="utf-8", newline="\n") as f:
                f.write(self._payload(mine))
                f.flush()
                os.fsync(f.fileno())
            self.held = True
            return self
        except FileExistsError:
            pass
        info = self.read()
        if info is not None and pid_alive(info.get("pid")):
            raise LockHeld(self.path, info)
        with open(self.path, "w", encoding="utf-8", newline="\n") as f:  # take over
            f.write(self._payload(mine))
            f.flush()
            os.fsync(f.fileno())
        again = self.read()
        if again is None or again.get("pid") != mine:
            raise LockHeld(self.path, again or {})
        self.held = True
        return self

    def release(self):
        if not self.held:
            return
        with open(self.path, "w", encoding="utf-8", newline="\n") as f:
            f.write(self._payload(0))
            f.flush()
            os.fsync(f.fileno())
        self.held = False

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()
