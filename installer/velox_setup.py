"""Instalador de Velox Download Manager.

Asistente propio (no usa Inno Setup ni NSIS). Se empaqueta en un solo .exe que lleva dentro
payload.zip con el programa ya compilado. Instala por usuario, sin pedir permisos de
administrador, en %LOCALAPPDATA%\\Programs\\Velox Download Manager.

Modo sin ventanas (para despliegues):
    VeloxSetup.exe --silent [--dir RUTA] [--no-desktop] [--no-startmenu] [--startup] [--launch]
Modo actualización (lo usa Velox al actualizarse; ventana pequeña, sin preguntas):
    VeloxSetup.exe --update
"""
import argparse
import ctypes
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from velox import setup_common as sc  # noqa: E402
from velox import utils  # noqa: E402

STEPS = ["Bienvenida", "Opciones", "Instalación", "Navegadores", "Listo"]


def bundle_dir():
    return getattr(sys, "_MEIPASS", os.path.join(ROOT, "build"))


def payload_path():
    return os.path.join(bundle_dir(), "payload.zip")


def payload_size():
    with zipfile.ZipFile(payload_path()) as z:
        return sum(i.file_size for i in z.infolist())


def free_space(path):
    p = path
    while p and not os.path.exists(p):
        np = os.path.dirname(p)
        if np == p:
            break
        p = np
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return None


def check_dir(path):
    """Devuelve un mensaje de error, o None si la carpeta sirve."""
    if not path or not os.path.isabs(path):
        return "Elige una carpeta completa (por ejemplo C:\\Programas\\Velox)."
    drive, rest = os.path.splitdrive(os.path.normpath(path))
    if rest in ("", "\\", "/"):
        return "No se puede instalar directamente en la raíz de una unidad."
    win = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))
    if os.path.normcase(os.path.normpath(path)).startswith(win):
        return "No se puede instalar dentro de la carpeta de Windows."
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".velox-write-test")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
    except OSError:
        return ("No hay permiso para escribir en esa carpeta.\n"
                "Elige otra (por ejemplo dentro de tu carpeta de usuario).")
    return None


