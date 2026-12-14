"""The queue runner: one worker thread takes the tests in queue order; inside a test each model has its
own lane (one request at a time per model, the models at once).

Rules (what each host answer does):
  MinuteLimit          wait retry_after, send the same request again
  DayLimit             the request is given back ("lost"), the queue is paused with the reason
  Throttled            the request is given back, EVERY Google request waits retry_after (other hosts
                       go on, also inside a test with several models); Throttled with abort pauses the whole queue with the reason
  AppBusy              the request is given back, Google tests are skipped and tried again in 60 s
  Unavailable          retried after 10, 30, 60 s; then the request is "error" and the test goes on
  BadRequest, InvalidKey, ModelNotFound
                       the request is "error", the test is "failed"
After a start the queue is paused; only continue_() resumes it.
"""
import threading
import time

from ..hosts import base
from ..experiments.e0 import tests as e0tests
from ..store import jsonl, records
from . import hostlookup

UNAVAILABLE_WAITS = (10, 30, 60)
APP_BUSY_RETRY = 60
MINUTE_DEFAULT_WAIT = 20
MINUTE_MAX_WAIT = 300
MINUTE_MAX_TRIES = 30
GOOGLE = "google"
NEXT, LEAVE, FAILED = "next", "leave", "failed"


class Runner:
    def __init__(self, paths, lock, cfg_fn, clock=time.monotonic, sleep=None, on_test_done=None):
        self.paths, self.lock, self.cfg_fn = paths, lock, cfg_fn
        self.clock = clock
        self._interrupt = threading.Event()
        self._sleep = sleep or (lambda seconds: self._interrupt.wait(seconds))
        self.on_test_done = on_test_done
        self._cv = threading.Condition()
        self._thread = None
        self._stop = False
        self.paused = True
        self.paused_reason = ""
        self.running = None
        self.google_until = 0.0
        self.google_blocked_by_app = False
        self._jobs = []             # host ids waiting for an availability check
        self.checks = {}            # host id -> {"state": "queued"|"running", "done", "total"}
        self._job_running = False

    # ------------------------------------------------------------ control
    def start(self):
        """Recover what a restart left behind, then start the worker (queue paused)."""
        with self.lock:
            e0tests.recover_lost(self.paths)
            queue = records.live_queue(self.paths)
            for uid, st in records.read_state(self.paths.tests_file)[0].items():
                if st.get("state") == "running":
                    records.set_test_state(self.paths, uid, "queued" if uid in queue else "paused")
        self._thread = threading.Thread(target=self._loop, name="evalhub-runner", daemon=True)
        self._thread.start()

    def shutdown(self, wait=True):
        with self._cv:
            self._stop = True
            self._cv.notify_all()
        self._interrupt.set()
        if wait and self._thread is not None:
            self._thread.join(30)

    def continue_(self):
        with self._cv:
            self.paused = False
            self.paused_reason = ""
            self._cv.notify_all()

    def pause(self, reason=""):
        with self._cv:
            self.paused = True
            self.paused_reason = reason

    def wake(self):
        with self._cv:
            self._cv.notify_all()

    def is_running(self):
        return self.running is not None or self._job_running

    def request_check(self, host_id):
        """Queue the availability check of a host; it runs between tests (never while a test runs).
        Already queued or running: nothing changes."""
        with self._cv:
            if host_id in self.checks:
                return False
            self.checks[host_id] = {"state": "queued"}
            self._jobs.append(host_id)
            self._cv.notify_all()
        return True

    def check_states(self):
        with self._cv:
            return {h: dict(v) for h, v in self.checks.items()}

    def _run_job(self, host_id):
        from . import hostlookup
        host = hostlookup.all_hosts().get(host_id)
        with self._cv:
            self.checks[host_id] = {"state": "running", "done": 0, "total": 0}
            self._job_running = True

        def progress(done, total):
            with self._cv:
                self.checks[host_id] = {"state": "running", "done": done, "total": total}

        result = {"ok": False, "error": "host has no availability check", "results": {}}
        try:
            if host is not None and hasattr(host, "check_models"):
                result = host.check_models(self.cfg_fn(), progress, lambda: self._stop)
        except Exception as exc:  # the run fails with its reason; the worker goes on
            result = {"ok": False, "error": "%s: %s" % (type(exc).__name__, base.scrub(str(exc))), "results": {}}
        try:
            with self.lock:
                records.add_model_check(self.paths, host_id, result.get("results") or {}, bool(result.get("ok")),
                                        result.get("error") or "")
        except (OSError, ValueError):
            pass
        finally:
            with self._cv:
                self.checks.pop(host_id, None)
                self._job_running = False

    def status(self):
        return {"running": dict(self.running) if self.running else None, "paused": self.paused,
                "paused_reason": self.paused_reason, "google_blocked_by_app": self.google_blocked_by_app,
                "google_pause_s": max(0, int(self.google_until - self.clock()))}

    # ------------------------------------------------------------ helpers
    def _journal(self, test_uid, event, detail=""):
        try:
            with self.lock:
                records.journal(self.paths, test_uid, event, detail)
        except (OSError, ValueError):
            pass

    def _set_state(self, uid, state):
        with self.lock:
            records.set_test_state(self.paths, uid, state)

    def _queue(self):
        with self.lock:
            return records.live_queue(self.paths)

    def _blocked_now(self, host_id):
        return host_id == GOOGLE and self.clock() < self.google_until

    def _item_hosts(self, test_uid, items):
        """Host id of each item (its arm's model decides)."""
        with self.lock:
            test = records.read_state(self.paths.tests_file)[0].get(test_uid) or {}
            models = records.read_state(self.paths.models)[0]
        arms = records.arms_of(test)
        out = []
        for item in items:
            arm = int(item.get("arm") or 0)
            model = models.get(arms[arm]["model"]) if arm < len(arms) else None
            out.append((model or {}).get("host"))
        return out

    def _runnable(self, test_uid, items):
        """The items whose host is not paused now (Google is paused for the whole key pool)."""
        if self.clock() >= self.google_until:
            return list(items)
        hosts = self._item_hosts(test_uid, items)
        return [i for i, h in zip(items, hosts) if not self._blocked_now(h)]

    def _test_blocked(self, test_uid):
        """True when every request still to do waits for a paused host."""
        if self.clock() >= self.google_until:
            return False
        with self.lock:
            try:
                items = e0tests.pending(self.paths, test_uid)
            except (e0tests.TestError, ValueError, KeyError):
                return False
        return bool(items) and not self._runnable(test_uid, items)

    def _remove_from_queue(self, uid):
        with self.lock:
            if uid in records.live_queue(self.paths):
                records.queue_remove(self.paths, uid)

    # ------------------------------------------------------------ loop
    def _next_test(self):
        if self.paused:
            return None
        for uid in self._queue():
            if self._test_blocked(uid):
                continue
            return uid
        return None

    def _loop(self):
        while True:
            if self._stop:
                return
            with self._cv:
                job = self._jobs.pop(0) if self._jobs else None
            if job is not None:
                self._run_job(job)  # same thread as the tests: a check never overlaps a test
                continue
            uid = self._next_test()  # takes the store lock: never while holding the condition
            if uid is None:
                with self._cv:
                    if not self._stop:
                        self._cv.wait(0.5)
                continue
            try:
                self._run_test(uid)
            except Exception as exc:  # a bug must not kill the worker; the test is failed and noted
                self._fail_test(uid, "internal error: %s: %s" % (type(exc).__name__, exc))

    def _fail_test(self, uid, detail):
        with self.lock:
            try:
                records.journal(self.paths, uid, "failed", detail)
                records.set_test_state(self.paths, uid, "failed")
                if uid in records.live_queue(self.paths):
                    records.queue_remove(self.paths, uid)
            except (OSError, ValueError) as exc:
                records.fail_test(self.paths, uid, exc)
        self.running = None

    # A test with several models runs one lane per model (host + model name): each lane sends its own
    # requests one after another at that model's pace, and does not wait for the other lanes.
    def _lanes(self, uid, items):
        """lane key -> its items, in order (arms with the same model share a lane)."""
        with self.lock:
            test = records.read_state(self.paths.tests_file)[0].get(uid) or {}
            models = records.read_state(self.paths.models)[0]
        arms = records.arms_of(test)
        lanes = {}
        for item in items:
            arm = int(item.get("arm") or 0)
            m = models.get(arms[arm]["model"]) if arm < len(arms) else None
            key = ((m or {}).get("host"), (m or {}).get("model")) if m else ("arm", arm)
            lanes.setdefault(key, []).append(item)
        return lanes

    def _mark(self, uid, name, on):
        with self._cv:
            names = [n for n in (self.running or {}).get("requests") or [] if n != name]
            if on:
                names.append(name)
            self.running = {"test": uid, "request": names[0] if names else None, "requests": names}

    def _lane(self, uid, key, halt):
        """Run the items of one lane until it has none, the test halts, or its host is paused."""
        while not halt:
            if self._stop or self.paused or uid not in self._queue():
                return
            with self.lock:
                items = e0tests.pending(self.paths, uid)
            mine = self._lanes(uid, items).get(key) or []
            ready = self._runnable(uid, mine)
            if not ready:
                return
            outcome = self._do_item(uid, ready[0])
            if outcome in (LEAVE, FAILED):
                halt.append(outcome)
                return

    def _run_test(self, uid):
        self.running = {"test": uid, "request": None, "requests": []}
        self._set_state(uid, "running")
        try:
            while True:
                if self._stop or self.paused:
                    self._set_state(uid, "paused")
                    return
                if uid not in self._queue():
                    self._set_state(uid, "paused")
                    return
                with self.lock:
                    items = e0tests.pending(self.paths, uid)
                if not items:
                    self._finish(uid)
                    return
                ready = self._runnable(uid, items)
                if not ready:
                    self._set_state(uid, "queued")
                    return
                halt = []
                keys = list(self._lanes(uid, ready))
                if len(keys) == 1:
                    self._lane(uid, keys[0], halt)
                else:
                    errors = []

                    def lane(key):
                        try:
                            self._lane(uid, key, halt)
                        except BaseException as exc:  # handed to this thread, below
                            errors.append(exc)
                            halt.append(FAILED)
                    threads = [threading.Thread(target=lane, args=(k,), name="evalhub-lane", daemon=True)
                               for k in keys]
                    for t in threads:
                        t.start()
                    for t in threads:
                        t.join()
                    if errors:
                        raise errors[0]
                if FAILED in halt:
                    return
                if LEAVE in halt:
                    if self.paused:
                        self._set_state(uid, "paused")
                    else:
                        self._set_state(uid, "queued")
                    return
        except jsonl.StoreWriteError as exc:
            with self.lock:
                records.fail_test(self.paths, uid, exc)
                try:
                    if uid in records.live_queue(self.paths):
                        records.queue_remove(self.paths, uid)
                except OSError:
                    pass
        finally:
            self.running = None

    def _finish(self, uid):
        with self.lock:
            records.set_test_state(self.paths, uid, "done")
            records.queue_remove(self.paths, uid)
            records.journal(self.paths, uid, "done", "")
        self.running = None
        if self.on_test_done:
            try:
                self.on_test_done(uid)
            except Exception as exc:
                self._journal(uid, "after_test_error", "%s: %s" % (type(exc).__name__, exc))

    # ------------------------------------------------------------ one request
    def _do_item(self, uid, item):
        try:
            with self.lock:
                prep = e0tests.begin(self.paths, hostlookup.all_hosts(), uid, item)
        except (e0tests.TestError, ValueError, KeyError) as exc:
            self._fail_test(uid, "cannot build %s: %s" % (item.get("name"), exc))
            return FAILED
        self._mark(uid, prep.item["name"], True)
        try:
            return self._send(uid, prep)
        finally:
            self._mark(uid, prep.item["name"], False)

    def _send(self, uid, prep):
        is_google = prep.host.id == GOOGLE
        retries = unavailable = minute = 0
        while True:
            try:
                reply = prep.host.send(self.cfg_fn(), prep.model, prep.settings, prep.system, prep.user)
            except base.MinuteLimit as exc:
                minute += 1
                if minute > MINUTE_MAX_TRIES:
                    return self._error(prep, uid, exc, retries)
                wait = exc.retry_after if exc.retry_after is not None else MINUTE_DEFAULT_WAIT
                retries += 1
                self._sleep(min(max(wait, 0), MINUTE_MAX_WAIT))
                if self._stop:
                    return self._give_back(prep, "stopped while waiting", retries)
                continue
            except base.DayLimit as exc:
                self._give_back(prep, "day limit", retries)
                reason = "%s: daily limit reached (%s)" % (prep.host.id, exc)
                self._journal(uid, "day_limit", reason)
                self.pause(reason)
                return LEAVE
            except base.Throttled as exc:
                self._give_back(prep, "throttled", retries)
                if exc.abort:
                    reason = "%s: sending stopped, the service keeps refusing (%s)" % (prep.host.id, exc)
                    self._journal(uid, "throttled_abort", reason)
                    self.pause(reason)
                else:
                    self.google_until = self.clock() + (exc.retry_after or 0)
                    self._journal(uid, "throttled", "every Google test waits %ss" % exc.retry_after)
                return LEAVE
            except base.AppBusy as exc:
                self._give_back(prep, "app busy", retries)
                self.google_blocked_by_app = True
                self.google_until = self.clock() + APP_BUSY_RETRY
                self._journal(uid, "app_busy", str(exc))
                return LEAVE
            except base.Unavailable as exc:
                if unavailable < len(UNAVAILABLE_WAITS):
                    wait = UNAVAILABLE_WAITS[unavailable]
                    unavailable += 1
                    retries += 1
                    self._sleep(wait)
                    if self._stop:
                        return self._give_back(prep, "stopped while waiting", retries)
                    continue
                return self._error(prep, uid, exc, retries)
            except (base.BadRequest, base.InvalidKey, base.ModelNotFound) as exc:
                with self.lock:
                    e0tests.fail(self.paths, prep, exc, retries)
                self._fail_test(uid, "%s: %s" % (type(exc).__name__, exc))
                return FAILED
            except base.HostError as exc:
                return self._error(prep, uid, exc, retries)
            except Exception as exc:
                with self.lock:
                    e0tests.fail(self.paths, prep, "%s: %s" % (type(exc).__name__, exc), retries)
                self._fail_test(uid, "host failure: %s: %s" % (type(exc).__name__, exc))
                return FAILED
            if is_google:
                self.google_blocked_by_app = False
            with self.lock:
                e0tests.complete(self.paths, prep, reply, retries)
            return NEXT

    def _give_back(self, prep, reason, retries):
        with self.lock:
            e0tests.abandon(self.paths, prep, reason, retries)
        return LEAVE

    def _error(self, prep, uid, exc, retries):
        with self.lock:
            e0tests.fail(self.paths, prep, exc, retries)
        self._journal(uid, "request_error", "%s: %s" % (prep.item["name"], exc))
        return NEXT
