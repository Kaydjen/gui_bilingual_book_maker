"""When the server may exit.

  idle exit      no page ping for IDLE_S seconds, no request running, and the queue is empty or paused
  "now"          /api/stop while nothing is busy: exit at once
  "pause_stop"   /api/stop while busy: the queue is paused (by the caller), the current request
                 finishes, then exit
  "background"   /api/stop while busy: keep running; exit when nothing runs and the queue is empty
                 or paused
The caller commits, pushes and exports before it really exits.
"""
import time

IDLE_S = 180.0
PING_EVERY_S = 20


class Life:
    def __init__(self, clock=time.monotonic, idle_s=IDLE_S):
        self.clock = clock
        self.idle_s = idle_s
        self.last_ping = clock()
        self.stop_mode = None

    def ping(self):
        self.last_ping = self.clock()

    def request_stop(self, mode, busy):
        """Remember a stop request; returns the mode really used ("now" when nothing is busy)."""
        if mode not in ("pause_stop", "background"):
            raise ValueError("mode must be 'pause_stop' or 'background'")
        self.stop_mode = mode if busy else "now"
        return self.stop_mode

    def should_exit(self, running, queue_empty, paused):
        if self.stop_mode in ("now", "pause_stop"):
            return not running
        if self.stop_mode == "background":
            return not running and (queue_empty or paused)
        quiet = self.clock() - self.last_ping >= self.idle_s
        return quiet and not running and (queue_empty or paused)
