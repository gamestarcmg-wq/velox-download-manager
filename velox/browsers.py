"""Navegadores instalados (compatibles con la extensión de Velox) y cómo conectarlos."""
import ctypes
import os
import subprocess

# id, nombre, ejecutables posibles, página de extensiones, dónde está el «Modo de desarrollador»
KNOWN = [
    ("chrome", "Google Chrome", ("chrome.exe",), "chrome://extensions/", "arriba a la derecha"),
    ("edge", "Microsoft Edge", ("msedge.exe",), "edge://extensions/", "en el panel de la izquierda"),
    ("brave", "Brave", ("brave.exe",), "brave://extensions/", "arriba a la derecha"),
    ("opera", "Opera", ("opera.exe", "launcher.exe"), "opera://extensions/", "arriba a la derecha"),
    ("vivaldi", "Vivaldi", ("vivaldi.exe",), "vivaldi://extensions/", "arriba a la derecha"),
]

NAMES = {k[0]: k[1] for k in KNOWN}


class Browser:
    def __init__(self, bid, name, exe, url, devmode_where):
        self.id, self.name, self.exe, self.url, self.devmode_where = bid, name, exe, url, devmode_where

    def __repr__(self):
        return f"Browser({self.id!r}, {self.exe!r})"

    def open_extensions_page(self):
        subprocess.Popen([self.exe, self.url], close_fds=True, creationflags=0x00000008 | 0x00000200)


def _app_path(exe_name):
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (0, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}",
                                    0, winreg.KEY_READ | view) as k:
                    path = winreg.QueryValueEx(k, None)[0].strip('"')
                if path and os.path.isfile(path):
                    return path
            except OSError:
                pass
    return None


def _start_menu_internet():
    """Ejecutables registrados como navegador (Configuración → Aplicaciones predeterminadas)."""
    import winreg
    found = []
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Clients\StartMenuInternet") as root:
                i = 0
                while True:
                    try:
                        sub = winreg.EnumKey(root, i)
                    except OSError:
                        break
                    i += 1
                    try:
                        with winreg.OpenKey(root, sub + r"\shell\open\command") as k:
                            cmd = winreg.QueryValueEx(k, None)[0]
                        exe = cmd.split('"')[1] if cmd.startswith('"') else cmd.split(" ")[0]
                        if os.path.isfile(exe):
                            found.append(exe)
                    except OSError:
                        pass
        except OSError:
            pass
    return found


def _common_paths(bid):
    la = os.environ.get("LOCALAPPDATA", "")
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    return {
        "chrome": [os.path.join(p, r"Google\Chrome\Application\chrome.exe") for p in (pf, pf86, la)],
        "edge": [os.path.join(p, r"Microsoft\Edge\Application\msedge.exe") for p in (pf86, pf)],
        "brave": [os.path.join(p, r"BraveSoftware\Brave-Browser\Application\brave.exe") for p in (pf, pf86, la)],
        "opera": [os.path.join(la, r"Programs\Opera\opera.exe"), os.path.join(la, r"Programs\Opera\launcher.exe")],
        "vivaldi": [os.path.join(la, r"Vivaldi\Application\vivaldi.exe"), os.path.join(pf, r"Vivaldi\Application\vivaldi.exe")],
    }.get(bid, [])


def detect():
    """Lista de navegadores compatibles instalados, en el orden de KNOWN."""
    if os.name != "nt":
        return []
    registered = [p for p in _start_menu_internet()]
    out = []
    for bid, name, exes, url, where in KNOWN:
        path = None
        for exe in exes:
            path = _app_path(exe)
            if path:
                break
        if not path:
            for p in registered:
                if os.path.basename(p).lower() in exes and (bid != "opera" or "opera" in p.lower()):
                    path = p
                    break
        if not path:
            path = next((p for p in _common_paths(bid) if os.path.isfile(p)), None)
        if path:
            out.append(Browser(bid, name, path, url, where))
    return out


# --------------------------------------------------------------------------- icono del navegador
def icon_image(exe, size):
    """Icono del ejecutable como imagen PIL RGBA (o None si no se puede)."""
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        from ctypes import wintypes
        u, g = ctypes.windll.user32, ctypes.windll.gdi32
        hicon = wintypes.HICON()
        if u.PrivateExtractIconsW(exe, 0, size, size, ctypes.byref(hicon), None, 1, 0) < 1 or not hicon:
            return None

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                        ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                        ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

        bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), size, -size, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        # tipos de 64 bits para los handles (si no, ctypes los recorta a 32 bits)
        H = ctypes.c_void_p
        g.CreateCompatibleDC.restype, g.CreateCompatibleDC.argtypes = H, [H]
        g.CreateDIBSection.restype = H
        g.CreateDIBSection.argtypes = [H, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), H,
                                       wintypes.DWORD]
        g.SelectObject.restype, g.SelectObject.argtypes = H, [H, H]
        g.DeleteObject.argtypes = [H]
        g.DeleteDC.argtypes = [H]
        u.DrawIconEx.argtypes = [H, ctypes.c_int, ctypes.c_int, H, ctypes.c_int, ctypes.c_int, wintypes.UINT, H,
                                 wintypes.UINT]
        u.DestroyIcon.argtypes = [H]
        hdc = g.CreateCompatibleDC(None)
        hbmp = g.CreateDIBSection(hdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        old = g.SelectObject(hdc, hbmp)
        try:
            u.DrawIconEx(hdc, 0, 0, hicon.value, size, size, 0, None, 3)
            buf = ctypes.string_at(bits, size * size * 4)
        finally:
            g.SelectObject(hdc, old)
            g.DeleteObject(hbmp)
            g.DeleteDC(hdc)
            u.DestroyIcon(hicon.value)
        img = Image.frombuffer("RGBA", (size, size), buf, "raw", "BGRA", 0, 1)
        if img.getextrema()[3][1] == 0:     # icono sin canal alfa: tomarlo como opaco
            img = img.convert("RGB").convert("RGBA")
        return img.copy()
    except Exception:
        return None
