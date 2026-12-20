"""Piezas compartidas por el instalador y el desinstalador de Velox."""
import json
import os
import subprocess
import time
import urllib.request

from . import utils

EXE_NAME = "Velox.exe"
HOST_EXE = "VeloxHost.exe"         # lo abre el navegador para arrancar Velox si está cerrado
HOST_NAME = "com.velox.downloadmanager"
HOST_JSON = "velox-host.json"
# Dónde busca cada navegador los «native messaging hosts» (por usuario, sin administrador).
NM_KEYS = [r"Software\Google\Chrome\NativeMessagingHosts", r"Software\Chromium\NativeMessagingHosts",
           r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts",
           r"Software\Microsoft\Edge\NativeMessagingHosts", r"Software\Vivaldi\NativeMessagingHosts"]
MANIFEST = "uninstall.dat"          # lista de lo que instaló el instalador (en la carpeta del programa)
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\VeloxDM"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
PUBLISHER = "Velox"
SHORTCUT_NAME = utils.APP_NAME + ".lnk"
NO_WINDOW = 0x08000000


def default_install_dir():
    base = utils.known_folder(utils.FOLDER_LOCAL_PROGRAMS) or os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Programs")
    return os.path.join(base, utils.APP_NAME)


def start_menu_dir():
    return utils.known_folder(utils.FOLDER_PROGRAMS) or os.path.join(
        os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")


def desktop_dir():
    return utils.known_folder(utils.FOLDER_DESKTOP) or os.path.join(os.path.expanduser("~"), "Desktop")


# --------------------------------------------------------------------------- comunicación con Velox abierto
def _local(path, payload=None, timeout=1.5):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url = f"http://127.0.0.1:{utils.SERVER_PORT}{path}"
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with opener.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def velox_running():
    try:
        return _local("/ping").get("app") == utils.APP_SHORT
    except Exception:
        return False


def close_velox(wait=15.0):
    """Pide a Velox que se cierre guardando el progreso. Devuelve True si quedó cerrado."""
    if not velox_running():
        return True
    try:
        _local("/quit", {"quit": True})
    except Exception:
        pass
    end = time.time() + wait
    while time.time() < end:
        if not velox_running():
            time.sleep(0.8)     # deja que el proceso termine de salir
            return True
        time.sleep(0.3)
    return False


def kill_velox_in(folder):
    """Último recurso: termina los Velox.exe que se ejecutan desde la carpeta indicada."""
    exe = os.path.normcase(os.path.join(folder, EXE_NAME))
    ps = ("Get-Process -Name Velox -ErrorAction SilentlyContinue | "
          "Where-Object { $_.Path -and ($_.Path.ToLower() -eq $env:VELOX_EXE) } | Stop-Process -Force")
    env = dict(os.environ, VELOX_EXE=exe.lower())
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                       env=env, creationflags=NO_WINDOW, timeout=20)
    except Exception:
        pass


# --------------------------------------------------------------------------- accesos directos
def create_shortcut(lnk, target, args="", workdir="", icon="", desc=""):
    """Crea un acceso directo .lnk (vía WScript.Shell, presente en todo Windows)."""
    os.makedirs(os.path.dirname(lnk), exist_ok=True)
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:L_LNK);"
          "$s.TargetPath=$env:L_TARGET;$s.Arguments=$env:L_ARGS;$s.WorkingDirectory=$env:L_DIR;"
          "$s.IconLocation=$env:L_ICON;$s.Description=$env:L_DESC;$s.Save()")
    env = dict(os.environ, L_LNK=lnk, L_TARGET=target, L_ARGS=args, L_DIR=workdir or os.path.dirname(target),
               L_ICON=icon or (target + ",0"), L_DESC=desc)
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env,
                       creationflags=NO_WINDOW, capture_output=True, timeout=60)
    if r.returncode != 0 or not os.path.exists(lnk):
        raise OSError("No se pudo crear el acceso directo: " + r.stderr.decode("utf-8", "replace")[:300])


def notify_shell():
    """Avisa al Explorador para que refresque iconos y accesos directos."""
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    except Exception:
        pass


# --------------------------------------------------------------------------- registro de Windows
def read_installed():
    """Datos de la instalación existente, o None."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
            def get(n):
                try:
                    return winreg.QueryValueEx(k, n)[0]
                except OSError:
                    return None
            loc = get("InstallLocation")
            if loc and os.path.isfile(os.path.join(loc, EXE_NAME)):
                return {"dir": loc, "version": get("DisplayVersion") or "?"}
    except OSError:
        pass
    return None


def write_uninstall_entry(install_dir, size_bytes):
    import winreg
    exe = os.path.join(install_dir, EXE_NAME)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        vals = {
            "DisplayName": utils.APP_NAME,
            "DisplayVersion": utils.VERSION,
            "Publisher": PUBLISHER,
            "DisplayIcon": f"{exe},0",
            "InstallLocation": install_dir,
            "UninstallString": f'"{exe}" --uninstall',
            "QuietUninstallString": f'"{exe}" --uninstall --silent',
            "InstallDate": time.strftime("%Y%m%d"),
            "Comments": "Gestor de descargas con reanudación y captura desde el navegador",
        }
        for n, v in vals.items():
            winreg.SetValueEx(k, n, 0, winreg.REG_SZ, v)
        for n, v in (("NoModify", 1), ("NoRepair", 1), ("EstimatedSize", int(size_bytes // 1024))):
            winreg.SetValueEx(k, n, 0, winreg.REG_DWORD, v)


def remove_uninstall_entry():
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except OSError:
        pass


def remove_run_entry(install_dir=None):
    """Quita «Iniciar con Windows» si apunta a esta instalación (o a cualquier Velox si no se indica)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as k:
            try:
                val = winreg.QueryValueEx(k, utils.APP_SHORT)[0]
            except OSError:
                return
            if install_dir is None or os.path.normcase(install_dir) in os.path.normcase(val):
                winreg.DeleteValue(k, utils.APP_SHORT)
    except OSError:
        pass


