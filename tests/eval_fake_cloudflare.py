"""A fake Cloudflare Workers AI server (stdlib). The model id in the path picks the behaviour:
ok, cut, empty, err500, limit429, day429, nomodel, denied; anything else answers like ok."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeCloudflare:
    def __init__(self):
        self.seen: list[dict] = []   # {path, auth, body}
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._server.daemon_threads = True
        self.base_url = f"http://127.0.0.1:{self._server.server_address[1]}/client/v4"
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)

    def start(self):
        self._thread.start()
        return self

    def stop(self):
        self._server.shutdown()
        self._server.server_close()

    @staticmethod
    def _error(code, message):
        return {"result": None, "success": False, "errors": [{"code": code, "message": message}], "messages": []}

    @staticmethod
    def _ok(text, finish="stop", **extra):
        result = {"choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": finish}],
                  "usage": {"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19, "neurons": 3.5,
                            "completion_tokens_details": {"reasoning_tokens": 2}},
                  "model": "fake-model-2026-01"}
        result.update(extra)
        return {"result": result, "success": True, "errors": [], "messages": []}

    def answer(self, kind, body):
        """(status, headers, json body)"""
        if kind == "cut":
            return 200, {}, self._ok("Half a sent", "length")
        if kind == "empty":
            return 200, {}, self._ok("", "stop")
        if kind == "err500":
            return 500, {}, self._error(3000, "Internal server error")
        if kind == "limit429":
            return 429, {"Retry-After": "7"}, self._error(3036, "Too many requests")
        if kind == "day429":
            return 429, {}, self._error(4006, "you have used up your daily free allocation of 10,000 neurons")
        if kind == "nomodel":
            return 400, {}, self._error(5007, "No such model")
        if kind == "denied":
            return 403, {}, self._error(10000, "Authentication error")
        return 200, {}, self._ok("Translated: " + body["messages"][1]["content"])

    def _handler(self):
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                body = json.loads(raw.decode("utf-8"))
                outer.seen.append({"path": self.path, "auth": self.headers.get("Authorization", ""), "body": body})
                kind = self.path.rsplit("/", 1)[-1]
                status, headers, payload = outer.answer(kind, body)
                data = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

        return H
