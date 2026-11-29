"""The solver as a small HTTP service, run in its own container: `python -m solver.worker`.

POST /solve takes the input frames (solver.wire) and returns the result frames. Every request needs the
bearer token in WORKER_TOKEN. The process exits after WORKER_IDLE_SECONDS without an authorised request,
or after WORKER_MAX_SECONDS, so a forgotten container stops costing money. A solve running at that age
gets WORKER_GRACE_SECONDS to finish.
"""
import hmac
import os
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from solver.job import solve_in_subprocess
from solver.wire import pack, unpack

PORT          = int(os.getenv("WORKER_PORT", 8080))
IDLE_SECONDS  = float(os.getenv("WORKER_IDLE_SECONDS", 300))
MAX_SECONDS   = float(os.getenv("WORKER_MAX_SECONDS", 3600))
GRACE_SECONDS = float(os.getenv("WORKER_GRACE_SECONDS", 600))
MAX_BODY      = 5_000_000


class Worker(ThreadingHTTPServer):
    def __init__(self, token: str, port: int = PORT):
        super().__init__(("0.0.0.0", port), Handler)
        self.token       = token
        self.solve_lock  = threading.Lock()  # a solve takes the whole machine
        self.solving     = 0
        self.last_active = time.monotonic()


class Handler(BaseHTTPRequestHandler):

    def _authorised(self) -> bool:
        expected = f"Bearer {self.server.token}"
        if hmac.compare_digest(self.headers.get("Authorization", "").encode(), expected.encode()):
            self.server.last_active = time.monotonic()
            return True
        self._reply(401)
        return False

    def _reply(self, status: int, body: bytes = b""):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self._authorised():
            self._reply(200 if self.path == "/health" else 404)

    def do_POST(self):
        if not self._authorised():
            return
        length = int(self.headers.get("Content-Length", 0))
        if self.path != "/solve" or not 0 < length <= MAX_BODY:
            return self._reply(400)
        data = self.rfile.read(length)
        self.server.solving += 1
        try:
            with self.server.solve_lock:
                result = pack(solve_in_subprocess(**unpack(data)))
            self._reply(200, result)
        except Exception as error:
            traceback.print_exc()
            self._reply(500, f"{type(error).__name__}: {error}".encode())
        finally:
            self.server.solving -= 1
            self.server.last_active = time.monotonic()

    def log_message(self, format, *args):
        pass  # health checks would drown the solver log


def serve(worker: Worker, idle_seconds: float = IDLE_SECONDS, max_seconds: float = MAX_SECONDS, tick: float = 5.0,
          grace_seconds: float = GRACE_SECONDS):
    """Serve until idle too long or past the maximum lifetime, letting a running solve finish."""
    started = time.monotonic()

    def watch():
        while True:
            time.sleep(tick)
            now = time.monotonic()
            age = now - started
            idle = now - worker.last_active > idle_seconds
            if age > max_seconds + grace_seconds or (not worker.solving and (idle or age > max_seconds)):
                print("[worker] shutting down", flush=True)
                return worker.shutdown()

    threading.Thread(target=watch, daemon=True).start()
    worker.serve_forever()


if __name__ == "__main__":
    print(f"[worker] listening on {PORT}, idle limit {IDLE_SECONDS:.0f}s", flush=True)
    serve(Worker(os.environ["WORKER_TOKEN"]))
    os._exit(0)  # don't wait for a solve that outlived the maximum lifetime
