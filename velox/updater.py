"""Actualizaciones automáticas de Velox (desde GitHub Releases).

Cada versión publica dos archivos en GitHub:
    latest.json              datos de la versión, firmados con la llave privada del autor
    VeloxSetup-X.Y.Z.exe     el instalador

Velox descarga latest.json, comprueba la firma (RSA-3072, PKCS#1 v1.5 con SHA-256) con la llave
pública de abajo, descarga el instalador, comprueba su tamaño y su SHA-256, y lo ejecuta en
modo actualización. Si algo no coincide, no instala nada.
"""
import hashlib
import hmac
import base64
import json
import os
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

from . import utils

REPO = "gamestarcmg-wq/velox-download-manager"
LATEST_URL = f"https://github.com/{REPO}/releases/latest/download/latest.json"
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
# Solo para pruebas locales (la firma se exige igual).
LATEST_URL = os.environ.get("VELOX_TEST_UPDATE_URL") or LATEST_URL
DOWNLOAD_PREFIX = os.environ.get("VELOX_TEST_UPDATE_BASE") or DOWNLOAD_PREFIX
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
MANIFEST_TYPE = "velox-update"
PUBLIC_E = 65537
PUBLIC_N = int(
    "402130435767811901987033063765591861791704884169055247684607261981552810021087502481602864"
    "184436886160119409983505460688773462972409506153176091967300679300857482938718940979969041"
    "466854188089403913903562516385494435033471032417168280661428101376994961738683050721953786"
    "003438204974267460211888707456587032828318139534113201019261236216483435160927869333520911"
    "225475255513610510346709552171455972429349581562857913169032178507363461816279389051129988"
    "310930324863869333625987545616029235619642194033801887457491427704842564598451041584954813"
    "201296085830202216659650518012115936101625762069287148350271730729388760593134595205055733"
    "438782251609088692321647798578051004758987739804824988152175300091576821070648907929331173"
    "051201943512096162039443140165317588017626158164033548263845886490174524877535464891428966"
    "121125649576701557051868348579440722602518494868775695232303125000064447952054673688081140"
    "4558933735094160599688057")

_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


def parse_version(v):
    nums = []
    for part in str(v).strip().lstrip("vV").split(".")[:3]:
        digits = "".join(c for c in part if c.isdigit())
        nums.append(int(digits or 0))
    return tuple(nums + [0] * (3 - len(nums)))


def canonical(manifest):
    data = {k: v for k, v in manifest.items() if k != "signature"}
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def verify(manifest):
    """True si la firma del manifiesto es válida."""
    try:
        sig = str(manifest.get("signature", ""))
        sig = base64.urlsafe_b64decode(sig + "=" * (-len(sig) % 4))
        k = (PUBLIC_N.bit_length() + 7) // 8
        if len(sig) != k:
            return False
        info = _DIGEST_INFO + hashlib.sha256(canonical(manifest)).digest()
        expected = b"\x00\x01" + b"\xff" * (k - len(info) - 3) + b"\x00" + info
        got = pow(int.from_bytes(sig, "big"), PUBLIC_E, PUBLIC_N).to_bytes(k, "big")
        return hmac.compare_digest(got, expected)
    except Exception:
        return False


class _Opener:
    """Como urllib, pero si falla la verificación del certificado por una raíz que Windows aún no
    descargó, se la pide a Windows y reintenta. (Todo lo descargado se verifica además con la firma.)"""

    def open(self, req, timeout=30):
        import ssl
        for attempt in (0, 1):
            ctx = ssl.create_default_context()
            try:
                return urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx)).open(req, timeout=timeout)
            except urllib.error.URLError as e:
                if attempt or not utils.is_cert_error(e):
                    raise
                utils.warm_windows_certs(req.full_url)
                for host in ("objects.githubusercontent.com", "release-assets.githubusercontent.com"):
                    utils.warm_windows_certs(f"https://{host}/")


def _opener():
    return _Opener()


def _request(url):
    return urllib.request.Request(url, headers={"User-Agent": f"{utils.APP_SHORT}/{utils.VERSION}",
                                                "Cache-Control": "no-cache"})


def check(timeout=15):
    """Devuelve el manifiesto de una versión más nueva (firmado y válido), o None si no hay.

    Lanza una excepción si no se pudo consultar (sin internet, etc.).
    """
    with _opener().open(_request(LATEST_URL), timeout=timeout) as r:
        raw = r.read(256 * 1024)
    m = json.loads(raw.decode("utf-8"))
    if not isinstance(m, dict) or m.get("type") != MANIFEST_TYPE or m.get("app") != utils.APP_SHORT:
        raise ValueError("respuesta de actualización desconocida")
    if not verify(m):
        raise ValueError("la firma de la actualización no es válida")
    url = str(m.get("url", ""))
    if not url.startswith(DOWNLOAD_PREFIX):
        raise ValueError("dirección de descarga no permitida")
    if parse_version(m.get("version")) <= parse_version(utils.VERSION):
        return None
    return m


def download(m, progress=lambda done, total: None, cancelled=lambda: False):
    """Descarga el instalador de la actualización y lo verifica. Devuelve su ruta."""
    folder = os.path.join(tempfile.gettempdir(), "VeloxUpdate")
    os.makedirs(folder, exist_ok=True)
    name = f"VeloxSetup-{parse_version(m['version'])[0]}.{parse_version(m['version'])[1]}." \
           f"{parse_version(m['version'])[2]}.exe"
    path = os.path.join(folder, name)
    total = int(m.get("size") or 0)
    want = str(m.get("sha256", "")).lower()
    if os.path.isfile(path) and os.path.getsize(path) == total and _sha256(path) == want:
        progress(total, total)
        return path
    tmp = path + ".part"
    h = hashlib.sha256()
    done = 0
    with _opener().open(_request(m["url"]), timeout=30) as r, open(tmp, "wb") as f:
        while True:
            if cancelled():
                raise InterruptedError("cancelado")
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if total and done > total:
                raise ValueError("el archivo descargado es más grande de lo esperado")
            progress(done, total)
    if (total and done != total) or h.hexdigest() != want:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise ValueError("el archivo descargado no coincide con la versión publicada")
    os.replace(tmp, path)
    return path


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run_installer(path):
    """Ejecuta el instalador en modo actualización (cierra Velox, actualiza y lo vuelve a abrir)."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("_PYI", "_MEI")) and k not in ("TCL_LIBRARY", "TK_LIBRARY")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen([path, "--update"], cwd=os.path.dirname(path), env=env, close_fds=True,
                     creationflags=0x00000008 | 0x00000200)


def is_installed_copy():
    """Solo se actualiza la copia instalada con el instalador (no la de desarrollo)."""
    import sys
    from . import setup_common as sc
    if not getattr(sys, "frozen", False):
        return False
    return sc.read_manifest(os.path.dirname(os.path.abspath(sys.executable))) is not None


def due(settings, hours=12):
    return time.time() - float(settings.get("last_update_check", 0) or 0) > hours * 3600
