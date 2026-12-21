"""Motor de descargas: multi-conexión, reanudable y tolerante a cortes de red.

Cómo se garantiza que nunca se pierde el progreso:
  * El archivo se descarga a "<nombre>.velox" escribiendo cada bloque en su posición.
  * Cada segmento guarda cuántos bytes tiene ya escritos *y sincronizados en disco*
    (os.fsync); solo ese valor se guarda en downloads.json. Si el PC se apaga, al
    reanudar se continúa desde el último punto seguro.
  * Si se corta Internet, cada conexión reintenta sola con espera progresiva
    (por defecto, para siempre) y continúa donde quedó.
  * Al reanudar se vuelve a consultar el servidor: si el archivo cambió de tamaño
    se reinicia para no producir un archivo corrupto.
"""
import collections
import http.client
import os
import queue
import re
import shutil
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
import uuid
from urllib.parse import urlparse

from . import utils
from .utils import PART_EXT

CHUNK = 64 * 1024
MIN_SPLIT = 2 * 1024 * 1024
FSYNC_EVERY = 16 * 1024 * 1024
FATAL_HTTP = {400, 401, 403, 404, 405, 410, 451}
BACKOFF = [1, 2, 3, 5, 8, 13, 20, 30]

STATUS_TEXT = {
    "queued": "En cola",
    "connecting": "Conectando…",
    "downloading": "Descargando",
    "waiting": "Sin conexión, reintentando…",
    "assembling": "Finalizando…",
    "paused": "En pausa",
    "completed": "Completado",
    "error": "Error",
}
ACTIVE = {"connecting", "downloading", "waiting", "assembling"}


class FatalError(Exception):
    pass


class RangeIgnored(Exception):
    pass


