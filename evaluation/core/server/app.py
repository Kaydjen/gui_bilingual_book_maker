"""HTTP layer (stdlib) on 127.0.0.1: the JSON routes of api.Service plus the static files of core/site/."""
import json
import mimetypes
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..store import jsonl
from .api import Download, Service

SITE = Path(__file__).resolve().parent.parent / "site"
HOST = "127.0.0.1"
MAX_BODY = 64 * 1024 * 1024
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _handler(service):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def _send(self, code, payload=None, raw=None, ctype="application/json; charset=utf-8", headers=None):
            data = raw if raw is not None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            if url.path.startswith("/api/"):
                query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
                code, payload = service.handle_get(url.path, query)
                if isinstance(payload, Download):
                    return self._send(code, raw=payload.data, ctype=payload.ctype, headers=payload.headers)
                return self._send(code, payload)
            rel = "index.html" if url.path in ("", "/") else urllib.parse.unquote(url.path).lstrip("/")
            target = (SITE / rel).resolve()
            try:
                target.relative_to(SITE.resolve())
            except ValueError:
                return self._send(404, {"error": "not found"})
            if not target.is_file():
                return self._send(404, {"error": "not found"})
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            self._send(200, raw=target.read_bytes(), ctype=ctype)

        def do_POST(self):
            url = urllib.parse.urlsplit(self.path)
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length > MAX_BODY:
                    return self._send(413, {"error": "body too large"})
                text = self.rfile.read(length).decode("utf-8") if length else ""
                body = json.loads(text) if text.strip() else {}
            except (ValueError, UnicodeDecodeError):
                return self._send(400, {"error": "the body is not valid JSON"})
            code, payload = service.handle_post(url.path, body)
            self._send(code, payload)

    return Handler


def find_running(paths):
    """Base URL of a live server of this root (lock names a live pid and its port answers), else None."""
    info = jsonl.WriterLock(paths.lock).read()
    if not info or not jsonl.pid_alive(info.get("pid")) or not info.get("port"):
        return None
    url = "http://%s:%d/" % (HOST, info["port"])
    try:
        with _DIRECT.open(url + "api/bundle", timeout=3) as resp:
            return url if resp.status == 200 else None
    except (OSError, urllib.error.URLError):
        return None


def running_code(url):
    """Code version the server at `url` runs (None for a server older than this check)."""
    try:
        with _DIRECT.open(url + "api/bundle", timeout=5) as resp:
            return ((json.loads(resp.read().decode("utf-8")).get("status") or {}).get("code"))
    except (OSError, ValueError, urllib.error.URLError):
        return None


def replace_running(paths, url, wait_s=180.0):
    """Ask the server at `url` to stop (a running request finishes, the queue is paused) and wait
    until it has let go of the lock. True when it is gone."""
    req = urllib.request.Request(url + "api/stop", data=b'{"mode": "pause_stop"}',
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with _DIRECT.open(req, timeout=10):
            pass
    except (OSError, urllib.error.URLError):
        pass
    deadline = time.time() + wait_s
    while time.time() < deadline:
        info = jsonl.WriterLock(paths.lock).read()
        if not info or not jsonl.pid_alive(info.get("pid")):
            return True
        time.sleep(0.5)
    return False


def _bind(port, handler):
    """The server on `port` (the port of the server it replaces, so open tabs keep their address), else on any free port."""
    if port:
        try:
            return ThreadingHTTPServer((HOST, port), handler)
        except OSError:
            pass
    return ThreadingHTTPServer((HOST, 0), handler)


class App:
    """Service + HTTP server + exit monitor. run() blocks; start() runs it in a thread."""

    def __init__(self, service=None, home=None, open_browser=True, tick_s=1.0, port=0):
        self.service = service or Service(home)
        self.open_browser = open_browser
        self.tick_s = tick_s
        self.httpd = _bind(port, _handler(self.service))
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.url = "http://%s:%d/" % (HOST, self.port)
        self.lock = jsonl.WriterLock(self.service.paths.lock, self.port)
        self._thread = None
        self._done = threading.Event()

    def _monitor(self):
        while not self._done.wait(self.tick_s):
            try:
                if self.service.tick():
                    self.service.finalize()
                    self.httpd.shutdown()
                    return
            except Exception as exc:
                self.service.report("monitor_error", "%s: %s" % (type(exc).__name__, exc))

    def run(self):
        self.lock.acquire()  # LockHeld when another server owns this root
        try:
            self.service.start()
            threading.Thread(target=self._monitor, name="evalhub-monitor", daemon=True).start()
            if self.open_browser:
                webbrowser.open(self.url)
            self.httpd.serve_forever(poll_interval=0.2)
        finally:
            self._done.set()
            self.service.finalize()
            self.httpd.server_close()
            self.lock.release()

    def start(self):
        """Run in a background thread; returns once the lock is taken and the port listens."""
        self._thread = threading.Thread(target=self.run, name="evalhub-server", daemon=True)
        self._thread.start()
        deadline = time.time() + 10
        while not self.lock.held and time.time() < deadline:
            time.sleep(0.01)
        return self

    def stop(self):
        """Shut down as the exit rule would (export, commit, push), then wait for the thread."""
        self.httpd.shutdown()
        if self._thread:
            self._thread.join(30)

    def wait(self, timeout=None):
        if self._thread:
            self._thread.join(timeout)
        return not (self._thread and self._thread.is_alive())
