import json, os, shutil, subprocess, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API_KEY = os.environ.get("COMPILE_API_KEY", "")
ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")
FQBN = "arduino:avr:mega:cpu=atmega2560"
MAX_CODE = 100000
sem = threading.Semaphore(2)


class H(BaseHTTPRequestHandler):
    def _h(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Access-Control-Allow-Origin", ORIGIN)
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-API-Key")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_OPTIONS(self):
        self._h(204, {})

    def do_GET(self):
        self._h(200, {"ok": True})

    def do_POST(self):
        if self.path != "/compile":
            return self._h(404, {"ok": False, "error": "not found"})
        if API_KEY and self.headers.get("X-API-Key") != API_KEY:
            return self._h(401, {"ok": False, "error": "bad key"})
        n = int(self.headers.get("Content-Length", 0))
        if n > MAX_CODE * 2:
            return self._h(413, {"ok": False, "error": "code too large"})
        try:
            code = json.loads(self.rfile.read(n)).get("code", "")
        except Exception:
            return self._h(400, {"ok": False, "error": "bad request"})
        if not code or len(code) > MAX_CODE:
            return self._h(400, {"ok": False, "error": "empty or too large"})
        if not sem.acquire(timeout=60):
            return self._h(503, {"ok": False, "error": "busy, try again"})
        tmp = tempfile.mkdtemp()
        try:
            sk = os.path.join(tmp, "sketch")
            os.makedirs(sk)
            with open(os.path.join(sk, "sketch.ino"), "w") as f:
                f.write(code)
            out = os.path.join(tmp, "out")
            p = subprocess.run(["arduino-cli", "compile", "--fqbn", FQBN, "--output-dir", out, sk], capture_output=True, text=True, timeout=150)
            if p.returncode != 0:
                return self._h(200, {"ok": False, "error": (p.stderr or p.stdout)[-1500:]})
            with open(os.path.join(out, "sketch.ino.hex")) as f:
                self._h(200, {"ok": True, "hex": f.read()})
        except subprocess.TimeoutExpired:
            self._h(200, {"ok": False, "error": "compile timed out"})
        finally:
            sem.release()
            shutil.rmtree(tmp, ignore_errors=True)

    def log_message(self, *a):
        pass


ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", 8080))), H).serve_forever()
