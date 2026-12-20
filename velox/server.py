"""Servidor local (solo 127.0.0.1) que recibe las descargas capturadas por la extensión."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import setup_common, utils

ALLOWED_ORIGINS = ("chrome-extension://", "moz-extension://", "extension://")
MAX_BODY = 256 * 1024


class _Server(ThreadingHTTPServer):
    # En Windows SO_REUSEADDR permitiría que dos programas usen el mismo puerto.
    allow_reuse_address = False
    daemon_threads = True


class LocalServer:
    def __init__(self, settings, on_add, on_show, port=utils.SERVER_PORT, on_quit=None):
        self.settings = settings
        self.on_add = on_add
        self.on_show = on_show
        self.on_quit = on_quit
        self.port = port
        self.httpd = None
        self.last_contact = 0.0
        self.browsers = {}          # navegador -> última vez que la extensión dio señales
        self.ext_ids = set()        # identificadores de la extensión vistos (para la mensajería nativa)
        self.on_ext_id = None

    def start(self):
        server = self
        allowed_hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

        class Handler(BaseHTTPRequestHandler):
            server_version = "VeloxDM"

            def log_message(self, *a):
                pass

            def _origin(self):
                return self.headers.get("Origin")

            def _allowed(self):
                # Bloquea páginas web (y DNS-rebinding): solo extensiones o programas locales.
                if self.headers.get("Host") not in allowed_hosts:
                    return False
                o = self._origin()
                return o is None or o.startswith(ALLOWED_ORIGINS)

            def _send(self, code, obj):
                body = json.dumps(obj).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                o = self._origin()
                if o and o.startswith(ALLOWED_ORIGINS):
                    self.send_header("Access-Control-Allow-Origin", o)
                self.end_headers()
                self.wfile.write(body)

            def do_OPTIONS(self):
                if not self._allowed():
                    self.send_response(403)
                    self.end_headers()
                    return
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", self._origin() or "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.end_headers()

            def do_GET(self):
                if not self._allowed():
                    return self._send(403, {"error": "forbidden"})
                if self.path.split("?")[0] == "/ping":
                    hit = setup_common.extension_ping(self.path, self.headers)
                    if hit:                                   # solo cuenta la extensión del navegador
                        server.last_contact = time.time()
                        server.browsers[hit[0]] = server.last_contact
                        if hit[1] and hit[1] not in server.ext_ids:
                            server.ext_ids.add(hit[1])
                            if server.on_ext_id:
                                server.on_ext_id(hit[1])
                    s = server.settings
                    return self._send(200, {
                        "app": utils.APP_SHORT, "version": utils.VERSION,
                        "enabled": s["browser_capture"], "capture_all": s["capture_all"],
                        "extensions": s.capture_extensions(), "min_size_kb": s["min_capture_kb"],
                        "ext_version": utils.VERSION,
                    })
                self._send(404, {"error": "not found"})

            def do_POST(self):
                if not self._allowed():
                    return self._send(403, {"error": "forbidden"})
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = 0
                if n <= 0 or n > MAX_BODY:
                    return self._send(400, {"error": "bad body"})
                try:
                    data = json.loads(self.rfile.read(n).decode("utf-8"))
                    assert isinstance(data, dict)
                except Exception:
                    return self._send(400, {"error": "bad json"})
                path = self.path.split("?")[0]
                if path == "/add":
                    url = str(data.get("url") or "")[:8192]
                    if not utils.is_http_url(url):
                        return self._send(400, {"error": "url inválida"})
                    payload = {
                        "url": url,
                        "filename": str(data.get("filename") or "")[:400],
                        "referrer": str(data.get("referrer") or "")[:4096],
                        "cookies": str(data.get("cookies") or "")[:65536],
                        "user_agent": str(data.get("user_agent") or "")[:1024],
                        "size": int(data.get("size") or 0) if str(data.get("size") or "0").isdigit() else 0,
                        "mime": str(data.get("mime") or "")[:200],
                        "source": str(data.get("source") or "browser")[:20],
                    }
                    server.on_add(payload)
                    return self._send(200, {"ok": True})
                if path == "/show":
                    server.on_show()
                    return self._send(200, {"ok": True})
                if path == "/quit" and server.on_quit and self._origin() is None:
                    # Solo programas locales (instalador / desinstalador), nunca el navegador.
                    server.on_quit()
                    return self._send(200, {"ok": True})
                self._send(404, {"error": "not found"})

        try:
            self.httpd = _Server(("127.0.0.1", self.port), Handler)
        except OSError:
            return False
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="local-server").start()
        return True

    def connected_browsers(self, within=180):
        now = time.time()
        return sorted(b for b, t in self.browsers.items() if now - t < within)

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None
