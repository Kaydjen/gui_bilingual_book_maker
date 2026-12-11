"""private/ is its own git repository: pull at start, commit after work, push when there is a remote.

Never raises into the server: every step returns a result and failures are reported to `report`
(journal + status). Pushing is off when env EVALHUB_NO_PUSH is set.
"""
import os
import subprocess

NO_PUSH_ENV = "EVALHUB_NO_PUSH"
ATTRIBUTES = "* text eol=lf\n"
IGNORE = "state/\n"
FALLBACK_IDENTITY = ("-c", "user.name=evalhub", "-c", "user.email=evalhub@localhost")
# The server runs without a console (pythonw): on Windows each git call would open a console window for a moment.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class GitSync:
    def __init__(self, paths, cfg_fn, report=None):
        self.paths = paths
        self.cfg_fn = cfg_fn
        self.report = report or (lambda event, detail: None)
        self.not_pushed = 0
        self.last_error = ""

    # ------------------------------------------------------------ plumbing
    @property
    def root(self):
        return str(self.paths.private)

    def git(self, *args, check=False):
        cmd = ["git", "-C", self.root] + list(args)
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 timeout=300, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        except (OSError, subprocess.SubprocessError) as exc:
            return 127, "", "%s: %s" % (type(exc).__name__, exc)
        return res.returncode, res.stdout.strip(), res.stderr.strip()

    def _identity(self):
        code, out, _ = self.git("config", "user.email")
        return () if code == 0 and out else FALLBACK_IDENTITY

    def has_origin(self):
        code, out, _ = self.git("remote")
        return code == 0 and "origin" in out.split()

    def push_enabled(self):
        return not os.environ.get(NO_PUSH_ENV)

    # ------------------------------------------------------------ steps
    def setup(self):
        """git init when needed, .gitattributes, .gitignore, remote origin from the config."""
        root = self.paths.private
        root.mkdir(parents=True, exist_ok=True)
        if not (root / ".git").exists():
            code, _, err = self.git("init")
            if code != 0:
                self._note("git_init_failed", err)
                return False
        for name, text in ((".gitattributes", ATTRIBUTES), (".gitignore", IGNORE)):
            f = root / name
            if not f.exists():
                f.write_text(text, encoding="utf-8", newline="\n")
        url = (self.cfg_fn() or {}).get("remote") or ""
        if url:
            code, cur, _ = self.git("remote", "get-url", "origin")
            if code != 0:
                self.git("remote", "add", "origin", url)
            elif cur != url:
                self.git("remote", "set-url", "origin", url)
        return True

    def pull(self):
        """ff-only pull at start when origin exists. Returns True when nothing went wrong.

        An empty remote is nothing to pull. A fresh private/ (no commit yet, e.g. a second computer) takes
        the remote branch as it is; a local branch without upstream is linked to the remote one first."""
        if not self.has_origin():
            return True
        code, _, err = self.git("fetch", "origin")
        if code != 0:
            self._note("pull_failed", err or "git fetch failed")
            return False
        code, heads, _ = self.git("ls-remote", "--heads", "origin")
        branches = [ln.split("refs/heads/", 1)[1] for ln in heads.splitlines() if "refs/heads/" in ln]
        if code != 0 or not branches:
            return True  # empty remote: the first push creates it
        has_commit = self.git("rev-parse", "--verify", "-q", "HEAD")[0] == 0
        if not has_commit:
            _, current, _ = self.git("symbolic-ref", "--short", "HEAD")
            branch = current if current in branches else ("main" if "main" in branches else
                                                         "master" if "master" in branches else branches[0])
            # -f: the only files a fresh private/ has are the default .gitattributes / .gitignore of setup()
            code, _, err = self.git("checkout", "-f", "-B", branch, "--track", "origin/" + branch)
            if code != 0:
                self._note("pull_failed", err or "git checkout of the remote branch failed")
                return False
            return True
        if self.git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")[0] != 0:
            _, current, _ = self.git("symbolic-ref", "--short", "HEAD")
            if current not in branches:
                return True  # nothing of this branch on the remote yet: the next push publishes it
            self.git("branch", "--set-upstream-to", "origin/" + current)
        code, _, err = self.git("pull", "--ff-only")
        if code != 0:
            self._note("pull_failed", err or "git pull failed")
            return False
        return True

    def has_changes(self):
        code, out, _ = self.git("status", "--porcelain")
        return code == 0 and bool(out)

    def commit(self):
        """Commit all changes as "<n> changes". Returns True if a commit was made."""
        code, out, err = self.git("add", "-A")
        if code != 0:
            self._note("add_failed", err)
            return False
        code, out, _ = self.git("status", "--porcelain")
        n = len([ln for ln in out.splitlines() if ln.strip()])
        if code != 0 or n == 0:
            return False
        code, _, err = self.git(*self._identity(), "commit", "-q", "-m", "%d changes" % n)
        if code != 0:
            self._note("commit_failed", err)
            return False
        return True

    def count_not_pushed(self):
        code, out, _ = self.git("rev-list", "--count", "HEAD", "--not", "--remotes=origin")
        if code != 0 or not out.isdigit():
            return 0  # no commits yet
        return int(out)

    def push(self):
        """Push when a remote exists and pushing is on; updates `not_pushed`."""
        if not self.has_origin() or not self.push_enabled():
            self.not_pushed = 0 if not self.has_origin() else self.count_not_pushed()
            return False
        code, _, err = self.git("push", "-u", "origin", "HEAD")
        self.not_pushed = self.count_not_pushed()
        if code != 0:
            self._note("push_failed", err or "git push failed")
            return False
        return True

    def sync(self):
        """commit, then push (retries older unpushed commits too)."""
        made = self.commit()
        self.push()
        return made

    def _note(self, event, detail):
        self.last_error = "%s: %s" % (event, detail)
        try:
            self.report(event, detail)
        except Exception:
            pass
