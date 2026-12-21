"""Utilidades generales: formatos, nombres de archivo, rutas de Windows."""
import ctypes
import json
import os
import re
import subprocess
import sys
from urllib.parse import unquote, urlparse

APP_NAME = "Velox Download Manager"
APP_SHORT = "VeloxDM"
VERSION = "1.3.1"
SERVER_PORT = int(os.environ.get("VELOX_TEST_PORT") or 47320)   # la variable solo se usa en pruebas
PART_EXT = ".velox"

CATEGORIES = ["General", "Comprimidos", "Documentos", "Música", "Programas",
              "Videos", "Imágenes", "Juegos"]

_EXT = {
    "Comprimidos": "zip rar 7z tar gz tgz bz2 xz zst iso img cab lz lzh arj bin cue",
    "Documentos": "pdf doc docx xls xlsx ppt pptx txt rtf odt ods odp epub mobi csv",
    "Música": "mp3 wav flac aac ogg oga m4a wma opus aiff mid midi",
    "Programas": "exe msi msix msixbundle appx apk xapk dmg pkg deb rpm appimage jar",
    "Videos": "mp4 mkv avi mov wmv flv webm m4v mpg mpeg 3gp ts vob",
    "Imágenes": "jpg jpeg png gif webp bmp svg tif tiff ico heic psd",
}
EXT_TO_CAT = {e: c for c, s in _EXT.items() for e in s.split()}


# --------------------------------------------------------------------------- formatos
def _num(v, dec):
    return f"{v:.{dec}f}".replace(".", ",")


def human_size(n):
    if n is None or n < 0:
        return "Desconocido"
    if n < 1024:
        return f"{n} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024.0
        if n < 1024 or unit == "TB":
            return f"{_num(n, 2 if n < 10 else 1)} {unit}"


def human_speed(bps):
    if not bps or bps < 1:
        return ""
    return human_size(int(bps)) + "/s"


def human_time(sec):
    if sec is None or sec < 0 or sec == float("inf"):
        return ""
    sec = int(sec)
    if sec < 60:
        return f"{sec} s"
    m, s = divmod(sec, 60)
    if m < 60:
        return f"{m} min {s:02d} s"
    h, m = divmod(m, 60)
    if h < 24:
        return f"{h} h {m:02d} min"
    d, h = divmod(h, 24)
    return f"{d} d {h} h"


# --------------------------------------------------------------------------- nombres
def file_ext(name):
    base = os.path.basename(name or "")
    if "." not in base:
        return ""
    return base.rsplit(".", 1)[1].lower()


def category_for(name):
    return EXT_TO_CAT.get(file_ext(name), "General")


_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}


def sanitize_filename(name, default="descarga"):
    name = _INVALID.sub("_", (name or "").strip())
    name = name.strip(" .")
    if not name:
        name = default
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem:
        stem, ext = name, ""
    if stem.upper() in _RESERVED:
        stem = "_" + stem
    max_stem = 180 - len(ext)
    stem = stem[:max(20, max_stem)]
    return f"{stem}.{ext}" if ext else stem


def filename_from_cd(cd):
    """Extrae el nombre de archivo de una cabecera Content-Disposition."""
    if not cd:
        return None
    m = re.search(r"filename\*\s*=\s*([^']*)'[^']*'([^;]+)", cd, re.I)
    if m:
        enc = (m.group(1) or "utf-8").strip() or "utf-8"
        raw = m.group(2).strip().strip('"')
        try:
            return unquote(raw, encoding=enc, errors="replace")
        except LookupError:
            return unquote(raw, errors="replace")
    m = re.search(r'filename\s*=\s*"((?:[^"\\]|\\.)*)"', cd, re.I) or \
        re.search(r"filename\s*=\s*([^;]+)", cd, re.I)
    if m:
        name = m.group(1).strip()
        try:  # http.client decodifica en latin-1; recuperar UTF-8 si corresponde
            name = name.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
        if "%" in name:
            name = unquote(name)
        return name
    return None


def filename_from_url(url):
    try:
        path = urlparse(url).path
    except ValueError:
        return "descarga"
    base = unquote(path.rstrip("/").rsplit("/", 1)[-1]) if path else ""
    return sanitize_filename(base or "descarga")


def unique_path(path, taken=()):
    taken = {os.path.normcase(os.path.abspath(p)) for p in taken}

    def free(p):
        return (not os.path.exists(p) and not os.path.exists(p + PART_EXT)
                and os.path.normcase(os.path.abspath(p)) not in taken)

    if free(path):
        return path
    folder, base = os.path.split(path)
    stem, ext = os.path.splitext(base)
    i = 1
    while True:
        cand = os.path.join(folder, f"{stem} ({i}){ext}")
        if free(cand):
            return cand
        i += 1


def is_http_url(text):
    try:
        u = urlparse((text or "").strip())
        return u.scheme in ("http", "https") and bool(u.netloc)
    except ValueError:
        return False