def clean_env():
    """Entorno limpio para abrir Velox (sin variables del empaquetado del instalador)."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("_PYI", "_MEI")) and k not in ("TCL_LIBRARY", "TK_LIBRARY", "PYTHONPATH")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def launch(install_dir):
    exe = os.path.join(install_dir, sc.EXE_NAME)
    subprocess.Popen([exe], cwd=install_dir, env=clean_env(), close_fds=True,
                     creationflags=0x00000008 | 0x00000200)


def set_startup(install_dir, enabled):
    from velox.config import Settings
    try:
        Settings().update(start_with_windows=bool(enabled))
    except Exception:
        pass
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sc.RUN_KEY) as k:
        if enabled:
            exe = os.path.join(install_dir, sc.EXE_NAME)
            winreg.SetValueEx(k, utils.APP_SHORT, 0, winreg.REG_SZ, f'"{exe}" --minimized')
    if not enabled:
        sc.remove_run_entry()


def install(install_dir, desktop=True, startmenu=True, startup=False, log=print, progress=lambda f: None,
            step=lambda i: None):
    """Instala (o actualiza) Velox. Lanza una excepción con un mensaje claro si algo falla.

    Los archivos nuevos se copian primero a una carpeta de preparación; la versión anterior solo
    se reemplaza cuando todo está copiado, así un fallo nunca deja Velox a medias.
    """
    install_dir = os.path.normpath(install_dir)
    err = check_dir(install_dir)
    if err:
        raise RuntimeError(err)

    step(0)
    log("Comprobando si Velox está abierto…")
    if sc.velox_running():
        log("Cerrando Velox (las descargas quedan guardadas)…")
        if not sc.close_velox():
            sc.kill_velox_in(install_dir)
            time.sleep(1)

    stage = install_dir.rstrip("\\/") + ".nuevo"
    shutil.rmtree(stage, ignore_errors=True)
    step(1)
    with zipfile.ZipFile(payload_path()) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        total = sum(i.file_size for i in infos) or 1
        need = total * 2 + 20 * 1024 * 1024
        free = free_space(install_dir)
        if free is not None and free < need:
            raise RuntimeError(f"No hay espacio suficiente: se necesitan {utils.human_size(need)} "
                               f"y hay {utils.human_size(free)} libres.")
        done = 0
        written = []
        log("Copiando archivos…")
        try:
            for i in infos:
                rel = i.filename.replace("/", os.sep)
                dest = sc._inside(stage, rel)
                if not dest:
                    continue
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with z.open(i) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out, 1024 * 1024)
                written.append(rel)
                done += i.file_size
                progress(0.92 * done / total)
        except OSError as e:
            shutil.rmtree(stage, ignore_errors=True)
            if e.errno == 28:
                raise RuntimeError("El disco se llenó durante la instalación.")
            raise RuntimeError(f"No se pudo copiar {rel}:\n{e.strerror or e}")

    old = sc.read_manifest(install_dir)
    if old:
        log(f"Reemplazando la versión anterior ({old.get('version', '?')})…")
        exe_old = os.path.join(install_dir, sc.EXE_NAME)
        for _ in range(20):                       # puede tardar unos segundos en cerrarse del todo
            try:
                if os.path.exists(exe_old):
                    open(exe_old, "ab").close()    # falla mientras el programa siga abierto
                break
            except OSError:
                time.sleep(0.5)
        left = sc.remove_listed(install_dir, old.get("files", []))
        if any(os.path.normcase(x) == os.path.normcase(sc.EXE_NAME) for x in left):
            shutil.rmtree(stage, ignore_errors=True)
            raise RuntimeError("Velox.exe sigue en uso. Ciérralo y vuelve a intentarlo.")
        sc.remove_shortcuts(old.get("shortcuts"))
    for rel in written:
        dst = os.path.join(install_dir, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.replace(os.path.join(stage, rel), dst)
    shutil.rmtree(stage, ignore_errors=True)
    progress(0.95)

    step(2)
    exe = os.path.join(install_dir, sc.EXE_NAME)
    shortcuts = []
    sc.write_manifest(install_dir, written, shortcuts)   # por si falla lo siguiente, ya se puede desinstalar
    log("Creando accesos directos…")
    targets = []
    if startmenu:
        targets.append(os.path.join(sc.start_menu_dir(), sc.SHORTCUT_NAME))
    if desktop:
        targets.append(os.path.join(sc.desktop_dir(), sc.SHORTCUT_NAME))
    for lnk in targets:
        try:
            sc.create_shortcut(lnk, exe, workdir=install_dir, desc="Gestor de descargas")
            shortcuts.append(lnk)
        except Exception as e:
            log(f"Aviso: {e}")
    sc.write_manifest(install_dir, written, shortcuts)

    step(3)
    log("Registrando en Windows…")
    sc.write_uninstall_entry(install_dir, total)
    set_startup(install_dir, startup)
    remember_extension_ids(install_dir)
    sc.notify_shell()
    progress(1.0)
    step(4)
    log("Instalación completada.")
    return exe


def remember_extension_ids(install_dir, new_ids=()):
    """Guarda los ids de la extensión y registra VeloxHost para que el navegador pueda abrir Velox."""
    try:
        from velox.config import Settings
        st = Settings()
        ids = {i for i in st["extension_ids"].split(",") if i} | set(new_ids)
        if set(new_ids) - set(st["extension_ids"].split(",")):
            st.update(extension_ids=",".join(sorted(ids)))
        return sc.register_native_host(install_dir, ids)
    except Exception:
        return False


def previous_choices(install_dir):
    """Accesos directos e inicio con Windows de la instalación existente (para actualizar igual)."""
    old = sc.read_manifest(install_dir) or {}
    lnks = [os.path.normcase(x) for x in old.get("shortcuts", [])]
    desk = os.path.normcase(sc.desktop_dir())
    menu = os.path.normcase(sc.start_menu_dir())
    startup = False
    try:
        from velox.config import Settings
        startup = bool(Settings()["start_with_windows"])
    except Exception:
        pass
    return {"desktop": any(x.startswith(desk) for x in lnks) if old else True,
            "startmenu": any(x.startswith(menu) for x in lnks) if old else True,
            "startup": startup}



# =========================================================================== punto de entrada
def main():
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Velox.Setup")
        except Exception:
            pass
    ap = argparse.ArgumentParser(prog="VeloxSetup")
    ap.add_argument("--silent", action="store_true")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--dir")
    ap.add_argument("--no-desktop", action="store_true")
    ap.add_argument("--no-startmenu", action="store_true")
    ap.add_argument("--startup", action="store_true")
    ap.add_argument("--launch", action="store_true")
    args, _unknown = ap.parse_known_args()
    existing = sc.read_installed()

    if args.update:
        from wizard import run_update
        return run_update(existing["dir"] if existing else sc.default_install_dir())
    if not args.silent:
        from wizard import run_wizard
        return run_wizard(existing)

    d = args.dir or (existing["dir"] if existing else sc.default_install_dir())
    try:
        install(d, desktop=not args.no_desktop, startmenu=not args.no_startmenu, startup=args.startup,
                log=lambda m: None)
    except Exception as e:
        try:
            sys.stderr.write(f"Error: {e}\n")
        except Exception:
            pass
        return 1
    if args.launch:
        launch(os.path.normpath(d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
