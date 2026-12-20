"""Desinstalador de Velox: lo ejecuta Windows con «Velox.exe --uninstall».

Borra solo lo que instaló el instalador (según uninstall.dat), los accesos directos y las
entradas del registro. Los archivos descargados nunca se tocan. Como el propio Velox.exe está
en uso mientras desinstala, lo que queda bloqueado se borra con un pequeño script que espera
a que este proceso termine.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import ttk

from . import setup_common as sc
from . import utils
from .ui import C, FONT, FONT_S, dark_titlebar, setup_style


def _install_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return None


def _remove_part_files():
    """Borra los .velox de descargas sin terminar (solo si el usuario borra también sus datos)."""
    db = utils.read_json(os.path.join(utils.app_data_dir(), "downloads.json")) or {}
    for d in db.get("downloads", []):
        try:
            if d.get("status") == "completed":
                continue
            part = os.path.join(d["save_dir"], d["filename"]) + utils.PART_EXT
            if part.endswith(utils.PART_EXT) and os.path.isfile(part):
                os.remove(part)
        except Exception:
            pass


def _schedule_leftovers(install_dir, rel_files):
    """Script que espera a que Velox.exe termine y borra lo que seguía en uso."""
    pid = os.getpid()
    lines = ["@echo off", "chcp 65001 >nul", ":wait",
             f'tasklist /fi "PID eq {pid}" /nh 2>nul | find " {pid} " >nul && '
             f'(ping -n 2 127.0.0.1 >nul & goto wait)']
    dirs = set()
    for rel in rel_files:
        full = sc._inside(install_dir, rel)
        if not full:
            continue
        lines.append(f'del /f /q "{full}" >nul 2>&1')
        d = os.path.dirname(full)
        while d and os.path.normcase(d) != os.path.normcase(install_dir):
            dirs.add(d)
            d = os.path.dirname(d)
    for d in sorted(dirs, key=len, reverse=True):
        lines.append(f'rmdir "{d}" >nul 2>&1')
    lines.append(f'rmdir "{install_dir}" >nul 2>&1')
    lines.append('(goto) 2>nul & del "%~f0"')
    fd, path = tempfile.mkstemp(prefix="velox-uninstall-", suffix=".cmd")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
    subprocess.Popen(["cmd.exe", "/d", "/c", path], cwd=tempfile.gettempdir(),
                     creationflags=sc.NO_WINDOW | 0x00000008 | 0x00000200,  # sin ventana, desacoplado
                     close_fds=True)


def uninstall(install_dir, manifest, remove_data, log=lambda m: None):
    log("Cerrando Velox…")
    if not sc.close_velox():
        sc.kill_velox_in(install_dir)
    log("Quitando accesos directos y registro…")
    sc.remove_run_entry(install_dir)
    sc.remove_shortcuts(manifest.get("shortcuts"))
    sc.remove_uninstall_entry()
    sc.unregister_native_host(install_dir)
    sc.notify_shell()
    if remove_data:
        log("Borrando ajustes y lista de descargas…")
        _remove_part_files()
        shutil.rmtree(utils.app_data_dir(), ignore_errors=True)
    log("Borrando archivos del programa…")
    files = list(manifest.get("files", [])) + [sc.MANIFEST, sc.MANIFEST + ".bak", sc.MANIFEST + ".tmp"]
    # Lo que usa este mismo proceso (Velox.exe y su carpeta _internal) se borra al terminar.
    left = sc.remove_listed(install_dir, files, skip_prefixes=("_internal" + os.sep, sc.EXE_NAME))
    if left:
        _schedule_leftovers(install_dir, left)
    else:
        try:
            os.rmdir(install_dir)
        except OSError:
            pass


class UninstallWindow:
    def __init__(self, root, install_dir, manifest):
        self.root, self.dir, self.manifest = root, install_dir, manifest
        self.result = 1
        root.title(f"Desinstalar {utils.APP_NAME}")
        root.resizable(False, False)
        setup_style(root)
        try:
            ico = os.path.join(utils.resource_dir(), "assets", "icon.ico")
            if os.path.exists(ico):
                root.iconbitmap(ico)
        except tk.TclError:
            pass
        f = ttk.Frame(root, padding=24)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=f"Desinstalar {utils.APP_NAME}", style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text=f"Versión {manifest.get('version', utils.VERSION)}  ·  {install_dir}",
                  style="Small.TLabel").pack(anchor="w", pady=(2, 14))
        self.msg = ttk.Label(f, text="Se quitará el programa, sus accesos directos y su entrada en Windows.\n"
                                     "Tus archivos descargados no se borran.", justify="left")
        self.msg.pack(anchor="w")
        self.data = tk.BooleanVar(value=False)
        self.chk = ttk.Checkbutton(f, text="Borrar también mis ajustes y la lista de descargas\n"
                                           "(las descargas sin terminar no se podrán continuar)",
                                   variable=self.data)
        self.chk.pack(anchor="w", pady=(14, 0))
        self.bar = ttk.Progressbar(f, mode="indeterminate", length=420)
        b = ttk.Frame(f)
        b.pack(anchor="e", pady=(22, 0), side="bottom")
        self.cancel = ttk.Button(b, text="Cancelar", command=root.destroy)
        self.cancel.pack(side="left", padx=(0, 8))
        self.go = ttk.Button(b, text="Desinstalar", style="Accent.TButton", command=self.start)
        self.go.pack(side="left")
        root.bind("<Escape>", lambda e: self.cancel.instate(["!disabled"]) and root.destroy())
        root.update_idletasks()
        w, h = root.winfo_reqwidth(), root.winfo_reqheight()
        root.geometry(f"+{(root.winfo_screenwidth() - w) // 2}+{(root.winfo_screenheight() - h) // 3}")
        dark_titlebar(root)
        self.go.focus_set()

    def start(self):
        self.go.state(["disabled"])
        self.cancel.state(["disabled"])
        self.chk.state(["disabled"])
        self.bar.pack(anchor="w", pady=(16, 0), fill="x")
        self.bar.start(12)
        remove = self.data.get()

        def work():
            try:
                uninstall(self.dir, self.manifest, remove, log=lambda m: self.root.after(0, self.msg.config, {"text": m}))
                self.root.after(0, self.done, None)
            except Exception as e:
                self.root.after(0, self.done, e)
        threading.Thread(target=work, daemon=True).start()

    def done(self, err):
        self.bar.stop()
        self.bar.pack_forget()
        if err:
            self.msg.config(text=f"No se pudo completar la desinstalación:\n{err}")
        else:
            self.result = 0
            self.msg.config(text=f"{utils.APP_NAME} se desinstaló correctamente.\n"
                                 "Si instalaste la extensión del navegador, quítala desde chrome://extensions.")
        self.go.config(text="Cerrar", command=self.root.destroy)
        self.go.state(["!disabled"])
        self.cancel.pack_forget()


def run_uninstaller(silent=False):
    install_dir = _install_dir()
    manifest = sc.read_manifest(install_dir) if install_dir else None
    if not manifest:
        if silent:
            return 2
        root = tk.Tk()
        root.withdraw()
        from tkinter import messagebox
        messagebox.showinfo(utils.APP_NAME, "Esta copia de Velox no se instaló con el instalador,\n"
                                            "así que no hay nada que desinstalar: basta con borrar su carpeta.")
        root.destroy()
        return 2
    if silent:
        uninstall(install_dir, manifest, remove_data=False)
        return 0
    root = tk.Tk()
    win = UninstallWindow(root, install_dir, manifest)
    root.mainloop()
    return win.result