# --------------------------------------------------------------------------- rutas
FOLDER_DOWNLOADS = "{374DE290-123F-4565-9164-39C4925E467B}"
FOLDER_DESKTOP = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"
FOLDER_PROGRAMS = "{A77F5D77-2E2B-44C3-A6A2-ABA601054A51}"      # menú Inicio del usuario
FOLDER_LOCAL_PROGRAMS = "{5CD7AEE2-2219-4A67-B85D-6C9CE15660CB}"  # %LOCALAPPDATA%\Programs


def known_folder(guid):
    """Ruta real de una carpeta de Windows (respeta OneDrive y carpetas movidas)."""
    if os.name != "nt":
        return None
    try:
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                        ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

        g = GUID()
        if ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(guid), ctypes.byref(g)) != 0:
            return None
        p = ctypes.c_wchar_p()
        # KF_FLAG_CREATE: la crea si todavía no existe.
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0x00008000, None, ctypes.byref(p)) == 0:
            result = p.value
            ctypes.windll.ole32.CoTaskMemFree(p)
            return result or None
    except Exception:
        pass
    return None


def downloads_dir():
    return known_folder(FOLDER_DOWNLOADS) or os.path.join(os.path.expanduser("~"), "Downloads")


def app_data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, APP_SHORT)
    os.makedirs(d, exist_ok=True)
    return d


def resource_dir():
    """Carpeta raíz del programa (funciona también empaquetado con PyInstaller)."""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def extension_dir():
    """Carpeta de la extensión del navegador (la del instalador, o la incluida en el programa)."""
    cands = []
    if getattr(sys, "frozen", False):
        cands.append(os.path.join(os.path.dirname(sys.executable), "extension"))
    cands.append(os.path.join(resource_dir(), "extension"))
    for c in cands:
        if os.path.isfile(os.path.join(c, "manifest.json")):
            return c
    return None


def write_json_atomic(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    if os.path.exists(path):
        try:
            os.replace(path, path + ".bak")
        except OSError:
            pass
    os.replace(tmp, path)


def read_json(path):
    for p in (path, path + ".bak"):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            continue
    return None


def make_sparse(fileobj):
    """Marca el archivo como 'disperso' en NTFS para que reservar archivos
    enormes (juegos de 50 GB) sea instantáneo."""
    if os.name != "nt":
        return
    try:
        import msvcrt
        from ctypes import wintypes
        h = msvcrt.get_osfhandle(fileobj.fileno())
        br = wintypes.DWORD()
        ctypes.windll.kernel32.DeviceIoControl(wintypes.HANDLE(h), 0x000900C4, None, 0,
                                               None, 0, ctypes.byref(br), None)
    except Exception:
        pass


def set_file_size(fileobj, size):
    """Cambia el tamaño del archivo al instante.

    f.truncate() en Windows (msvcrt _chsize) RELLENA CON CEROS al agrandar: con un juego de
    10 GB eso escribe 10 GB antes de empezar. SetEndOfFile solo mueve el final (y en un archivo
    disperso no ocupa espacio hasta que se escriben los datos).
    """
    fileobj.flush()
    if os.name == "nt":
        try:
            import msvcrt
            from ctypes import wintypes
            k = ctypes.windll.kernel32
            k.SetFilePointerEx.argtypes = [wintypes.HANDLE, ctypes.c_longlong, ctypes.c_void_p, wintypes.DWORD]
            k.SetEndOfFile.argtypes = [wintypes.HANDLE]
            h = wintypes.HANDLE(msvcrt.get_osfhandle(fileobj.fileno()))
            if k.SetFilePointerEx(h, int(size), None, 0) and k.SetEndOfFile(h):
                fileobj.seek(0)
                return
        except Exception:
            pass
    fileobj.truncate(size)


_warmed = set()


def is_cert_error(e):
    import ssl
    r = getattr(e, "reason", e)
    return isinstance(r, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(e)


def warm_windows_certs(url):
    """Windows descarga a demanda los certificados raíz que le faltan, pero Python solo ve los ya
    guardados. Una conexión con el propio sistema (PowerShell) hace que Windows los descargue."""
    from urllib.parse import urlparse
    host = urlparse(url).hostname or ""
    if os.name != "nt" or not host or host in _warmed:
        return
    _warmed.add(host)
    try:
        env = dict(os.environ, VELOX_WARM_URL=f"https://{host}/")
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                        "try { Invoke-WebRequest -UseBasicParsing -Method Head -TimeoutSec 15 "
                        "-Uri $env:VELOX_WARM_URL | Out-Null } catch {}"],
                       env=env, creationflags=0x08000000, timeout=25)
    except Exception:
        pass


def open_path(path):
    if os.name == "nt":
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", path])


def show_in_folder(path):
    if os.name == "nt":
        if os.path.exists(path):
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        else:
            folder = os.path.dirname(path)
            if os.path.isdir(folder):
                os.startfile(folder)
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


def set_run_at_startup(enabled):
    if os.name != "nt":
        return
    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            if getattr(sys, "frozen", False):
                cmd = f'"{sys.executable}" --minimized'
            else:
                exe = sys.executable
                pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
                if os.path.exists(pyw):
                    exe = pyw
                main = os.path.join(resource_dir(), "main.py")
                cmd = f'"{exe}" "{main}" --minimized'
            winreg.SetValueEx(key, APP_SHORT, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, APP_SHORT)
            except FileNotFoundError:
                pass
