"""Pruebas del motor: descarga, pausa, corte de red, cierre del programa, servidores sin Range.

Ejecutar:  python tests/test_engine.py
"""
import hashlib
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from velox.config import Settings  # noqa: E402
from velox.engine import DownloadManager  # noqa: E402

SIZE = 24 * 1024 * 1024
DATA = os.urandom(SIZE)
SHA = hashlib.sha256(DATA).hexdigest()
PORT = 47399
RATE = 3 * 1024 * 1024  # bytes/s por conexión


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    mode = "range"  # range | norange | unknown

    conns = set()

    def log_message(self, *a):
        pass

    def setup(self):
        super().setup()
        Handler.conns.add(self.connection)

    def do_GET(self):
        mode = Handler.mode
        rng = self.headers.get("Range")
        start, end = 0, SIZE - 1
        if mode == "range" and rng:
            m = re.match(r"bytes=(\d+)-(\d*)", rng)
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else SIZE - 1
            end = min(end, SIZE - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{SIZE}")
            self.send_header("Accept-Ranges", "bytes")
        else:
            self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", 'attachment; filename="juego prueba.bin"')
        if mode != "unknown":
            self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Connection", "close")
        self.end_headers()
        pos = start
        try:
            while pos <= end:
                chunk = DATA[pos:min(end + 1, pos + 64 * 1024)]
                self.wfile.write(chunk)
                pos += len(chunk)
                time.sleep(len(chunk) / RATE)
        except (ConnectionError, OSError):
            pass
        self.close_connection = True


class Server:
    def __init__(self):
        self.httpd = None

    def start(self):
        for _ in range(50):
            try:
                self.httpd = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
                break
            except OSError:
                time.sleep(0.2)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        # cortar conexiones abiertas, como si se cayera Internet
        import socket
        for c in list(Handler.conns):
            try:
                c.shutdown(socket.SHUT_RDWR)
                c.close()
            except OSError:
                pass
        Handler.conns.clear()


URL = f"http://127.0.0.1:{PORT}/files/juego.bin"


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def wait_status(t, statuses, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        if t.status in statuses:
            return True
        time.sleep(0.1)
    return False


def wait_progress(t, frac, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        if t.downloaded() >= SIZE * frac:
            return True
        time.sleep(0.05)
    return False


def make(tmp, name="m"):
    s = Settings(os.path.join(tmp, f"{name}-settings.json"))
    s.update(base_dir=os.path.join(tmp, "dl"), connections=6, max_concurrent=3)
    return DownloadManager(s, db_path=os.path.join(tmp, f"{name}-db.json"))


def check(t, label):
    assert t.status == "completed", f"{label}: estado {t.status} {t.error}"
    assert sha_file(t.path) == SHA, f"{label}: hash distinto"
    assert not os.path.exists(t.part_path)
    print(f"  OK  {label}  ->  {os.path.basename(t.path)}  ({len(t.log)} eventos)")


def main():
    tmp = tempfile.mkdtemp(prefix="velox-test-")
    srv = Server()
    srv.start()
    try:
        print("1) Descarga multi-conexión")
        m = make(tmp, "a")
        t = m.add(URL)
        assert wait_status(t, {"completed", "error"}, 60)
        check(t, "descarga normal")
        assert t.filename.startswith("juego prueba")

        print("2) Pausa y reanudación")
        t = m.add(URL)
        assert wait_progress(t, 0.3)
        m.pause(t.id)
        t.wait(10)
        got = t.downloaded()
        time.sleep(0.5)
        m.resume(t.id)
        assert wait_status(t, {"completed", "error"}, 60)
        check(t, f"pausa a {got * 100 // SIZE}% y reanudar")

        print("3) Se cae la conexión a mitad de descarga")
        t = m.add(URL)
        assert wait_progress(t, 0.35)
        srv.stop()
        time.sleep(4)
        print("     estado durante el corte:", t.status, "|", t.last_error)
        assert t.status in ("waiting", "downloading", "connecting")
        srv.start()
        assert wait_status(t, {"completed", "error"}, 90)
        check(t, "corte de red y recuperación automática")

        print("4) Se cierra el programa a mitad de descarga")
        t = m.add(URL)
        assert wait_progress(t, 0.4)
        tid = t.id
        m.shutdown()
        m2 = DownloadManager(m.settings, db_path=m.path)
        t2 = m2.get(tid)
        print(f"     progreso guardado al reabrir: {t2.downloaded() * 100 // SIZE}%")
        assert t2.downloaded() > SIZE * 0.3
        assert wait_status(t2, {"completed", "error"}, 60)
        check(t2, "reapertura y continuación")
        m2.shutdown()

        print("5) Servidor sin soporte de reanudación")
        Handler.mode = "norange"
        m3 = make(tmp, "b")
        t = m3.add(URL)
        assert wait_status(t, {"completed", "error"}, 60)
        check(t, "una conexión sin Range")
        print("     reanudable:", t.resumable)

        print("6) Tamaño desconocido")
        Handler.mode = "unknown"
        t = m3.add(URL)
        assert wait_status(t, {"completed", "error"}, 60)
        check(t, "tamaño desconocido")
        m3.shutdown()
        print("\nTODAS LAS PRUEBAS PASARON")
    finally:
        try:
            srv.stop()
        except Exception:
            pass
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