# --------------------------------------------------------------------------- red
class _RedirectHandler(urllib.request.HTTPRedirectHandler):
    """Sigue redirecciones; no envía cookies a un dominio distinto."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            old_host = (urlparse(req.full_url).hostname or "").lower()
            new_host = (urlparse(newurl).hostname or "").lower()
            if old_host != new_host:
                for h in ("Cookie", "Authorization"):
                    new.remove_header(h)
        return new


_SSL = ssl.create_default_context()


def open_url(url, headers, timeout):
    global _SSL
    for attempt in (0, 1):
        opener = urllib.request.build_opener(_RedirectHandler, urllib.request.HTTPSHandler(context=_SSL))
        try:
            return opener.open(urllib.request.Request(url, headers=headers), timeout=timeout)
        except urllib.error.URLError as e:
            if attempt or not utils.is_cert_error(e):
                raise
            # Falta un certificado raíz en la copia local de Windows: pedírselo y recargar.
            utils.warm_windows_certs(url)
            _SSL = ssl.create_default_context()


def friendly_error(e):
    if isinstance(e, urllib.error.HTTPError):
        hints = {401: "requiere iniciar sesión", 403: "acceso denegado o enlace caducado",
                 404: "archivo no encontrado", 410: "el enlace ya no existe",
                 429: "demasiadas peticiones", 503: "servidor ocupado"}
        h = hints.get(e.code)
        return f"HTTP {e.code}" + (f" ({h})" if h else f" {e.reason}")
    if isinstance(e, urllib.error.URLError):
        r = e.reason
        if isinstance(r, socket.gaierror):
            return "Sin conexión a Internet (no se encuentra el servidor)"
        if isinstance(r, (TimeoutError, socket.timeout)):
            return "Tiempo de espera agotado"
        if isinstance(r, ssl.SSLError):
            return f"Error de seguridad SSL: {r}"
        if isinstance(r, ConnectionRefusedError):
            return "El servidor rechazó la conexión"
        return f"Error de red: {r}"
    if isinstance(e, (TimeoutError, socket.timeout)):
        return "Tiempo de espera agotado"
    if isinstance(e, http.client.IncompleteRead):
        return "La conexión se cortó a mitad de transferencia"
    if isinstance(e, (ConnectionError, http.client.HTTPException)):
        return f"Conexión interrumpida ({e.__class__.__name__})"
    return str(e) or e.__class__.__name__


def _disk_full(e):
    return isinstance(e, OSError) and (getattr(e, "winerror", None) in (39, 112) or e.errno == 28)


def _kill_response(resp):
    try:
        resp.fp.raw._sock.shutdown(socket.SHUT_RDWR)
    except Exception:
        pass


class ProbeResult:
    def __init__(self):
        self.final_url = ""
        self.size = -1
        self.resumable = False
        self.filename = None
        self.mime = ""
        self.etag = ""
        self.last_modified = ""


def probe(url, headers, timeout=20):
    """Consulta tamaño, nombre y si el servidor permite reanudar (Range)."""
    h = dict(headers)
    h["Range"] = "bytes=0-0"
    try:
        resp = open_url(url, h, timeout)
    except urllib.error.HTTPError as e:
        if e.code != 416:
            raise
        h.pop("Range")
        resp = open_url(url, h, timeout)
    with resp:
        hd = resp.headers
        r = ProbeResult()
        r.final_url = resp.geturl()
        if resp.status == 206:
            m = re.match(r"bytes\s+\d+-\d+/(\d+|\*)", hd.get("Content-Range", ""))
            r.size = int(m.group(1)) if m and m.group(1) != "*" else -1
            r.resumable = r.size > 0
        else:
            cl = (hd.get("Content-Length") or "").strip()
            r.size = int(cl) if cl.isdigit() else -1
            r.resumable = False
        name = utils.filename_from_cd(hd.get("Content-Disposition"))
        if not name:
            name = utils.filename_from_url(r.final_url or url)
        r.filename = utils.sanitize_filename(name)
        r.mime = hd.get_content_type() if hd.get("Content-Type") else ""
        r.etag = hd.get("ETag", "") or ""
        r.last_modified = hd.get("Last-Modified", "") or ""
    return r


class RateLimiter:
    """Limitador global de velocidad (cubeta de fichas)."""

    def __init__(self):
        self.rate = 0
        self.lock = threading.Lock()
        self.allowance = 0.0
        self.last = time.monotonic()

    def set_rate(self, bps):
        with self.lock:
            self.rate = max(0, int(bps))
            self.allowance = 0.0
            self.last = time.monotonic()

    def consume(self, n, halt):
        while True:
            with self.lock:
                rate = self.rate
                if rate <= 0:
                    return
                now = time.monotonic()
                cap = max(rate, n)
                self.allowance = min(cap, self.allowance + (now - self.last) * rate)
                self.last = now
                if self.allowance >= n:
                    self.allowance -= n
                    return
                wait = (n - self.allowance) / rate
            if halt.wait(min(wait, 0.25)):
                return


# --------------------------------------------------------------------------- tarea
class Segment:
    __slots__ = ("start", "end", "downloaded", "saved", "active")

    def __init__(self, start, end, downloaded=0):
        self.start = int(start)
        self.end = int(end)
        self.downloaded = int(downloaded)
        self.saved = int(downloaded)
        self.active = False

    @property
    def pos(self):
        return self.start + self.downloaded

    def remaining(self):
        return -1 if self.end < 0 else max(0, self.end - self.pos + 1)

    def done(self):
        return self.end >= 0 and self.pos > self.end


class DownloadTask:
    FIELDS = {
        "id": "", "url": "", "filename": "", "save_dir": "", "category": "General",
        "referrer": "", "cookies": "", "user_agent": "", "total_size": -1,
        "resumable": False, "etag": "", "last_modified": "", "mime": "", "status": "paused",
        "error": "", "created": 0.0, "completed_at": 0.0, "connections": 8,
        "resume_on_start": False, "force_single": False, "name_locked": False,
    }

    def __init__(self, manager, **kw):
        self.m = manager
        for k, default in self.FIELDS.items():
            v = kw.get(k, default)
            setattr(self, k, v if v is not None else default)
        if not self.id:
            self.id = uuid.uuid4().hex[:12]
        if not self.created:
            self.created = time.time()
        self.segments = [Segment(*s) for s in kw.get("segments") or []]
        self.lock = threading.RLock()
        self._thread = None
        self._stop = threading.Event()
        self._halt = threading.Event()
        self._responses = set()
        self._fatal = None
        self._range_ignored = False
        self.force = False
        self.speed = 0.0
        self._last_sample = None
        self.retrying = 0
        self.last_error = ""
        self.log = collections.deque(maxlen=60)

    # ---- propiedades
    @property
    def path(self):
        return os.path.join(self.save_dir, self.filename)

    @property
    def part_path(self):
        return self.path + PART_EXT

    def downloaded(self):
        if self.status == "completed":
            return max(self.total_size, 0)
        with self.lock:
            return sum(s.downloaded for s in self.segments)

    def progress(self):
        if self.status == "completed":
            return 100.0
        if self.total_size and self.total_size > 0:
            return min(100.0, self.downloaded() * 100.0 / self.total_size)
        return None

    def eta(self):
        if self.total_size > 0 and self.speed > 1 and self.status in ("downloading", "waiting"):
            return (self.total_size - self.downloaded()) / self.speed
        return None

    def segments_snapshot(self):
        with self.lock:
            return [(s.start, s.end, s.downloaded, s.active) for s in self.segments]

    def is_running(self):
        return self._thread is not None and self._thread.is_alive()

    def to_dict(self):
        d = {k: getattr(self, k) for k in self.FIELDS}
        with self.lock:
            d["segments"] = [[s.start, s.end, s.saved] for s in self.segments]
        return d

    def note(self, msg):
        self.log.append(time.strftime("%H:%M:%S ") + msg)

    def _set_status(self, stop, status):
        with self.lock:
            if not stop.is_set():
                self.status = status

    def request_headers(self):
        h = {
            "User-Agent": self.user_agent or self.m.settings["user_agent"],
            "Accept": "*/*",
            "Accept-Encoding": "identity",
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        }
        if self.referrer:
            h["Referer"] = self.referrer
        if self.cookies:
            h["Cookie"] = self.cookies
        return h

    # ---- control
    def start(self):
        with self.lock:
            if self.is_running() and not self._stop.is_set():
                return
            old = self._thread
            self._stop = threading.Event()
            self._halt = threading.Event()
            self.status = "connecting"
            self.error = ""
            self.last_error = ""
            stop, halt = self._stop, self._halt
            self._thread = threading.Thread(target=self._run_wrapper, args=(old, stop, halt),
                                            daemon=True, name=f"task-{self.id}")
            self._thread.start()

    def pause(self, status="paused"):
        with self.lock:
            self._stop.set()
            self._halt.set()
            if self.status != "completed":
                self.status = status
            self.speed = 0.0
            self.force = False
        for r in list(self._responses):
            _kill_response(r)

    def wait(self, timeout=None):
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(timeout)

    # ---- ejecución
    def _run_wrapper(self, old, stop, halt):
        if old is not None:
            old.join()
        try:
            while self._run_once(stop, halt):
                pass
        except FatalError as e:
            self._fail(stop, str(e))
        except Exception as e:  # nunca dejar la tarea en un estado raro
            self._fail(stop, f"Error inesperado: {friendly_error(e)}")
        finally:
            self.speed = 0.0
            self.retrying = 0
            self.m._task_finished(self)

    def _fail(self, stop, msg):
        with self.lock:
            if not stop.is_set():
                self.status = "error"
                self.error = msg
        self.note("ERROR: " + msg)

    def _retry(self, halt, fn, what):
        attempt = 0
        while not halt.is_set():
            try:
                return fn()
            except urllib.error.HTTPError as e:
                err = e
                attempt += 1
                if e.code in FATAL_HTTP and attempt >= 3:
                    raise FatalError(friendly_error(e) + ". Si el enlace caducó usa 'Actualizar dirección'.")
            except Exception as e:
                err = e
                attempt += 1
            mx = self.m.settings["max_retries"]
            if mx and attempt > mx:
                raise FatalError(f"{what}: {friendly_error(err)}")
            self.last_error = friendly_error(err)
            self.note(f"{what}: {self.last_error} (reintento {attempt})")
            with self.lock:
                self.retrying += 1
                if not halt.is_set():
                    self.status = "waiting"
            halt.wait(BACKOFF[min(attempt - 1, len(BACKOFF) - 1)])
            with self.lock:
                self.retrying -= 1
        return None

    def _run_once(self, stop, halt):
        """Devuelve True si hay que reiniciar el ciclo (cambio de modo)."""
        self._set_status(stop, "connecting")
        timeout = self.m.settings["timeout"]
        info = self._retry(halt, lambda: probe(self.url, self.request_headers(), timeout), "Conectando")
        if info is None:
            return False
        if self.force_single:
            info.resumable = False

        with self.lock:
            has_progress = any(s.downloaded > 0 for s in self.segments)
            reason = None
            if has_progress:
                if not info.resumable:
                    reason = "el servidor no permite reanudar; se descargará desde el inicio"
                elif self.total_size != info.size:
                    reason = "el archivo del servidor cambió de tamaño; se reinicia"
                elif not os.path.exists(self.part_path):
                    reason = "no se encontró el archivo temporal; se reinicia"
            if not has_progress and not self.name_locked and info.filename \
                    and info.filename != self.filename and not os.path.exists(self.part_path):
                # usar el nombre real que indica el servidor (Content-Disposition)
                old_cat = self.category
                new_cat = utils.category_for(info.filename)
                if old_cat == "General" and new_cat != old_cat and \
                        os.path.normcase(self.save_dir) == os.path.normcase(self.m.default_dir(old_cat)):
                    self.category = new_cat
                    self.save_dir = self.m.default_dir(new_cat)
                new_path = utils.unique_path(os.path.join(self.save_dir, info.filename),
                                             self.m.taken_paths(exclude=self))
                self.filename = os.path.basename(new_path)
            self.name_locked = True
            if reason:
                self.note("Aviso: " + reason)
                self.segments = []
            elif has_progress:
                self.note("Reanudando desde " + utils.human_size(self.downloaded()))
            self.total_size = info.size
            self.resumable = info.resumable
            self.etag, self.last_modified = info.etag, info.last_modified
            if info.mime:
                self.mime = info.mime
            total = self.total_size

        os.makedirs(self.save_dir, exist_ok=True)
        need = max(0, total - self.downloaded()) if total > 0 else 0
        free = shutil.disk_usage(self.save_dir).free
        if need > free and not os.path.exists(self.part_path):
            raise FatalError(f"Espacio insuficiente: se necesitan {utils.human_size(need)} "
                             f"y hay {utils.human_size(free)} libres")

        # preparar archivo temporal
        mode = "r+b" if os.path.exists(self.part_path) else "w+b"
        with open(self.part_path, mode) as f:
            utils.make_sparse(f)
            if total > 0 and os.path.getsize(self.part_path) != total:
                utils.set_file_size(f, total)

        with self.lock:
            if not self.segments:
                if total > 0 and self.resumable:
                    n = max(1, min(int(self.connections), max(1, total // MIN_SPLIT)))
                    size = total // n
                    self.segments = [Segment(i * size, (i + 1) * size - 1 if i < n - 1 else total - 1)
                                     for i in range(n)]
                else:
                    self.segments = [Segment(0, total - 1 if total > 0 else -1)]
            for s in self.segments:
                s.active = False

        if total == 0:
            self._finalize(stop)
            return False

        self._fatal = None
        self._range_ignored = False
        self._set_status(stop, "downloading")
        n_workers = int(self.connections) if (self.resumable and total > 0) else 1
        self.note(f"Descargando con {n_workers} conexión(es)" if n_workers > 1 else "Descargando con 1 conexión")
        workers = [threading.Thread(target=self._worker, args=(halt,), daemon=True) for _ in range(n_workers)]
        for w in workers:
            w.start()
            time.sleep(0.05)
        for w in workers:
            w.join()
        self.m.mark_dirty()

        if stop.is_set():
            return False
        if self._range_ignored:
            with self.lock:
                self.force_single = True
                self.resumable = False
                self.segments = []
            self.note("El servidor ignora descargas por partes; se usa una sola conexión")
            return True
        if self._fatal:
            raise FatalError(self._fatal)
        with self.lock:
            complete = all(s.done() for s in self.segments)
        if not complete:
            raise FatalError("La descarga se detuvo incompleta")
        self._finalize(stop)
        return False

    def _finalize(self, stop):
        self._set_status(stop, "assembling")
        with self.lock:
            written = sum(s.downloaded for s in self.segments)
            total = self.total_size
        if total > 0 and written != total:
            raise FatalError(f"Tamaño final incorrecto ({written} de {total} bytes)")
        if total < 0:
            with open(self.part_path, "r+b") as f:
                utils.set_file_size(f, written)
        final = self.path
        if os.path.exists(final):
            final = utils.unique_path(final, self.m.taken_paths(exclude=self))
        for attempt in range(10):  # el antivirus puede bloquear el archivo un instante
            try:
                os.replace(self.part_path, final)
                break
            except PermissionError:
                if attempt == 9:
                    raise FatalError("No se pudo renombrar el archivo final (¿está en uso?)")
                time.sleep(0.5)
        with self.lock:
            self.filename = os.path.basename(final)
            self.total_size = written
            self.segments = []
            self.status = "completed"
            self.completed_at = time.time()
            self.error = ""
        self.note("Descarga completada")

    def _acquire(self):
        with self.lock:
            for s in self.segments:
                if not s.active and not s.done():
                    s.active = True
                    return s
            if not (self.resumable and self.total_size > 0):
                return None
            cand = None
            for s in self.segments:
                if s.active and not s.done() and s.remaining() > MIN_SPLIT:
                    if cand is None or s.remaining() > cand.remaining():
                        cand = s
            if cand is None:
                return None
            # división dinámica: una conexión libre ayuda con la parte más lenta
            mid = cand.pos + cand.remaining() // 2
            new = Segment(mid, cand.end)
            cand.end = mid - 1
            new.active = True
            self.segments.append(new)
            return new

    def _worker(self, halt):
        while not halt.is_set() and self._fatal is None and not self._range_ignored:
            seg = self._acquire()
            if seg is None:
                return
            try:
                self._run_segment(seg, halt)
            finally:
                with self.lock:
                    seg.active = False

    def _set_fatal(self, halt, msg):
        if self._fatal is None:
            self._fatal = msg
        halt.set()
        for r in list(self._responses):
            _kill_response(r)

    def _run_segment(self, seg, halt):
        attempt = 0
        http_fail = 0
        while not halt.is_set():
            if seg.done():
                return
            before = seg.downloaded
            try:
                self._fetch(seg, halt)
                if seg.done() or halt.is_set():
                    return
                raise ConnectionError("La conexión se cerró antes de tiempo")
            except RangeIgnored:
                self._range_ignored = True
                halt.set()
                for r in list(self._responses):
                    _kill_response(r)
                return
            except FatalError as e:
                self._set_fatal(halt, str(e))
                return
            except urllib.error.HTTPError as e:
                err = e
                if e.code == 416:
                    with self.lock:
                        self.segments = []
                    self._set_fatal(halt, "El archivo cambió en el servidor. Reinicia la descarga.")
                    return
                if e.code in FATAL_HTTP:
                    http_fail += 1
                    if http_fail >= 3:
                        self._set_fatal(halt, friendly_error(e) + ". Si el enlace caducó usa 'Actualizar dirección'.")
                        return
            except Exception as e:
                err = e
                if _disk_full(e):
                    self._set_fatal(halt, "El disco está lleno")
                    return
                if isinstance(e, PermissionError):
                    self._set_fatal(halt, f"Sin permiso para escribir: {e}")
                    return
            if halt.is_set():
                return
            if seg.downloaded > before:
                attempt = 0
            attempt += 1
            mx = self.m.settings["max_retries"]
            if mx and attempt > mx:
                self._set_fatal(halt, f"Demasiados reintentos: {friendly_error(err)}")
                return
            self.last_error = friendly_error(err)
            self.note(f"Conexión: {self.last_error} (reintento {attempt})")
            with self.lock:
                self.retrying += 1
            halt.wait(BACKOFF[min(attempt - 1, len(BACKOFF) - 1)])
            with self.lock:
                self.retrying -= 1

    def _fetch(self, seg, halt):
        with self.lock:
            pos, end = seg.pos, seg.end
        headers = self.request_headers()
        use_range = self.resumable and self.total_size > 0
        if use_range:
            headers["Range"] = f"bytes={pos}-{end}"
        elif pos > 0:
            with self.lock:  # sin soporte de reanudación: empezar de cero
                seg.downloaded = 0
                seg.saved = 0
            pos = 0
        resp = open_url(self.url, headers, self.m.settings["timeout"])
        self._responses.add(resp)
        try:
            if halt.is_set():
                return
            if use_range:
                if resp.status != 206:
                    if not (pos == 0 and len(self.segments) == 1):
                        raise RangeIgnored()
                else:
                    cr = resp.headers.get("Content-Range", "")
                    m = re.match(r"bytes\s+(\d+)-", cr)
                    if m and int(m.group(1)) != pos:
                        raise RangeIgnored()
            with open(self.part_path, "r+b", buffering=0) as f:
                f.seek(pos)
                unsynced = 0
                last_sync = time.monotonic()
                try:
                    while not halt.is_set():
                        with self.lock:
                            allowed = (seg.end - seg.pos + 1) if seg.end >= 0 else CHUNK
                        if allowed <= 0:
                            break
                        want = min(CHUNK, allowed)
                        self.m.limiter.consume(want, halt)
                        data = resp.read(want)
                        if not data:
                            if seg.end < 0:
                                if seg.pos == 0:
                                    raise FatalError("El servidor no envió ningún dato")
                                with self.lock:
                                    seg.end = seg.pos - 1
                            break
                        with self.lock:
                            allowed = (seg.end - seg.pos + 1) if seg.end >= 0 else len(data)
                        n = min(len(data), allowed)
                        if n <= 0:
                            break
                        mv = memoryview(data)[:n]
                        while mv:
                            w = f.write(mv)
                            mv = mv[w:]
                        with self.lock:
                            seg.downloaded += n
                        unsynced += n
                        # punto seguro: cada 16 MB o cada 2 s, lo que ocurra antes
                        if unsynced >= FSYNC_EVERY or time.monotonic() - last_sync >= 2.0:
                            os.fsync(f.fileno())
                            with self.lock:
                                seg.saved = seg.downloaded
                            unsynced = 0
                            last_sync = time.monotonic()
                finally:
                    try:
                        os.fsync(f.fileno())
                    except OSError:
                        pass
                    with self.lock:
                        seg.saved = seg.downloaded
        finally:
            self._responses.discard(resp)
            try:
                resp.close()
            except Exception:
                pass


# --------------------------------------------------------------------------- gestor
class DownloadManager:
    def __init__(self, settings, db_path=None):
        self.settings = settings
        self.path = db_path or os.path.join(utils.app_data_dir(), "downloads.json")
        self.lock = threading.RLock()
        self.tasks = {}
        self.events = queue.Queue()
        self.limiter = RateLimiter()
        self._dirty = False
        self._closing = False
        self.apply_settings()
        self._load()
        self._tick_thread = threading.Thread(target=self._tick_loop, daemon=True, name="manager-tick")
        self._tick_thread.start()

    # ---- persistencia
    def _load(self):
        data = utils.read_json(self.path) or {}
        for d in data.get("downloads", []):
            try:
                t = DownloadTask(self, **d)
            except Exception:
                continue
            if t.status in ACTIVE or t.resume_on_start:
                t.status = "queued"
            t.resume_on_start = False
            self.tasks[t.id] = t

    def save(self):
        with self.lock:
            data = {"version": 1, "downloads": [t.to_dict() for t in self.tasks.values()]}
            self._dirty = False
        try:
            utils.write_json_atomic(self.path, data)
        except OSError:
            self._dirty = True

    def mark_dirty(self):
        self._dirty = True

    def apply_settings(self):
        self.limiter.set_rate(int(self.settings["speed_limit_kbps"]) * 1024)

    # ---- consultas
    def list_tasks(self):
        with self.lock:
            return list(self.tasks.values())

    def get(self, tid):
        with self.lock:
            return self.tasks.get(tid)

    def find_by_url(self, url):
        with self.lock:
            return [t for t in self.tasks.values() if t.url == url]

    def taken_paths(self, exclude=None):
        with self.lock:
            return [t.path for t in self.tasks.values() if t is not exclude and t.status != "completed"]

    def default_dir(self, category):
        base = self.settings["base_dir"]
        return os.path.join(base, category) if self.settings["use_category_folders"] else base

    # ---- acciones
    def add(self, url, filename=None, save_dir=None, category=None, referrer="", cookies="",
            user_agent="", connections=None, start=True, force=True, size=-1, resumable=False, mime="",
            name_locked=None):
        if name_locked is None:
            name_locked = bool(filename)
        filename = utils.sanitize_filename(filename or utils.filename_from_url(url))
        category = category or utils.category_for(filename)
        save_dir = save_dir or self.default_dir(category)
        os.makedirs(save_dir, exist_ok=True)
        path = utils.unique_path(os.path.join(save_dir, filename), self.taken_paths())
        t = DownloadTask(self, url=url, filename=os.path.basename(path), save_dir=save_dir,
                         category=category, referrer=referrer or "", cookies=cookies or "",
                         user_agent=user_agent or "", total_size=size if size else -1,
                         resumable=resumable, mime=mime or "", name_locked=name_locked,
                         connections=int(connections or self.settings["connections"]),
                         status="queued" if start else "paused")
        t.force = bool(start and force)
        t.note("Añadida: " + url)
        with self.lock:
            self.tasks[t.id] = t
        self.mark_dirty()
        self.save()
        self.events.put(("added", t.id))
        return t

    def resume(self, tid, force=True):
        t = self.get(tid)
        if not t or t.status == "completed" or (t.is_running() and t.status in ACTIVE):
            return
        with t.lock:
            t.status = "queued"
            t.error = ""
            t.force = force
        self.mark_dirty()

    def pause(self, tid):
        t = self.get(tid)
        if t and t.status != "completed":
            t.pause()
            self.mark_dirty()

    def pause_all(self):
        for t in self.list_tasks():
            if t.status in ACTIVE or t.status == "queued":
                t.pause()
        self.mark_dirty()

    def resume_all(self):
        for t in self.list_tasks():
            if t.status in ("paused", "error"):
                self.resume(t.id, force=False)

    def remove(self, tid, delete_file=False):
        t = self.get(tid)
        if not t:
            return
        t.pause()
        with self.lock:
            self.tasks.pop(tid, None)
        self.save()

        def cleanup():
            t.wait(15)
            try:
                if os.path.exists(t.part_path):
                    os.remove(t.part_path)
                if delete_file and t.status == "completed" and os.path.exists(t.path):
                    os.remove(t.path)
            except OSError:
                pass

        threading.Thread(target=cleanup, daemon=True).start()

    def restart(self, tid):
        t = self.get(tid)
        if not t:
            return
        t.pause()

        def do():
            t.wait(15)
            with t.lock:
                t.segments = []
                t.total_size = -1
                t.force_single = False
                t.error = ""
            try:
                if os.path.exists(t.part_path):
                    os.remove(t.part_path)
            except OSError:
                pass
            if t.status == "completed":
                t.filename = os.path.basename(utils.unique_path(t.path, self.taken_paths(exclude=t)))
            with t.lock:
                t.status = "paused"
            t.note("Reiniciada desde cero")
            self.resume(tid)

        threading.Thread(target=do, daemon=True).start()

    def update_url(self, tid, url):
        t = self.get(tid)
        if not t:
            return
        was_active = t.status in ACTIVE or t.status == "queued"
        t.pause()
        t.url = url
        t.note("Dirección actualizada: " + url)
        self.mark_dirty()
        if was_active or t.status == "error":
            self.resume(tid)

    def clear_completed(self):
        with self.lock:
            for tid in [k for k, t in self.tasks.items() if t.status == "completed"]:
                self.tasks.pop(tid)
        self.save()

    # ---- ciclo interno
    def _task_finished(self, t):
        t.force = False
        self.mark_dirty()
        if t.status == "completed":
            self.events.put(("completed", t.id))
        elif t.status == "error":
            self.events.put(("error", t.id))

    def _tick_loop(self):
        last_save = 0.0
        while not self._closing:
            time.sleep(0.5)
            if self._closing:
                break
            now = time.monotonic()
            tasks = self.list_tasks()
            running = 0
            for t in tasks:
                b = t.downloaded()
                if t.status in ACTIVE and t._last_sample:
                    lb, lt = t._last_sample
                    inst = max(0.0, (b - lb) / max(1e-3, now - lt))
                    t.speed = inst if t.speed == 0 else t.speed * 0.65 + inst * 0.35
                else:
                    t.speed = 0.0
                t._last_sample = (b, now)
                with t.lock:
                    if t.status in ("downloading", "waiting") and t.is_running():
                        t.status = "waiting" if (t.retrying and t.speed < 512) else "downloading"
                if t.status in ACTIVE:
                    running += 1
                    self._dirty = True
            maxc = max(1, int(self.settings["max_concurrent"]))
            for t in tasks:
                if t.status == "queued" and (t.force or running < maxc):
                    t.start()
                    running += 1
            if self._dirty and now - last_save >= 1.0:
                last_save = now
                self.save()

    def active_count(self):
        return sum(1 for t in self.list_tasks() if t.status in ACTIVE)

    def shutdown(self, timeout=6.0):
        self._closing = True
        tasks = self.list_tasks()
        for t in tasks:
            if t.status in ACTIVE or t.status == "queued":
                t.resume_on_start = True
                t.pause()
        deadline = time.monotonic() + timeout
        for t in tasks:
            t.wait(max(0.1, deadline - time.monotonic()))
        self.save()