# --------------------------------------------------------------------------- manifiesto
def read_manifest(install_dir):
    try:
        with open(os.path.join(install_dir, MANIFEST), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("app") == utils.APP_SHORT:
            return data
    except Exception:
        pass
    return None


def write_manifest(install_dir, files, shortcuts):
    data = {"app": utils.APP_SHORT, "version": utils.VERSION, "installed": time.strftime("%Y-%m-%d %H:%M"),
            "files": sorted(files), "shortcuts": shortcuts}
    utils.write_json_atomic(os.path.join(install_dir, MANIFEST), data)


def _inside(base, rel):
    """Ruta absoluta de rel, solo si queda dentro de base (protege contra rutas raras)."""
    full = os.path.normpath(os.path.join(base, rel))
    b = os.path.normcase(os.path.normpath(base))
    return full if os.path.normcase(full).startswith(b + os.sep) else None


def remove_listed(install_dir, rel_files, skip_prefixes=()):
    """Borra los archivos listados (y las carpetas que queden vacías). Devuelve los que no se pudieron borrar."""
    left = []
    dirs = set()
    for rel in rel_files:
        if any(os.path.normcase(rel).startswith(os.path.normcase(p)) for p in skip_prefixes):
            left.append(rel)
            continue
        full = _inside(install_dir, rel)
        if not full:
            continue
        d = os.path.dirname(full)
        while os.path.normcase(d) != os.path.normcase(os.path.normpath(install_dir)) and d:
            dirs.add(d)
            d = os.path.dirname(d)
        try:
            if os.path.exists(full):
                os.chmod(full, 0o666)
                os.remove(full)
        except OSError:
            left.append(rel)
    for d in sorted(dirs, key=len, reverse=True):
        try:
            os.rmdir(d)
        except OSError:
            pass
    return left


def remove_shortcuts(paths):
    for p in paths or []:
        try:
            if p.lower().endswith(".lnk") and os.path.isfile(p):
                os.remove(p)
        except OSError:
            pass


# --------------------------------------------------------------------------- extensión del navegador
_EXT_ID = __import__("re").compile(r"^[a-p]{32}$")


def extension_ping(path, headers):
    """Si la petición es el aviso periódico de la extensión, devuelve (navegador, id_extensión).

    Brave/Chrome no siempre envían la cabecera Origin en las peticiones de una extensión con
    permiso sobre la dirección, así que se reconoce por sus parámetros y Sec-Fetch-Site.
    """
    from urllib.parse import parse_qs, urlparse
    u = urlparse(path)
    if u.path != "/ping":
        return None
    origin = headers.get("Origin") or ""
    from_ext = origin.startswith(("chrome-extension://", "extension://"))
    if not from_ext and (origin or headers.get("Sec-Fetch-Site") not in ("none", None)):
        return None
    q = parse_qs(u.query)
    b = (q.get("b") or [""])[0][:20]
    if not b.isalnum():
        return None
    ext_id = (q.get("id") or [""])[0]
    if from_ext:
        ext_id = origin.split("://", 1)[1].strip("/")
    return b, (ext_id if _EXT_ID.match(ext_id or "") else None)


def register_native_host(install_dir, ext_ids):
    """Permite que la extensión abra Velox cuando está cerrado (mensajería nativa del navegador)."""
    host = os.path.join(install_dir, HOST_EXE)
    if not os.path.isfile(host) or not ext_ids:
        return False
    data = {"name": HOST_NAME, "description": "Abre Velox Download Manager para recibir descargas",
            "path": host, "type": "stdio",
            "allowed_origins": [f"chrome-extension://{i}/" for i in sorted(set(ext_ids))]}
    jpath = os.path.join(install_dir, HOST_JSON)
    try:
        old = None
        if os.path.exists(jpath):
            with open(jpath, encoding="utf-8") as f:
                old = json.load(f)
        if old != data:
            utils.write_json_atomic(jpath, data)
        import winreg
        for key in NM_KEYS:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key + "\\" + HOST_NAME) as k:
                winreg.SetValueEx(k, None, 0, winreg.REG_SZ, jpath)
        return True
    except OSError:
        return False


def unregister_native_host(install_dir=None):
    try:
        import winreg
        for key in NM_KEYS:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key + "\\" + HOST_NAME)
            except OSError:
                pass
    except ImportError:
        pass
    if install_dir:
        for f in (HOST_JSON, HOST_JSON + ".bak", HOST_JSON + ".tmp"):
            try:
                os.remove(os.path.join(install_dir, f))
            except OSError:
                pass
