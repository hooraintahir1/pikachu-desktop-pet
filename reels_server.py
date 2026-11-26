"""
Reels server - a tiny web server that only listens on YOUR computer (127.0.0.1).

The Chrome extension pings  http://127.0.0.1:8765/reels  about once a second
while you are watching Instagram Reels. Each ping also says where the Chrome
window is and which tab number is the Reels tab, so Pikachu knows where to run.

If pings keep arriving, server.active is True. If they stop for a few seconds
(you left Reels, closed the tab, closed Chrome), it goes back to False.

When Pikachu "clicks the X", it calls request_close(). The next ping's reply
is then "close" and the extension closes that tab.

Handy for checking: with Pikachu running, open
    http://127.0.0.1:8765/status
in your browser.
"""
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORT = 8765        # if you change this, change it in the extension's background.js too
TIMEOUT = 3.0      # seconds without a ping before we decide you left Reels
CLOSE_VALID = 6.0  # a close request that nobody picks up within this many seconds is dropped


class _Server(ThreadingHTTPServer):
    # Windows: must be False, otherwise a 2nd Pikachu could share the port instead of failing.
    # Mac/Linux: True only lets you restart quickly; two live listeners are still refused.
    allow_reuse_address = (os.name != "nt")


class ReelsServer(threading.Thread):
    def __init__(self, port=PORT, timeout=TIMEOUT):
        super().__init__(daemon=True)
        self.port = port
        self.timeout = timeout
        self.last_ping = -1e9
        self.info = None              # where the Reels tab / Chrome window is (from the last ping)
        self.close_requested = False
        self.close_requested_at = 0.0
        self.close_sent = False       # True once the extension has been told "close"
        self.started_ok = False
        self.problem = ""
        self.httpd = None

        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                url = urlparse(self.path)
                if url.path == "/reels":
                    outer.last_ping = time.monotonic()
                    outer._store_info(parse_qs(url.query))
                    body = outer._reply()
                elif url.path == "/status":
                    body = f"watching reels: {outer.active}\ntab info: {outer.info}\n".encode()
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):  # keep the console quiet
                pass

        try:
            self.httpd = _Server(("127.0.0.1", port), Handler)
            self.started_ok = True
        except OSError as e:
            self.problem = f"could not open port {port} ({e}). Is Pikachu already running?"

    # ---------- used by the pet ----------
    @property
    def active(self) -> bool:
        return (time.monotonic() - self.last_ping) < self.timeout

    def request_close(self):
        """Ask the extension to close the Reels tab on its next ping."""
        self.close_requested_at = time.monotonic()
        self.close_sent = False
        self.close_requested = True

    def clear(self):
        """Forget the current Reels session (used right after closing the tab)."""
        self.last_ping = -1e9
        self.close_requested = False

    # ---------- internals ----------
    def _reply(self) -> bytes:
        if self.close_requested:
            self.close_requested = False
            if time.monotonic() - self.close_requested_at < CLOSE_VALID:
                self.close_sent = True
                return b"close"
        return b"ok"

    def _store_info(self, q):
        try:
            self.info = {
                "index": int(q["i"][0]),
                "count": int(q["n"][0]),
                "left": float(q["l"][0]),
                "top": float(q["t"][0]),
                "width": float(q["w"][0]),
                "height": float(q["h"][0]),
                "state": q.get("s", ["normal"])[0],
            }
        except (KeyError, ValueError, IndexError):
            pass  # older extension without tab info: Pikachu will just guess

    def run(self):
        if self.httpd:
            self.httpd.serve_forever()

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()