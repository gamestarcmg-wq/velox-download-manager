"""Ventanas del instalador: asistente completo y ventana de actualización."""
import ctypes
import json
import os
import threading
import time
import tkinter as tk
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tkinter import filedialog, messagebox
from urllib.parse import parse_qs, urlparse

import gfx
import velox_setup as core
from gfx import BG, CARD, FG, MUTED, DIM, GREEN, YELLOW, RED, IMG, px
from velox import browsers as br
from velox import setup_common as sc
from velox import utils

W, H, SIDE = 900, 600, 280
CONTENT_W = W - SIDE - 2 * 44


# --------------------------------------------------------------------------- utilidades de ventana
def dark_titlebar(win):
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        val = ctypes.c_int(1)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break
        # Windows 11: color del borde/título a juego
        color = ctypes.c_int(0x00170F0F)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(color), ctypes.sizeof(color))
    except Exception:
        pass


def init_root(title):
    root = tk.Tk()
    gfx.G.S = max(1.0, root.winfo_fpixels("1i") / 96.0)
    root.title(title)
    root.configure(bg=BG)
    root.resizable(False, False)
    ico = os.path.join(core.bundle_dir(), "assets", "icon.ico")
    if not os.path.exists(ico):
        ico = os.path.join(core.ROOT, "assets", "icon.ico")
    try:
        root.iconbitmap(ico)
    except tk.TclError:
        pass
    root.option_add("*Font", ("Segoe UI", 10))
    return root


def place_center(root, w, h):
    root.update_idletasks()
    x = (root.winfo_screenwidth() - w) // 2
    y = (root.winfo_screenheight() - h) // 3
    root.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")


def tkfont(family, size_pt):
    """Tamaño en puntos (admite decimales) convertido a píxeles exactos para Tk."""
    return (family, -int(round(size_pt * 4 / 3 * gfx.G.S)))


def label(parent, text, size=10, weight="normal", fg=FG, bg=BG, wrap=None, **kw):
    fam = "Segoe UI Semibold" if weight == "semibold" else ("Segoe UI Light" if weight == "light" else "Segoe UI")
    return tk.Label(parent, text=text, font=tkfont(fam, size), fg=fg, bg=bg, justify="left", anchor="w",
                    wraplength=px(wrap) if wrap else 0, **kw)


