"""Velox Download Manager — punto de entrada.

Uso:
    pythonw main.py                 abre el programa
    pythonw main.py <url>           añade una descarga (si ya está abierto, la envía a esa ventana)
    pythonw main.py --minimized     inicia minimizado
    Velox.exe --uninstall           desinstala (lo usa Windows desde «Aplicaciones instaladas»)
"""
import argparse
import ctypes
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from velox import utils  # noqa: E402


def _local(path, payload=None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url = f"http://127.0.0.1:{utils.SERVER_PORT}{path}"
    if payload is None:
        req = urllib.request.Request(url)
    else:
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
    with opener.open(req, timeout=1.5) as r:
        return json.loads(r.read().decode("utf-8"))


def already_running():
    try:
        return _local("/ping").get("app") == utils.APP_SHORT
    except Exception:
        return False


def _dpi():
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


def _setup_native_host(settings, server):
    """Registra VeloxHost.exe para que la extensión pueda abrir Velox cuando está cerrado."""
    from velox import setup_common as sc
    if not getattr(sys, "frozen", False):
        return
    install_dir = os.path.dirname(os.path.abspath(sys.executable))
    known = {i for i in settings["extension_ids"].split(",") if i}
    server.ext_ids.update(known)
    if known:
        sc.register_native_host(install_dir, known)

    def on_ext_id(ext_id):
        ids = sorted(server.ext_ids)
        settings.update(extension_ids=",".join(ids))
        sc.register_native_host(install_dir, ids)
    server.on_ext_id = on_ext_id


def main():
    ap = argparse.ArgumentParser(prog="velox")
    ap.add_argument("url", nargs="?")
    ap.add_argument("--minimized", action="store_true")
    ap.add_argument("--uninstall", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--silent", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    if args.uninstall:
        _dpi()
        from velox.uninstall import run_uninstaller
        sys.exit(run_uninstaller(silent=args.silent))

    # Una sola instancia: si ya está abierto, le pasamos la orden y salimos.
    if already_running():
        try:
            if args.url and utils.is_http_url(args.url):
                _local("/add", {"url": args.url, "source": "cli"})
            else:
                _local("/show", {"show": True})
        except Exception:
            pass
        return

    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Velox.DownloadManager")
        except Exception:
            pass
    _dpi()

    import tkinter as tk
    from velox.config import Settings
    from velox.engine import DownloadManager
    from velox.server import LocalServer
    from velox.ui import App

    settings = Settings()
    manager = DownloadManager(settings)
    holder = {}

    def on_add(payload):
        app = holder.get("app")
        if app:
            app.incoming.put(payload)

    def on_show():
        app = holder.get("app")
        if app:
            app.incoming.put({"_show": True})

    def on_quit():
        app = holder.get("app")
        if app:
            app.incoming.put({"_quit": True})

    server = LocalServer(settings, on_add, on_show, on_quit=on_quit)
    _setup_native_host(settings, server)
    server_ok = server.start()

    root = tk.Tk()
    app = App(root, settings, manager, server, server_ok, start_minimized=args.minimized)
    holder["app"] = app
    if args.url and utils.is_http_url(args.url):
        app.incoming.put({"url": args.url})
    root.mainloop()


if __name__ == "__main__":
    main()