# --------------------------------------------------------------------------- detección de la extensión
class ExtensionListener:
    """Mientras el instalador está abierto, responde como Velox en 127.0.0.1:47320 para ver en vivo qué
    navegadores tienen la extensión. Dice «capturas desactivadas», así ninguna descarga se pierde."""

    def __init__(self):
        self.seen = {}
        self.ids = set()
        self.httpd = None

    def start(self):
        me = self
        hosts = {f"127.0.0.1:{utils.SERVER_PORT}", f"localhost:{utils.SERVER_PORT}"}

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                origin = self.headers.get("Origin") or ""
                if self.headers.get("Host") not in hosts or urlparse(self.path).path != "/ping":
                    self.send_response(404)
                    self.end_headers()
                    return
                hit = sc.extension_ping(self.path, self.headers)
                if hit:
                    me.seen[hit[0]] = time.time()
                    if hit[1]:
                        me.ids.add(hit[1])
                body = json.dumps({"app": utils.APP_SHORT, "version": utils.VERSION, "enabled": False,
                                   "capture_all": False, "extensions": [], "min_size_kb": 0,
                                   "installer": True}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                if origin.startswith(("chrome-extension://", "extension://")):
                    self.send_header("Access-Control-Allow-Origin", origin)
                self.end_headers()
                self.wfile.write(body)

        class S(ThreadingHTTPServer):
            allow_reuse_address = False
            daemon_threads = True

        try:
            self.httpd = S(("127.0.0.1", utils.SERVER_PORT), H)
        except OSError:
            return False
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return True

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None


# =========================================================================== asistente
class Wizard:
    def __init__(self, root, existing):
        self.root = root
        self.existing = existing
        self.page = 0
        self.busy = False
        self.exe = None
        self.icon_font = gfx.tk_icon_family(root)
        self.listener = ExtensionListener()
        self.browsers = []
        self.browser_icons = {}
        self.selected_browser = None

        prev = core.previous_choices(existing["dir"]) if existing else {"desktop": True, "startmenu": True,
                                                                          "startup": False}
        self.v_dir = tk.StringVar(value=existing["dir"] if existing else sc.default_install_dir())
        self.v_desktop = tk.BooleanVar(value=prev["desktop"])
        self.v_menu = tk.BooleanVar(value=prev["startmenu"])
        self.v_startup = tk.BooleanVar(value=prev["startup"])
        self.v_launch = tk.BooleanVar(value=True)
        try:
            self.size = core.payload_size()
        except Exception:
            self.size = 0

        self.Wp, self.Hp = px(W), px(H)
        self.side = tk.Label(root, bd=0, bg=BG)
        self.side.place(x=0, y=0, width=px(SIDE), height=self.Hp)
        self.body = tk.Frame(root, bg=BG)
        self.body.place(x=px(SIDE + 44), y=px(40), width=px(CONTENT_W), height=px(H - 40 - 84))
        tk.Frame(root, bg="#1c2029").place(x=px(SIDE), y=px(H - 76), width=px(W - SIDE), height=max(1, px(1)))
        foot = tk.Frame(root, bg=BG)
        foot.place(x=px(SIDE), y=px(H - 75), width=px(W - SIDE), height=px(75))
        self.foot_note = label(foot, "", 9, fg=DIM)
        self.foot_note.place(x=px(44), rely=0.5, anchor="w")
        self.btn_cancel = gfx.Button(foot, "Cancelar", self.cancel, kind="ghost")
        self.btn_next = gfx.Button(foot, "Siguiente", self.next, kind="primary", width=132)
        self.btn_back = gfx.Button(foot, "Atrás", self.back, kind="ghost")
        self.btn_cancel.place(relx=1, x=-px(44), rely=0.5, anchor="e")
        self.btn_next.place(relx=1, x=-px(44 + 112 + 10), rely=0.5, anchor="e")
        self.btn_back.place(relx=1, x=-px(44 + 112 + 10 + 132 + 10), rely=0.5, anchor="e")

        root.protocol("WM_DELETE_WINDOW", self.cancel)
        root.bind("<Return>", lambda e: self.btn_next.invoke())
        root.bind("<Escape>", lambda e: self.cancel())
        self.show()
        place_center(root, self.Wp, self.Hp)
        dark_titlebar(root)

    # ------------------------------------------------------------ navegación
    def set_side(self):
        img = gfx.sidebar_art(px(SIDE), self.Hp, utils.VERSION, core.STEPS, self.page)
        self._side_img = IMG(img)
        self.side.configure(image=self._side_img)

    def clear(self):
        for w in self.body.winfo_children():
            w.destroy()

    def show(self):
        self.clear()
        self.set_side()
        [self.page_welcome, self.page_options, self.page_install, self.page_browsers, self.page_done][self.page]()

    def buttons(self, back=True, next_text="Siguiente", cancel=True, next_on=True, show_cancel=True):
        if back:
            self.btn_back.place(relx=1, x=-px(44 + 112 + 10 + 132 + 10), rely=0.5, anchor="e")
        else:
            self.btn_back.place_forget()
        if show_cancel:
            self.btn_cancel.place(relx=1, x=-px(44), rely=0.5, anchor="e")
            self.btn_next.place(relx=1, x=-px(44 + 112 + 10), rely=0.5, anchor="e")
        else:
            self.btn_cancel.place_forget()
            self.btn_next.place(relx=1, x=-px(44), rely=0.5, anchor="e")
        self.btn_next.set_text(next_text)
        self.btn_next.set_enabled(next_on)
        self.btn_cancel.set_enabled(cancel)

    def next(self):
        if self.busy:
            return
        if self.page == 1 and not self._validate_dir():
            return
        if self.page == 3:
            self.listener.stop()
            core.remember_extension_ids(os.path.dirname(self.exe), self.listener.ids)
        if self.page == 4:
            self.finish()
            return
        self.page += 1
        self.show()

    def back(self):
        if self.page == 1 and not self.busy:
            self.page = 0
            self.show()

    def cancel(self):
        if self.busy:
            return
        if self.page >= 3:
            self.finish()
            return
        if messagebox.askyesno(utils.APP_NAME, "¿Salir del instalador?\n\nVelox no se instalará.", parent=self.root):
            self.listener.stop()
            self.root.destroy()

    def _validate_dir(self):
        d = os.path.normpath(self.v_dir.get().strip().strip('"'))
        self.v_dir.set(d)
        err = core.check_dir(d)
        if err:
            messagebox.showerror("Carpeta de instalación", err, parent=self.root)
            return False
        free = core.free_space(d)
        if free is not None and free < self.size * 2 + 20 * 1024 * 1024:
            messagebox.showerror("Carpeta de instalación", "No hay espacio suficiente en esa unidad.",
                                 parent=self.root)
            return False
        return True

    def header(self, title, subtitle):
        label(self.body, title, 20, "semibold").pack(anchor="w")
        label(self.body, subtitle, 10.5, fg=MUTED, wrap=CONTENT_W).pack(anchor="w", pady=(px(4), px(22)))

    # ------------------------------------------------------------ 1. bienvenida
    def page_welcome(self):
        if self.existing and self.existing["version"] == utils.VERSION:
            sub = (f"La versión {utils.VERSION} ya está instalada. Puedes reinstalarla para repararla; "
                   "tus descargas, su progreso y tus ajustes se conservan.")
        elif self.existing:
            sub = (f"Se actualizará la versión {self.existing['version']} a la {utils.VERSION}. "
                   "Tus descargas, su progreso y tus ajustes se conservan.")
        else:
            sub = "El gestor de descargas rápido que nunca pierde lo que ya bajaste. La instalación tarda menos de un minuto."
        self.header("Te damos la bienvenida a Velox", sub)
        grid = tk.Frame(self.body, bg=BG)
        grid.pack(anchor="w")
        feats = [("bolt", "#ffb547", "#ff7a3d", "Hasta 8 veces más rápido", "Descarga cada archivo por partes, con varias conexiones a la vez."),
                 ("shield", "#38d17f", "#1d9f63", "Nunca pierde el progreso", "Si se corta internet o se apaga el PC, sigue donde se quedó."),
                 ("globe", "#4a93ff", "#7360ff", "Integrado al navegador", "Las descargas de Chrome, Edge y Brave llegan solas a Velox."),
                 ("category", "#ff6fa8", "#b45cff", "Todo en orden", "Cola, límite de velocidad y carpetas por tipo: juegos, videos…")]
        cw, ch = (CONTENT_W - 14) // 2, 104
        for i, (ic, c1, c2, title, desc) in enumerate(feats):
            card = gfx.Card(grid, cw, ch, pad=16)
            card.grid(row=i // 2, column=i % 2, padx=(0, px(14)) if i % 2 == 0 else 0, pady=(0, px(14)))
            tile = IMG(gfx.icon_tile(ic, px(40), c1, c2, bg=CARD))
            tk.Label(card.inner, image=tile, bg=CARD, bd=0).place(x=0, y=0)
            label(card.inner, title, 10.5, "semibold", bg=CARD).place(x=px(54), y=-px(2))
            label(card.inner, desc, 9, fg=MUTED, bg=CARD, wrap=cw - 32 - 54).place(x=px(54), y=px(22))
        note = tk.Frame(self.body, bg=BG)
        note.pack(anchor="w", pady=(px(6), 0))
        tk.Label(note, text=chr(gfx.ICON["lock"]), font=(self.icon_font, 10), fg=DIM, bg=BG).pack(side="left")
        label(note, "  Sin permisos de administrador  ·  Solo para tu usuario  ·  Sin publicidad ni rastreo",
              9, fg=DIM).pack(side="left")
        self.foot_note.configure(text="")
        self.buttons(back=False)

    # ------------------------------------------------------------ 2. opciones
    def page_options(self):
        self.header("Opciones de instalación", "Puedes dejarlo todo como está: ya viene listo para usar.")
        card = gfx.Card(self.body, CONTENT_W, 122, pad=18)
        card.pack(anchor="w")
        tile = IMG(gfx.icon_tile("folder", px(40), "#4a93ff", "#7360ff", bg=CARD))
        tk.Label(card.inner, image=tile, bg=CARD).place(x=0, y=0)
        label(card.inner, "Carpeta del programa", 10.5, "semibold", bg=CARD).place(x=px(54), y=-px(2))
        entry_bg = gfx.CARD2
        ef = tk.Frame(card.inner, bg=entry_bg, highlightthickness=1, highlightbackground="#2c3240",
                      highlightcolor=gfx.ACCENT)
        ef.place(x=px(54), y=px(26), width=px(CONTENT_W - 36 - 54 - 112), height=px(34))
        ent = tk.Entry(ef, textvariable=self.v_dir, bg=entry_bg, fg=FG, insertbackground=FG, relief="flat",
                       font=tkfont("Segoe UI", 9.5), readonlybackground=entry_bg, disabledforeground=MUTED)
        ent.pack(fill="both", expand=True, padx=px(8))
        btn = gfx.Button(card.inner, "Cambiar…", self.browse, kind="secondary", width=100, bg=CARD)
        btn.place(relx=1, x=0, y=px(23), anchor="ne")
        self.space = label(card.inner, "", 8.5, fg=MUTED, bg=CARD)
        self.space.place(x=px(54), y=px(66))
        if self.existing:
            ent.configure(state="readonly")
            btn.set_enabled(False)
        self._update_space()
        self.v_dir.trace_add("write", lambda *a: self._update_space())

        card2 = gfx.Card(self.body, CONTENT_W, 196, pad=6)
        card2.pack(anchor="w", pady=(px(14), 0))
        rows = [("desktop", "Acceso directo en el escritorio", "Para abrir Velox con un doble clic.", self.v_desktop),
                ("start", "Añadir al menú Inicio", "Aparece al buscar «Velox» en Windows.", self.v_menu),
                ("power", "Abrir Velox al iniciar Windows", "Minimizado, listo para recibir descargas del navegador.",
                 self.v_startup)]
        for i, (ic, t, d, var) in enumerate(rows):
            r = tk.Frame(card2.inner, bg=CARD)
            r.place(x=px(12), y=px(8 + i * 61), width=px(CONTENT_W - 12 - 36), height=px(52))
            tk.Label(r, text=chr(gfx.ICON[ic]), font=(self.icon_font, 15), fg="#9fb3df", bg=CARD).place(
                x=0, rely=0.5, anchor="w")
            label(r, t, 10.5, "semibold", bg=CARD).place(x=px(40), y=px(4))
            label(r, d, 9, fg=MUTED, bg=CARD).place(x=px(40), y=px(26))
            gfx.Toggle(r, var, bg=CARD).place(relx=1, rely=0.5, anchor="e")
            if i < len(rows) - 1:
                tk.Frame(card2.inner, bg="#222733").place(x=px(52), y=px(8 + i * 61 + 57),
                                                         width=px(CONTENT_W - 52 - 48), height=max(1, px(1)))
        self.foot_note.configure(text="")
        self.buttons(back=True, next_text="Instalar")

    def _update_space(self):
        if not hasattr(self, "space") or not self.space.winfo_exists():
            return
        d = self.v_dir.get().strip()
        free = core.free_space(d) if d else None
        msg = f"Necesita {utils.human_size(self.size)}"
        if free is not None:
            msg += f"  ·  Libre en el disco: {utils.human_size(free)}"
        if self.existing:
            msg = "Se actualizará la instalación de esta carpeta  ·  " + msg
        self.space.configure(text=msg)

    def browse(self):
        cur = self.v_dir.get()
        start = cur if os.path.isdir(cur) else os.path.dirname(cur)
        d = filedialog.askdirectory(parent=self.root, initialdir=start if os.path.isdir(start) else None,
                                    title="Elige dónde instalar Velox")
        if d:
            d = os.path.normpath(d)
            if os.path.basename(d).lower() != utils.APP_NAME.lower():
                d = os.path.join(d, utils.APP_NAME)
            self.v_dir.set(d)

    # ------------------------------------------------------------ 3. instalación
    def page_install(self):
        self.header("Instalando Velox", "Esto tarda unos segundos.")
        top = tk.Frame(self.body, bg=BG)
        top.pack(anchor="w", fill="x")
        self.pct = label(top, "0 %", 34, "light")
        self.pct.pack(side="left")
        self.status = label(self.body, "Preparando…", 10, fg=MUTED)
        self.bar = gfx.Progress(self.body, CONTENT_W, 10)
        self.bar.pack(anchor="w", pady=(px(8), px(10)))
        self.status.pack(anchor="w")
        steps = ["Preparar la instalación", "Copiar los archivos del programa", "Crear los accesos directos",
                 "Registrar Velox en Windows"]
        box = gfx.Card(self.body, CONTENT_W, 40 + 34 * len(steps) - 10, pad=14)
        box.pack(anchor="w", pady=(px(22), 0))
        self.step_rows = []
        for i, s in enumerate(steps):
            r = tk.Frame(box.inner, bg=CARD)
            r.pack(anchor="w", pady=px(3))
            ic = tk.Label(r, text=chr(0xEA3A), font=(self.icon_font, 11), fg="#3a4152", bg=CARD, width=2)
            ic.pack(side="left")
            tl = label(r, s, 10, fg=DIM, bg=CARD)
            tl.pack(side="left", padx=(px(8), 0))
            self.step_rows.append((ic, tl))
        self.buttons(back=False, next_text="Siguiente", cancel=False, next_on=False, show_cancel=False)
        self.busy = True
        opts = dict(desktop=self.v_desktop.get(), startmenu=self.v_menu.get(), startup=self.v_startup.get())
        d = self.v_dir.get()
        ui = self.root.after

        def log(m):
            ui(0, lambda: self.status.winfo_exists() and self.status.configure(text=m))

        def prog(f):
            def upd():
                if self.bar.winfo_exists():
                    self.bar.set(f)
                    self.pct.configure(text=f"{int(f * 100)} %")
            ui(0, upd)

        def step(i):
            def upd():
                for j, (ic, tl) in enumerate(self.step_rows):
                    if j < i:
                        ic.configure(text=chr(gfx.ICON["check"]), fg=GREEN)
                        tl.configure(fg=FG)
                    elif j == i:
                        ic.configure(text=chr(0xF16A), fg=gfx.ACCENT)     # círculo de progreso
                        tl.configure(fg=FG)
            ui(0, upd)

        def work():
            try:
                exe = core.install(d, log=log, progress=prog, step=step, **opts)
                ui(0, self.installed, exe, None)
            except Exception as e:
                ui(0, self.installed, None, e)
        threading.Thread(target=work, daemon=True).start()

    def installed(self, exe, err):
        self.busy = False
        if err:
            messagebox.showerror("No se pudo instalar", str(err), parent=self.root)
            self.page = 1
            self.show()
            return
        self.exe = exe
        self.root.after(500, self._to_browsers)

    def _to_browsers(self):
        self.page = 3
        self.show()

    # ------------------------------------------------------------ 4. navegadores
    def page_browsers(self):
        self.header("Conecta tus navegadores",
                    "Así, al hacer clic en una descarga, se abre Velox en vez del navegador. "
                    "Pulsa «Conectar» en cada navegador y sigue los 3 pasos; aquí verás cuando quede conectado.")
        if not self.browsers:
            self.browsers = br.detect()
            for b in self.browsers:
                im = br.icon_image(b.exe, px(32))
                if im is not None:
                    self.browser_icons[b.id] = IMG(im)
        self.listener_ok = self.listener.start() if not self.listener.httpd else True
        self.ext_dir = os.path.join(os.path.dirname(self.exe), "extension")
        if not self.browsers:
            card = gfx.Card(self.body, CONTENT_W, 90, pad=18)
            card.pack(anchor="w")
            label(card.inner, "No encontramos Chrome, Edge, Brave, Opera ni Vivaldi.", 10.5, "semibold", bg=CARD).pack(anchor="w")
            label(card.inner, "Si usas otro navegador basado en Chromium, carga la carpeta «extension» desde su "
                              "página de extensiones.", 9, fg=MUTED, bg=CARD, wrap=CONTENT_W - 36).pack(anchor="w")
        lst = tk.Frame(self.body, bg=BG)
        lst.pack(anchor="w")
        self.rows = {}
        rh = 58 if len(self.browsers) <= 3 else 50
        for b in self.browsers:
            card = gfx.Card(lst, CONTENT_W, rh, pad=10)
            card.pack(anchor="w", pady=(0, px(8)))
            inner = card.inner
            if b.id in self.browser_icons:
                tk.Label(inner, image=self.browser_icons[b.id], bg=CARD).place(x=px(4), rely=0.5, anchor="w")
            label(inner, b.name, 10.5, "semibold", bg=CARD).place(x=px(48), rely=0.5, anchor="w")
            st = tk.Label(inner, bg=CARD, bd=0)
            st.place(x=px(200), rely=0.5, anchor="w")
            btn = gfx.Button(inner, "Conectar", lambda b=b: self.connect(b), kind="secondary", width=112, bg=CARD,
                             icon="link")
            btn.place(relx=1, rely=0.5, anchor="e")
            self.rows[b.id] = (st, btn)
        # guía
        self.guide = tk.Frame(self.body, bg=BG)
        self.guide.pack(anchor="w", fill="x", pady=(px(6), 0))
        self._pills = {}
        self._refresh_browsers()
        if self.selected_browser:
            self._show_guide(self.selected_browser)
        self.foot_note.configure(text="" if getattr(self, "listener_ok", False) else
                                 "No se puede comprobar la conexión ahora (puerto ocupado).")
        self.buttons(back=False, next_text="Continuar", cancel=False, show_cancel=False)

    def _pill(self, text, color):
        key = (text, color)
        if key not in self._pills:
            self._pills[key] = IMG(gfx.pill(text, color, CARD))
        return self._pills[key]

    def _refresh_browsers(self):
        if self.page != 3 or not self.body.winfo_exists():
            return
        any_ok = False
        for bid, (st, btn) in self.rows.items():
            if not st.winfo_exists():
                return
            ok = bid in self.listener.seen
            any_ok = any_ok or ok
            if ok:
                st.configure(image=self._pill("Conectado", GREEN))
                btn.set_text("      Listo")
                btn.set_enabled(False)
            elif self.selected_browser and self.selected_browser.id == bid:
                st.configure(image=self._pill("Esperando la extensión…", YELLOW))
            else:
                st.configure(image=self._pill("Sin conectar", "#7d8597"))
        if self.selected_browser and self.selected_browser.id in self.listener.seen and self.guide.winfo_children():
            for w in self.guide.winfo_children():
                w.destroy()
            ok = tk.Frame(self.guide, bg=BG)
            ok.pack(anchor="w", pady=(px(6), 0))
            tk.Label(ok, text=chr(gfx.ICON["check"]), font=(self.icon_font, 14), fg=GREEN, bg=BG).pack(side="left")
            label(ok, f"  ¡{self.selected_browser.name} quedó conectado! Puedes conectar otro o continuar.", 10,
                  "semibold", fg=GREEN).pack(side="left")
            self.selected_browser = None
        self.btn_next.set_text("Continuar" if any_ok or not self.browsers else "Omitir por ahora")
        self.root.after(500, self._refresh_browsers)

    def connect(self, b):
        self.selected_browser = b
        self.root.clipboard_clear()
        self.root.clipboard_append(self.ext_dir)
        try:
            b.open_extensions_page()
        except Exception as e:
            messagebox.showerror(b.name, f"No se pudo abrir {b.name}: {e}", parent=self.root)
        self._show_guide(b)

    def _show_guide(self, b):
        for w in self.guide.winfo_children():
            w.destroy()
        steps = [f"Activa «Modo de desarrollador» ({b.devmode_where}).",
                 "Pulsa «Cargar descomprimida» (o «Cargar extensión sin empaquetar»).",
                 "En la ventana que se abre, pega la ruta con Ctrl+V y pulsa «Seleccionar carpeta»."]
        card = gfx.Card(self.guide, CONTENT_W, 22 + 30 * len(steps) + 44, fill="#141c30", outline="#25365e",
                        pad=14)
        card.pack(anchor="w")
        inner = card.inner
        inner.configure(bg="#141c30")
        for i, s in enumerate(steps):
            r = tk.Frame(inner, bg="#141c30")
            r.pack(anchor="w", pady=px(2))
            tk.Label(r, text=str(i + 1), font=("Segoe UI Semibold", 9), fg="#ffffff", bg=gfx.ACCENT, width=2).pack(
                side="left")
            label(r, "  " + s, 9.5, bg="#141c30").pack(side="left")
        pr = tk.Frame(inner, bg="#141c30")
        pr.pack(anchor="w", pady=(px(8), 0), fill="x")
        tk.Label(pr, text=chr(gfx.ICON["copy"]), font=(self.icon_font, 10), fg="#9fb3df", bg="#141c30").pack(side="left")
        label(pr, "  Ruta copiada: ", 9, fg=MUTED, bg="#141c30").pack(side="left")
        label(pr, self.ext_dir, 9, fg="#c9d6f5", bg="#141c30", wrap=CONTENT_W - 170).pack(side="left")

    # ------------------------------------------------------------ 5. listo
    def page_done(self):
        top = tk.Frame(self.body, bg=BG)
        top.pack(anchor="w", pady=(px(10), 0))
        badge = IMG(gfx.success_badge(px(56)))
        tk.Label(top, image=badge, bg=BG).pack(side="left")
        txt = tk.Frame(top, bg=BG)
        txt.pack(side="left", padx=(px(10), 0))
        label(txt, "¡Todo listo!", 22, "semibold").pack(anchor="w")
        label(txt, f"{utils.APP_NAME} {utils.VERSION} está instalado.", 10.5, fg=MUTED).pack(anchor="w")
        connected = [br.NAMES.get(b, b) for b in sorted(self.listener.seen)]
        items = [("folder", "Instalado en", os.path.dirname(self.exe)),
                 ("globe", "Navegadores conectados", ", ".join(connected) if connected else
                  "Ninguno todavía — puedes conectarlos luego desde Velox → Opciones → Navegador"),
                 ("sync", "Actualizaciones", "Velox te avisará cuando haya una versión nueva y se instala con un clic")]
        card = gfx.Card(self.body, CONTENT_W, 30 + 58 * len(items), pad=16)
        card.pack(anchor="w", pady=(px(24), 0))
        for i, (ic, t, d) in enumerate(items):
            r = tk.Frame(card.inner, bg=CARD)
            r.pack(anchor="w", fill="x", pady=(0 if i == 0 else px(12), 0))
            tk.Label(r, text=chr(gfx.ICON[ic]), font=(self.icon_font, 15), fg="#9fb3df", bg=CARD).pack(
                side="left", anchor="n", pady=(px(4), 0))
            col = tk.Frame(r, bg=CARD)
            col.pack(side="left", padx=(px(14), 0))
            label(col, t, 9, fg=MUTED, bg=CARD).pack(anchor="w")
            label(col, d, 10, "semibold", bg=CARD, wrap=CONTENT_W - 100).pack(anchor="w")
        row = tk.Frame(self.body, bg=BG)
        row.pack(anchor="w", pady=(px(20), 0), fill="x")
        label(row, "Abrir Velox ahora", 10.5, "semibold").pack(side="left")
        gfx.Toggle(row, self.v_launch, bg=BG).pack(side="right")
        self.buttons(back=False, next_text="Finalizar", cancel=False, show_cancel=False)

    def finish(self):
        self.listener.stop()
        if self.exe:
            core.remember_extension_ids(os.path.dirname(self.exe), self.listener.ids)
        if self.v_launch.get() and self.exe:
            try:
                core.launch(os.path.dirname(self.exe))
            except Exception as e:
                messagebox.showwarning(utils.APP_NAME, f"No se pudo abrir Velox: {e}", parent=self.root)
        self.root.destroy()


def run_wizard(existing):
    root = init_root(f"Instalar {utils.APP_NAME}")
    Wizard(root, existing)
    root.mainloop()
    return 0


# =========================================================================== ventana de actualización
class Updater:
    def __init__(self, root, install_dir):
        self.root, self.dir = root, install_dir
        w, h = px(560), px(250)
        old = (sc.read_manifest(install_dir) or {}).get("version", "")
        banner = gfx.gradient(w, px(6), "#4a93ff", "#8a63ff")
        self._banner = IMG(banner)
        tk.Label(root, image=self._banner, bd=0).place(x=0, y=0)
        lg = IMG(gfx.logo(px(56)))
        tk.Label(root, image=lg, bg=BG).place(x=px(32), y=px(40))
        label(root, "Actualizando Velox", 17, "semibold").place(x=px(106), y=px(38))
        label(root, (f"Versión {old}  →  {utils.VERSION}" if old and old != utils.VERSION else
                     f"Versión {utils.VERSION}"), 10,
              fg=MUTED).place(x=px(108), y=px(74))
        self.bar = gfx.Progress(root, 496, 8)
        self.bar.place(x=px(32), y=px(132))
        self.status = label(root, "Esperando a que Velox se cierre…", 9.5, fg=MUTED)
        self.status.place(x=px(32), y=px(152))
        self.note = label(root, "Tus descargas se guardan y continúan al terminar.", 9, fg=DIM)
        self.note.place(x=px(32), y=px(206))
        root.protocol("WM_DELETE_WINDOW", lambda: None)
        place_center(root, w, h)
        dark_titlebar(root)
        threading.Thread(target=self.work, daemon=True).start()

    def work(self):
        ui = self.root.after
        prev = core.previous_choices(self.dir)
        for attempt in range(3):
            try:
                core.install(self.dir, log=lambda m: ui(0, self.status.configure, {"text": m}),
                             progress=lambda f: ui(0, self.bar.set, f), **prev)
                break
            except Exception as e:
                if attempt == 2:
                    ui(0, self.failed, e)
                    return
                time.sleep(2)
        ui(0, self.status.configure, {"text": "¡Listo! Abriendo Velox…", "fg": GREEN})
        try:
            core.launch(self.dir)
        except Exception:
            pass
        ui(1200, self.root.destroy)

    def failed(self, e):
        self.status.configure(text="No se pudo actualizar.", fg=RED)
        messagebox.showerror("Actualizar Velox", f"No se pudo completar la actualización:\n{e}\n\n"
                             "Tu versión anterior sigue instalada.", parent=self.root)
        try:
            core.launch(self.dir)
        except Exception:
            pass
        self.root.destroy()


def run_update(install_dir):
    root = init_root("Actualizando Velox")
    Updater(root, install_dir)
    root.mainloop()
    return 0
