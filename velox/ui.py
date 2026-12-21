"""Interfaz gráfica (tkinter, tema oscuro)."""
import ctypes
import os
import queue
import shutil
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import browsers as br
from . import updater
from . import utils
from .engine import ACTIVE, STATUS_TEXT, friendly_error, probe
from .utils import CATEGORIES, human_size, human_speed, human_time

C = dict(bg="#15171c", panel="#1c1f26", panel2="#252933", side="#111318", fg="#e8eaf0",
         muted="#8a93a5", accent="#3d8bfd", accent2="#2c6fd8", accent_dim="#244a85",
         border="#2c313c", sel="#24467a", hover="#2a2f3a", green="#2fbf71", red="#f05a5a",
         yellow="#f2a93b", gray="#5d6474", orange="#ff9f43")

# Color de cada estado (lista, barras, botones)
STATE_COLOR = {"downloading": "#3d8bfd", "connecting": "#f2c94c", "waiting": "#f2c94c", "assembling": "#3d8bfd",
               "paused": "#ff9f43", "queued": "#8a93a5", "completed": "#2fbf71", "error": "#f05a5a"}
FONT = ("Segoe UI", 10)
FONT_B = ("Segoe UI Semibold", 10)
FONT_S = ("Segoe UI", 9)
FONT_T = ("Segoe UI Semibold", 14)
FONT_H = ("Segoe UI Semibold", 11)


SCALE = 1.0


def px(n):
    """Convierte píxeles de diseño (96 ppp) a píxeles reales según el escalado de Windows."""
    return int(round(n * SCALE))


# --------------------------------------------------------------------------- estilo
def dark_titlebar(win):
    if os.name != "nt":
        return
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        val = ctypes.c_int(1)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break
    except Exception:
        pass


def setup_style(root):
    global SCALE
    try:
        SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0)
    except tk.TclError:
        SCALE = 1.0
    st = ttk.Style(root)
    st.theme_use("clam")
    root.configure(bg=C["bg"])
    st.configure(".", background=C["bg"], foreground=C["fg"], fieldbackground=C["panel2"],
                 bordercolor=C["border"], lightcolor=C["border"], darkcolor=C["border"],
                 troughcolor=C["panel2"], focuscolor=C["accent"], font=FONT,
                 insertcolor=C["fg"], selectbackground=C["sel"], selectforeground="#ffffff")
    for name, bg in (("TFrame", C["bg"]), ("Panel.TFrame", C["panel"]), ("Side.TFrame", C["side"]),
                     ("Bar.TFrame", C["panel"])):
        st.configure(name, background=bg)
    st.configure("TLabel", background=C["bg"], foreground=C["fg"])
    st.configure("Muted.TLabel", foreground=C["muted"])
    st.configure("Small.TLabel", foreground=C["muted"], font=FONT_S)
    st.configure("Title.TLabel", font=FONT_T)
    st.configure("H.TLabel", font=FONT_H)
    st.configure("Panel.TLabel", background=C["panel"])
    st.configure("PanelMuted.TLabel", background=C["panel"], foreground=C["muted"])
    st.configure("PanelH.TLabel", background=C["panel"], font=FONT_H)
    st.configure("Bar.TLabel", background=C["panel"], foreground=C["muted"], font=FONT_S)

    st.configure("TButton", background=C["panel2"], foreground=C["fg"], borderwidth=1,
                 bordercolor=C["border"], padding=(14, 6), relief="flat", focusthickness=0)
    st.map("TButton", background=[("pressed", C["border"]), ("active", C["hover"]), ("disabled", C["panel"])],
           foreground=[("disabled", C["gray"])])
    st.configure("Accent.TButton", background=C["accent"], foreground="#ffffff", bordercolor=C["accent"])
    st.map("Accent.TButton", background=[("pressed", C["accent2"]), ("active", C["accent2"]),
                                         ("disabled", C["panel2"])],
           bordercolor=[("active", C["accent2"])])
    st.configure("Tool.TButton", background=C["panel"], bordercolor=C["panel"], padding=(11, 9),
                 lightcolor=C["panel"], darkcolor=C["panel"])
    st.map("Tool.TButton", background=[("pressed", C["border"]), ("active", C["hover"]), ("disabled", C["panel"])],
           bordercolor=[("active", C["hover"])], lightcolor=[("active", C["hover"])],
           darkcolor=[("active", C["hover"])], foreground=[("disabled", C["gray"])])
    st.configure("ToolAccent.TButton", background=C["accent"], foreground="#fff", bordercolor=C["accent"],
                 padding=(13, 9), lightcolor=C["accent"], darkcolor=C["accent"])
    st.map("ToolAccent.TButton", background=[("pressed", C["accent2"]), ("active", C["accent2"])],
           bordercolor=[("active", C["accent2"])], lightcolor=[("active", C["accent2"])],
           darkcolor=[("active", C["accent2"])])

    st.configure("TEntry", fieldbackground=C["panel2"], foreground=C["fg"], padding=6)
    st.map("TEntry", bordercolor=[("focus", C["accent"])], lightcolor=[("focus", C["accent"])])
    st.configure("TCombobox", fieldbackground=C["panel2"], background=C["panel2"], foreground=C["fg"],
                 arrowcolor=C["fg"], padding=5)
    st.map("TCombobox", fieldbackground=[("readonly", C["panel2"])], foreground=[("readonly", C["fg"])],
           selectbackground=[("readonly", C["panel2"])], selectforeground=[("readonly", C["fg"])],
           background=[("active", C["hover"])])
    root.option_add("*TCombobox*Listbox.background", C["panel2"])
    root.option_add("*TCombobox*Listbox.foreground", C["fg"])
    root.option_add("*TCombobox*Listbox.selectBackground", C["sel"])
    root.option_add("*TCombobox*Listbox.font", FONT)
    st.configure("TSpinbox", fieldbackground=C["panel2"], background=C["panel2"], foreground=C["fg"],
                 arrowcolor=C["fg"], padding=5)
    st.configure("TCheckbutton", background=C["bg"], foreground=C["fg"], indicatorbackground=C["panel2"],
                 indicatorforeground="#ffffff", indicatormargin=(0, 0, 8, 0))
    st.map("TCheckbutton", indicatorbackground=[("selected", C["accent"]), ("active", C["hover"])],
           background=[("active", C["bg"])])

    st.configure("Treeview", background=C["panel"], fieldbackground=C["panel"], foreground=C["fg"],
                 rowheight=px(30), borderwidth=0, font=FONT)
    st.map("Treeview", background=[("selected", C["sel"])], foreground=[("selected", "#ffffff")])
    st.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    st.configure("Treeview.Heading", background=C["panel2"], foreground=C["muted"], relief="flat",
                 borderwidth=0, padding=(8, 7), font=FONT_S)
    st.map("Treeview.Heading", background=[("active", C["hover"])])
    st.configure("Small.Treeview", rowheight=px(24), font=FONT_S)

    for name, col in (("Horizontal.TProgressbar", C["accent"]), ("Green.Horizontal.TProgressbar", C["green"]),
                      ("Red.Horizontal.TProgressbar", C["red"]), ("Orange.Horizontal.TProgressbar", C["orange"])):
        st.configure(name, troughcolor=C["panel2"], background=col, bordercolor=C["panel2"],
                     lightcolor=col, darkcolor=col, thickness=px(10))
    st.configure("TNotebook", background=C["bg"], borderwidth=0, tabmargins=(0, 0, 0, 0))
    st.configure("TNotebook.Tab", background=C["panel"], foreground=C["muted"], padding=(16, 7), borderwidth=0)
    st.map("TNotebook.Tab", background=[("selected", C["panel2"])], foreground=[("selected", C["fg"])])
    for o in ("Vertical", "Horizontal"):
        st.configure(f"{o}.TScrollbar", background=C["panel2"], troughcolor=C["panel"], arrowcolor=C["muted"],
                     bordercolor=C["panel"], lightcolor=C["panel2"], darkcolor=C["panel2"])
        st.map(f"{o}.TScrollbar", background=[("active", C["hover"])])
    st.configure("TSeparator", background=C["border"])


def make_menu(parent):
    return tk.Menu(parent, tearoff=0, bg=C["panel2"], fg=C["fg"], activebackground=C["sel"],
                   activeforeground="#ffffff", bd=0, relief="flat", font=FONT,
                   disabledforeground=C["gray"])


def center(win, parent=None, w=None, h=None):
    win.update_idletasks()
    fixed = bool(w and h)
    w = w or win.winfo_reqwidth()
    h = h or win.winfo_reqheight()
    if parent is not None and parent.winfo_viewable():
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - h) // 3
    else:
        x = (win.winfo_screenwidth() - w) // 2
        y = (win.winfo_screenheight() - h) // 3
    if fixed:
        win.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
    else:  # dejar que Tk calcule el tamaño natural (respeta el escalado de pantalla)
        win.geometry(f"+{max(0, x)}+{max(0, y)}")


def force_foreground(win):
    """Pone la ventana delante y con el foco aunque otra app (el navegador) esté activa.

    Windows no deja que un programa en segundo plano se ponga delante por su cuenta; uniendo
    temporalmente su cola de entrada con la de la ventana activa sí lo permite.
    """
    if os.name != "nt":
        return
    try:
        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        win.update_idletasks()
        hwnd = u.GetParent(win.winfo_id()) or win.winfo_id()
        fg = u.GetForegroundWindow()
        if fg == hwnd:
            return
        fg_thread = u.GetWindowThreadProcessId(fg, None)
        me = k.GetCurrentThreadId()
        attached = bool(fg_thread and fg_thread != me and u.AttachThreadInput(me, fg_thread, True))
        try:
            u.ShowWindow(hwnd, 9)          # SW_RESTORE
            u.BringWindowToTop(hwnd)
            u.SetForegroundWindow(hwnd)
            u.SetActiveWindow(hwnd)
        finally:
            if attached:
                u.AttachThreadInput(me, fg_thread, False)
        if u.GetForegroundWindow() != hwnd:
            class FLASHWINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("hwnd", ctypes.c_void_p), ("dwFlags", ctypes.c_uint),
                            ("uCount", ctypes.c_uint), ("dwTimeout", ctypes.c_uint)]
            fi = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 3 | 12, 3, 0)  # parpadea hasta que se active
            u.FlashWindowEx(ctypes.byref(fi))
    except Exception:
        pass


def bring_to_front(win, keep_on_top=False):
    """keep_on_top: la ventana queda encima de todo hasta que el usuario la use (descargas del navegador)."""
    try:
        win.deiconify()
        win.lift()
        win.attributes("-topmost", True)
        force_foreground(win)
        win.focus_force()
        if keep_on_top:
            def release(_e=None):
                try:
                    win.attributes("-topmost", False)
                except tk.TclError:
                    pass
            win.bind("<ButtonPress>", release, add="+")
            win.bind("<KeyPress>", release, add="+")
            win.after(60000, release)
        else:
            win.after(400, lambda: win.winfo_exists() and win.attributes("-topmost", False))
    except tk.TclError:
        pass


def work_area():
    try:
        from ctypes import wintypes
        r = wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
        return r.left, r.top, r.right, r.bottom
    except Exception:
        return None


def progress_text(pct):
    if pct is None:
        return "—"
    filled = int(pct // 10)
    return "▰" * filled + "▱" * (10 - filled) + f"  {pct:.1f} %".replace(".", ",")


# --------------------------------------------------------------------------- widgets
class SegmentBar(tk.Canvas):
    """Mapa visual de las partes que se están descargando en paralelo."""

    def __init__(self, parent, height=18, bg=C["panel"]):
        super().__init__(parent, height=px(height), bg=bg, highlightthickness=0, bd=0)

    def draw(self, task):
        self.delete("all")
        w = max(10, self.winfo_width())
        h = int(self["height"])
        self.create_rectangle(0, 0, w, h, fill=C["panel2"], width=0)
        if task is None:
            return
        if task.status == "completed":
            self.create_rectangle(0, 0, w, h, fill=C["green"], width=0)
            return
        total = task.total_size
        if total <= 0:
            done = task.downloaded()
            if done:
                x = (time.time() * 120) % (w + 80) - 80
                self.create_rectangle(max(0, x), 0, min(w, x + 80), h, fill=C["accent"], width=0)
            return
        col = STATE_COLOR.get(task.status, C["accent"])
        dim = {"paused": "#7a5230", "error": "#7a3434"}.get(task.status, C["accent_dim"])
        for start, end, dl, active in task.segments_snapshot():
            x0 = start / total * w
            x1 = (start + dl) / total * w
            if x1 - x0 >= 0.5:
                self.create_rectangle(x0, 0, x1, h, fill=col if active or task.status in ("paused", "error") else dim,
                                      width=0)
            if active and end >= 0:
                self.create_rectangle(x1, 0, min(w, x1 + 2), h, fill="#ffffff", width=0)
        # separadores de segmentos
        for start, end, dl, active in task.segments_snapshot():
            if start > 0:
                x = start / total * w
                self.create_line(x, 0, x, h, fill=C["panel"])


class RowOverlays:
    """Dibuja sobre la lista, en cada fila visible, una barra de progreso real y el estado con su
    color; las descargas en pausa o con error llevan un botón «Reanudar» / «Reintentar»."""

    def __init__(self, app):
        self.app = app
        self.tree = app.tree
        self.rows = {}       # iid -> (canvas_progreso, canvas_estado)
        self.cache = {}
        self.hover = None
        for ev in ("<Configure>", "<ButtonRelease-1>", "<B1-Motion>"):
            self.tree.bind(ev, lambda e: self.tree.after_idle(self.update), add="+")

    # ---- eventos que deben llegar a la lista aunque el ratón esté sobre una barra
    def _bind_common(self, cv, iid):
        def select(e):
            if not (e.state & 0x0004 or e.state & 0x0001):     # sin Ctrl/Shift: selección simple
                self.tree.selection_set(iid)
            else:
                self.tree.selection_add(iid)
            self.tree.focus(iid)
        cv.bind("<Button-1>", select)
        cv.bind("<Double-1>", lambda e: (self.tree.selection_set(iid), self.app._on_double()))
        cv.bind("<Button-3>", lambda e: self._right(e, iid))
        cv.bind("<MouseWheel>", lambda e: self.tree.yview_scroll(int(-e.delta / 120), "units"))

    def _right(self, e, iid):
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
        ev = type("E", (), {"x_root": e.x_root, "y_root": e.y_root,
                            "y": e.y_root - self.tree.winfo_rooty(), "x": e.x_root - self.tree.winfo_rootx()})
        self.app._on_right_click(ev)

    def update(self):
        tree = self.tree
        if not tree.winfo_exists():
            return
        sel = set(tree.selection())
        seen = set()
        for iid in tree.get_children():
            bp = tree.bbox(iid, "progress")
            bs = tree.bbox(iid, "status")
            t = self.app.manager.get(iid)
            if not bp or not bs or not t:
                continue
            seen.add(iid)
            if iid not in self.rows:
                cp = tk.Canvas(tree, highlightthickness=0, bd=0, cursor="arrow")
                cs = tk.Canvas(tree, highlightthickness=0, bd=0)
                self._bind_common(cp, iid)
                self._bind_common(cs, iid)
                cs.bind("<Motion>", lambda e, i=iid: self._motion(e, i))
                cs.bind("<Leave>", lambda e, i=iid: self._leave(i))
                cs.bind("<Button-1>", lambda e, i=iid: self._click_status(e, i), add="+")
                self.rows[iid] = (cp, cs)
            cp, cs = self.rows[iid]
            bg = C["sel"] if iid in sel else C["panel"]
            cp.place(x=bp[0] + 1, y=bp[1] + 1, width=max(1, bp[2] - 2), height=max(1, bp[3] - 2))
            cs.place(x=bs[0] + 1, y=bs[1] + 1, width=max(1, bs[2] - 2), height=max(1, bs[3] - 2))
            pct = t.progress()
            key = (t.status, None if pct is None else round(pct, 1), bg, bp[2], bp[3], bs[2], bs[3],
                   self.hover == iid, t.error, t.last_error)
            if self.cache.get(iid) == key:
                continue
            self.cache[iid] = key
            self._draw_progress(cp, t, pct, bg, bp[2] - 2, bp[3] - 2)
            self._draw_status(cs, t, bg, bs[2] - 2, bs[3] - 2, self.hover == iid)
        for iid in list(self.rows):
            if iid not in seen:
                for c in self.rows.pop(iid):
                    c.destroy()
                self.cache.pop(iid, None)

    # ---- dibujo
    @staticmethod
    def _pill(cv, x0, y0, x1, y1, fill, outline=""):
        r = (y1 - y0) / 2
        if x1 - x0 < 2 * r:
            x1 = x0 + 2 * r
        cv.create_oval(x0, y0, x0 + 2 * r, y1, fill=fill, outline=outline or fill)
        cv.create_oval(x1 - 2 * r, y0, x1, y1, fill=fill, outline=outline or fill)
        cv.create_rectangle(x0 + r, y0, x1 - r, y1, fill=fill, outline="")
        if outline:
            cv.create_line(x0 + r, y0, x1 - r, y0, fill=outline)
            cv.create_line(x0 + r, y1, x1 - r, y1, fill=outline)

    def _draw_progress(self, cv, t, pct, bg, w, h):
        cv.configure(bg=bg)
        cv.delete("all")
        col = STATE_COLOR.get(t.status, C["accent"])
        txt = "—" if pct is None else (f"{pct:.1f} %".replace(".", ",") if pct < 100 else "100 %")
        tw = px(54)
        bh = max(6, px(7))
        y0 = (h - bh) // 2
        x0, x1 = px(8), max(px(20), w - tw)
        self._pill(cv, x0, y0, x1, y0 + bh, "#2a2f3b" if bg == C["panel"] else "#1b3660")
        if pct:
            fx = x0 + (x1 - x0) * min(100.0, pct) / 100
            if fx - x0 >= 1:
                self._pill(cv, x0, y0, max(fx, x0 + bh), y0 + bh, col)
        elif pct is None and t.status in ACTIVE:
            self._pill(cv, x0, y0, x0 + (x1 - x0) * 0.25, y0 + bh, col)
        cv.create_text(w - px(6), h / 2, text=txt, anchor="e", fill=C["fg"] if t.status != "paused" else "#ffc38a",
                       font=FONT_S)

    def _status_text(self, t):
        txt = STATUS_TEXT.get(t.status, t.status)
        if t.status == "error" and t.error:
            txt = t.error
        elif t.status == "waiting" and t.last_error:
            txt = "Reintentando…"
        return txt

    def _button(self, t):
        if t.status == "paused":
            return "▶  Reanudar", C["orange"]
        if t.status == "error":
            return "↻  Reintentar", C["red"]
        return None

    def _draw_status(self, cv, t, bg, w, h, hover):
        cv.configure(bg=bg)
        cv.delete("all")
        col = STATE_COLOR.get(t.status, C["muted"])
        r = px(4)
        cy = h / 2
        cv.create_oval(px(8), cy - r, px(8) + 2 * r, cy + r, fill=col, outline=col)
        btn = self._button(t)
        bw = px(108) if btn else 0
        text = {"paused": "En pausa", "error": "Error"}.get(t.status) if btn else self._status_text(t)
        text = self._fit(text, w - bw - px(36))
        fg = {"paused": "#ffc38a", "error": "#f7a3a3", "completed": "#9fe3bf"}.get(t.status, C["fg"])
        cv.create_text(px(8) + 2 * r + px(8), cy, text=text, anchor="w", fill=fg, font=FONT)
        cv._btn = None
        if btn and w > bw + px(60):
            label, bcol = btn
            bx1 = w - px(6)
            bx0 = bx1 - bw
            by0, by1 = cy - px(11), cy + px(11)
            fill = bcol if hover else bg
            self._pill(cv, bx0, by0, bx1, by1, fill, outline=bcol)
            cv.create_text((bx0 + bx1) / 2, cy, text=label, fill="#ffffff" if hover else bcol,
                           font=("Segoe UI Semibold", 9))
            cv._btn = (bx0, by0, bx1, by1)

    _font = None

    def _fit(self, text, width):
        """Recorta el texto con «…» para que quepa en una línea."""
        from tkinter import font as tkfont
        if RowOverlays._font is None:
            RowOverlays._font = tkfont.Font(font=FONT)
        f = RowOverlays._font
        if f.measure(text) <= width:
            return text
        while text and f.measure(text + "…") > width:
            text = text[:-1]
        return text.rstrip() + "…"

    # ---- botón
    def _inside_btn(self, cv, e):
        b = getattr(cv, "_btn", None)
        return b and b[0] <= e.x <= b[2] and b[1] <= e.y <= b[3]

    def _motion(self, e, iid):
        cv = self.rows.get(iid, (None, None))[1]
        on = bool(cv and self._inside_btn(cv, e))
        cv.configure(cursor="hand2" if on else "arrow")
        if (self.hover == iid) != on:
            self.hover = iid if on else None
            self.update()

    def _leave(self, iid):
        if self.hover == iid:
            self.hover = None
            self.update()

    def _click_status(self, e, iid):
        cv = self.rows.get(iid, (None, None))[1]
        if cv and self._inside_btn(cv, e):
            self.app.manager.resume(iid)
            self.hover = None
            self.app.refresh(force=True)
            return "break"


class SideItem(tk.Frame):
    def __init__(self, parent, key, text, on_click, indent=False):
        super().__init__(parent, bg=C["side"], cursor="hand2")
        self.key = key
        self.selected = False
        self.on_click = on_click
        self.bar = tk.Frame(self, bg=C["side"], width=px(3))
        self.bar.pack(side="left", fill="y")
        self.lbl = tk.Label(self, text=text, bg=C["side"], fg=C["fg"], font=FONT, anchor="w",
                            padx=18 if indent else 14, pady=7)
        self.lbl.pack(side="left", fill="x", expand=True)
        self.cnt = tk.Label(self, text="", bg=C["side"], fg=C["muted"], font=FONT_S, padx=12)
        self.cnt.pack(side="right")
        for wdg in (self, self.lbl, self.cnt):
            wdg.bind("<Button-1>", lambda e: self.on_click(self.key))
            wdg.bind("<Enter>", lambda e: self._paint(True))
            wdg.bind("<Leave>", lambda e: self._paint(False))

    def _paint(self, hover=False):
        bg = C["panel2"] if self.selected else (C["hover"] if hover else C["side"])
        for wdg in (self, self.lbl, self.cnt):
            wdg.configure(bg=bg)
        self.bar.configure(bg=C["accent"] if self.selected else bg)
        self.lbl.configure(fg="#ffffff" if self.selected else C["fg"])

    def set_selected(self, sel):
        self.selected = sel
        self._paint()

    def set_count(self, n):
        self.cnt.configure(text=str(n) if n else "")


# --------------------------------------------------------------------------- app
class App:
    COLS = (("name", "Archivo", 240, "w"), ("size", "Tamaño", 85, "e"), ("progress", "Progreso", 200, "w"),
            ("speed", "Velocidad", 90, "e"), ("eta", "Restante", 80, "e"),
            ("status", "Estado", 230, "w"), ("added", "Añadido", 125, "w"))

    def __init__(self, root, settings, manager, server, server_ok, start_minimized=False):
        self.root = root
        self.settings = settings
        self.manager = manager
        self.server = server
        self.server_ok = server_ok
        self.incoming = queue.Queue()
        self.ui_queue = queue.Queue()
        self.filter = "all"
        self.sort_col = "added"
        self.sort_rev = True
        self._row_cache = {}
        self.progress_windows = {}
        self.toasts = []
        self._last_clip = None
        self._clip_tick = 0

        root.title(utils.APP_NAME)
        setup_style(root)
        root.minsize(px(980), px(560))
        self._set_icon(root)
        self._build()
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        center(root, None, min(px(1280), int(sw * 0.92)), min(px(740), int(sh * 0.88)))
        dark_titlebar(root)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        if start_minimized:
            root.iconify()
        try:
            self._last_clip = root.clipboard_get()
        except tk.TclError:
            self._last_clip = ""
        self._poll()
        self._refresh_loop()
        self.update_info = None
        root.after(5000, self._auto_check_updates)

    # ---------------------------------------------------------------- utilidades
    def _set_icon(self, win):
        try:
            if not hasattr(self, "_icon_img"):
                self._icon_img = tk.PhotoImage(file=os.path.join(utils.resource_dir(), "assets", "icon.png"))
            win.iconphoto(True, self._icon_img)
        except Exception:
            pass

    def call(self, fn):
        """Ejecuta fn en el hilo de la interfaz (seguro desde otros hilos)."""
        self.ui_queue.put(fn)

    def selected_tasks(self):
        out = []
        for iid in self.tree.selection():
            t = self.manager.get(iid)
            if t:
                out.append(t)
        return out

    # ---------------------------------------------------------------- construcción
    def _build(self):
        root = self.root
        # barra de herramientas
        bar = ttk.Frame(root, style="Bar.TFrame", padding=(10, 8))
        bar.pack(side="top", fill="x")
        brand = tk.Frame(bar, bg=C["panel"])
        brand.pack(side="left", padx=(4, 18))
        try:
            size = min((24, 28, 32, 36, 44), key=lambda v: abs(v - 26 * SCALE))
            self._brand_img = tk.PhotoImage(file=os.path.join(utils.resource_dir(), "assets", f"logo{size}.png"))
            tk.Label(brand, image=self._brand_img, bg=C["panel"]).pack(side="left")
        except tk.TclError:
            tk.Label(brand, text="▼", bg=C["accent"], fg="#fff", font=("Segoe UI Black", 12), width=2).pack(side="left")
        tk.Label(brand, text=" Velox", bg=C["panel"], fg=C["fg"], font=("Segoe UI Semibold", 15)).pack(side="left")
        self.buttons = {}
        spec = [("add", "＋  Añadir URL", self.add_url, "ToolAccent.TButton"),
                ("sep", None, None, None),
                ("resume", "▶  Reanudar", self.resume_selected, None),
                ("pause", "⏸  Pausar", self.pause_selected, None),
                ("remove", "✕  Eliminar", self.remove_selected, None),
                ("sep", None, None, None),
                ("resume_all", "Reanudar todo", self.resume_all, None),
                ("pause_all", "Detener todo", self.pause_all, None),
                ("clear", "Limpiar", self.clear_completed, None),
                ("sep", None, None, None),
                ("options", "Opciones", self.open_options, None)]
        for key, text, cmd, style in spec:
            if key == "sep":
                tk.Frame(bar, bg=C["border"], width=1, height=px(26)).pack(side="left", padx=px(6))
                continue
            b = ttk.Button(bar, text=text, command=cmd, style=style or "Tool.TButton")
            b.pack(side="left", padx=2)
            self.buttons[key] = b
        # búsqueda
        sf = tk.Frame(bar, bg=C["panel2"], highlightthickness=1, highlightbackground=C["border"],
                      highlightcolor=C["accent"])
        sf.pack(side="right", padx=4, before=brand)
        tk.Label(sf, text="⌕", bg=C["panel2"], fg=C["muted"], font=("Segoe UI", 12)).pack(side="left", padx=(8, 0))
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *a: self.refresh(force=True))
        se = tk.Entry(sf, textvariable=self.search_var, bg=C["panel2"], fg=C["fg"], insertbackground=C["fg"],
                      relief="flat", font=FONT, width=20)
        se.pack(side="left", padx=6, pady=6)
        self._placeholder(se, "Buscar descargas…")
        tk.Frame(root, bg=C["border"], height=1).pack(side="top", fill="x")

        # barra de estado
        status = ttk.Frame(root, style="Bar.TFrame", padding=(12, 5))
        status.pack(side="bottom", fill="x")
        self.status_left = ttk.Label(status, style="Bar.TLabel")
        self.status_left.pack(side="left")
        self.status_server = tk.Label(status, bg=C["panel"], font=FONT_S, cursor="hand2")
        self.status_server.pack(side="right")
        self.status_server.bind("<Button-1>", lambda e: BrowserConnectDialog(self))
        self.status_limit = tk.Label(status, bg=C["panel"], fg=C["muted"], font=FONT_S, cursor="hand2")
        self.status_limit.pack(side="right", padx=16)
        self.status_limit.bind("<Button-1>", lambda e: self.open_options(tab=1))
        tk.Frame(root, bg=C["border"], height=1).pack(side="bottom", fill="x")

        body = tk.Frame(root, bg=C["bg"])
        body.pack(side="top", fill="both", expand=True)
        self.body = body
        self.update_bar = None

        # barra lateral
        side = tk.Frame(body, bg=C["side"], width=px(210))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        self.side_items = {}

        def header(text):
            tk.Label(side, text=text, bg=C["side"], fg=C["gray"], font=("Segoe UI Semibold", 8),
                     anchor="w", padx=16, pady=(4)).pack(fill="x", pady=(14, 2))

        header("DESCARGAS")
        for key, text in (("all", "Todas"), ("active", "Descargando"), ("queued", "En cola"),
                          ("unfinished", "Inacabadas"), ("completed", "Completadas"), ("error", "Con error")):
            it = SideItem(side, key, text, self.set_filter)
            it.pack(fill="x")
            self.side_items[key] = it
        header("CATEGORÍAS")
        for cat in CATEGORIES:
            it = SideItem(side, "cat:" + cat, cat, self.set_filter)
            it.pack(fill="x")
            self.side_items["cat:" + cat] = it
        self.side_items["all"].set_selected(True)

        main = tk.Frame(body, bg=C["bg"])
        main.pack(side="left", fill="both", expand=True)

        # panel de detalles (abajo)
        self.details = DetailPanel(main, self)
        self.details.pack(side="bottom", fill="x")
        tk.Frame(main, bg=C["border"], height=1).pack(side="bottom", fill="x")

        # lista
        lf = tk.Frame(main, bg=C["panel"])
        lf.pack(side="top", fill="both", expand=True)
        cols = [c[0] for c in self.COLS]
        self.tree = ttk.Treeview(lf, columns=cols, show="headings", selectmode="extended")
        for key, text, width, anchor in self.COLS:
            self.tree.heading(key, text=text, anchor=anchor, command=lambda k=key: self.sort_by(k))
            self.tree.column(key, width=px(width), minwidth=px(50), anchor=anchor, stretch=(key == "name"))
        vs = ttk.Scrollbar(lf, orient="vertical", command=self.tree.yview)

        def on_scroll(a, b):
            vs.set(a, b)
            if hasattr(self, "overlays"):
                self.tree.after_idle(self.overlays.update)
        self.tree.configure(yscrollcommand=on_scroll)
        vs.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        for st, col in (("completed", "#9fe3bf"), ("error", "#f7a3a3"), ("waiting", C["yellow"]),
                        ("paused", "#ffc38a"), ("queued", C["muted"])):
            self.tree.tag_configure(st, foreground=col)
        self.overlays = RowOverlays(self)
        self.empty_lbl = tk.Label(lf, text="No hay descargas aquí todavía.\n\nPulsa «＋ Añadir URL» o descarga algo "
                                           "desde el navegador con la extensión instalada.",
                                  bg=C["panel"], fg=C["muted"], font=FONT, justify="center")

        self.tree.bind("<<TreeviewSelect>>", lambda e: (self.details.show(self._first_selected()),
                                                        self.overlays.update()))
        self.tree.bind("<Double-1>", self._on_double)
        self.tree.bind("<Return>", self._on_double)
        self.tree.bind("<Button-3>", self._on_right_click)
        self.tree.bind("<Delete>", lambda e: self.remove_selected())
        self.root.bind("<Control-n>", lambda e: self.add_url())
        self.root.bind("<Control-a>", lambda e: self.tree.selection_set(self.tree.get_children()))
        self.root.bind("<Control-v>", self._on_paste)
        self._update_sort_headings()

    def _placeholder(self, entry, text):
        def show(_=None):
            if not entry.get():
                entry._ph = True
                entry.insert(0, text)
                entry.configure(fg=C["gray"])

        def hide(_=None):
            if getattr(entry, "_ph", False):
                entry._ph = False
                entry.delete(0, "end")
                entry.configure(fg=C["fg"])

        entry.bind("<FocusIn>", hide)
        entry.bind("<FocusOut>", show)
        show()
        self._search_entry = entry

    def search_text(self):
        if getattr(self._search_entry, "_ph", False):
            return ""
        return self.search_var.get().strip().lower()

    def _first_selected(self):
        sel = self.tree.selection()
        return self.manager.get(sel[0]) if sel else None

    # ---------------------------------------------------------------- filtros / orden
    def set_filter(self, key):
        self.filter = key
        for k, it in self.side_items.items():
            it.set_selected(k == key)
        self.refresh(force=True)

    def _match(self, t):
        f = self.filter
        if f == "active" and t.status not in ACTIVE:
            return False
        if f == "queued" and t.status != "queued":
            return False
        if f == "unfinished" and t.status == "completed":
            return False
        if f == "completed" and t.status != "completed":
            return False
        if f == "error" and t.status != "error":
            return False
        if f.startswith("cat:") and t.category != f[4:]:
            return False
        q = self.search_text()
        if q and q not in t.filename.lower() and q not in t.url.lower():
            return False
        return True

    def sort_by(self, col):
        if self.sort_col == col:
            self.sort_rev = not self.sort_rev
        else:
            self.sort_col, self.sort_rev = col, col in ("added", "size", "speed", "progress")
        self._update_sort_headings()
        self.refresh(force=True)

    def _update_sort_headings(self):
        for key, text, _, _ in self.COLS:
            arrow = (" ▼" if self.sort_rev else " ▲") if key == self.sort_col else ""
            self.tree.heading(key, text=text + arrow)

    def _sort_key(self, t):
        c = self.sort_col
        if c == "name":
            return t.filename.lower()
        if c == "size":
            return t.total_size
        if c == "progress":
            return t.progress() or 0
        if c == "speed":
            return t.speed
        if c == "eta":
            e = t.eta()
            return e if e is not None else float("inf")
        if c == "status":
            return STATUS_TEXT.get(t.status, t.status)
        return t.created

    # ---------------------------------------------------------------- refresco
    def _row(self, t):
        status = STATUS_TEXT.get(t.status, t.status)
        if t.status == "error" and t.error:
            status = "Error: " + t.error
        elif t.status == "waiting" and t.last_error:
            status = "Reintentando: " + t.last_error
        return (t.filename,
                human_size(t.total_size),
                "",                      # barra dibujada por RowOverlays
                human_speed(t.speed) if t.status in ACTIVE else "",
                human_time(t.eta()) if t.status in ACTIVE else "",
                "",                      # estado + botón dibujados por RowOverlays
                time.strftime("%d/%m/%Y %H:%M", time.localtime(t.created)))

    def refresh(self, force=False):
        if not hasattr(self, "tree"):
            return
        tasks = self.manager.list_tasks()
        visible = sorted((t for t in tasks if self._match(t)), key=self._sort_key, reverse=self.sort_rev)
        ids = [t.id for t in visible]
        existing = set(self.tree.get_children())
        gone = existing - set(ids)
        if gone:
            self.tree.delete(*gone)
            for g in gone:
                self._row_cache.pop(g, None)
        for t in visible:
            vals = self._row(t)
            tags = (t.status,)
            if t.id in existing:
                if force or self._row_cache.get(t.id) != (vals, tags):
                    self.tree.item(t.id, values=vals, tags=tags)
            else:
                self.tree.insert("", "end", iid=t.id, values=vals, tags=tags)
            self._row_cache[t.id] = (vals, tags)
        if list(self.tree.get_children()) != ids:
            for i, iid in enumerate(ids):
                self.tree.move(iid, "", i)
        if ids:
            self.empty_lbl.place_forget()
        else:
            self.empty_lbl.place(relx=0.5, rely=0.42, anchor="center")
        self.overlays.update()

        # contadores
        counts = {k: 0 for k in self.side_items}
        for t in tasks:
            counts["all"] += 1
            if t.status in ACTIVE:
                counts["active"] += 1
            if t.status == "queued":
                counts["queued"] += 1
            if t.status != "completed":
                counts["unfinished"] += 1
            else:
                counts["completed"] += 1
            if t.status == "error":
                counts["error"] += 1
            k = "cat:" + t.category
            if k in counts:
                counts[k] += 1
        for k, it in self.side_items.items():
            it.set_count(counts.get(k, 0))

        total_speed = sum(t.speed for t in tasks if t.status in ACTIVE)
        self.status_left.configure(
            text=f"Velocidad total: {human_speed(total_speed) or '0 B/s'}     ·     Activas: {counts['active']}"
                 f"     ·     En cola: {counts['queued']}     ·     Total: {counts['all']}")
        lim = self.settings["speed_limit_kbps"]
        self.status_limit.configure(text=f"Límite: {human_speed(lim * 1024) if lim else 'sin límite'}")
        if self.server_ok:
            # La extensión avisa cada minuto; si pasan 3 sin noticias, no está instalada o está apagada.
            names = [br.NAMES.get(b, b.capitalize()) for b in self.server.connected_browsers()]
            recent = bool(names) or time.time() - self.server.last_contact < 180
            txt = (f"●  Conectado a {', '.join(names)}" if names else
                   "●  Extensión del navegador conectada" if recent else
                   "●  Extensión del navegador no detectada · Conectar")
            self.status_server.configure(text=txt, fg=C["green"] if recent else C["yellow"])
        else:
            self.status_server.configure(text="●  Integración con navegador no disponible (puerto ocupado)",
                                         fg=C["red"])

        # botones
        sel = self.selected_tasks()
        self.buttons["resume"].state(["!disabled"] if any(t.status in ("paused", "error") for t in sel) else ["disabled"])
        self.buttons["pause"].state(["!disabled"] if any(t.status in ACTIVE or t.status == "queued" for t in sel)
                                    else ["disabled"])
        self.buttons["remove"].state(["!disabled"] if sel else ["disabled"])

        self.details.show(self._first_selected())
        for tid, win in list(self.progress_windows.items()):
            win.refresh()

    def _refresh_loop(self):
        try:
            self.refresh()
        except tk.TclError:
            pass
        self.root.after(500, self._refresh_loop)

    def _poll(self):
        try:
            while True:
                fn = self.ui_queue.get_nowait()
                try:
                    fn()
                except Exception as e:
                    print("UI error:", e)
        except queue.Empty:
            pass
        try:
            while True:
                self.handle_incoming(self.incoming.get_nowait())
        except queue.Empty:
            pass
        try:
            while True:
                kind, tid = self.manager.events.get_nowait()
                self._on_event(kind, tid)
        except queue.Empty:
            pass
        self._clip_tick += 1
        if self._clip_tick >= 10:
            self._clip_tick = 0
            self._check_clipboard()
        self.root.after(100, self._poll)

    # ---------------------------------------------------------------- eventos
    def _on_event(self, kind, tid):
        t = self.manager.get(tid)
        if not t:
            return
        if kind == "completed" and self.settings["notify_on_complete"]:
            if self.settings["sound_on_complete"]:
                try:
                    import winsound
                    winsound.MessageBeep(winsound.MB_ICONASTERISK)
                except Exception:
                    pass
            Toast(self, "Descarga completada", f"{t.filename}\n{human_size(t.total_size)}", task=t, kind="ok")
        elif kind == "error":
            Toast(self, "La descarga se detuvo", f"{t.filename}\n{t.error}", task=None, kind="error")

    def handle_incoming(self, p):
        if p.get("_quit"):
            self.quit_app()
            return
        if p.get("_show"):
            bring_to_front(self.root)
            return
        if self.settings["show_dialog_on_capture"]:
            AddDialog(self, url=p["url"], filename=p.get("filename", ""), referrer=p.get("referrer", ""),
                      cookies=p.get("cookies", ""), user_agent=p.get("user_agent", ""),
                      size=p.get("size", 0), from_browser=True)
        else:
            t = self.manager.add(p["url"], filename=p.get("filename") or None, referrer=p.get("referrer", ""),
                                 cookies=p.get("cookies", ""), user_agent=p.get("user_agent", ""))
            Toast(self, "Descarga iniciada", t.filename, kind="info")

    def _check_clipboard(self):
        if not self.settings["clipboard_monitor"]:
            return
        try:
            clip = self.root.clipboard_get()
        except tk.TclError:
            return
        if clip == self._last_clip:
            return
        self._last_clip = clip
        text = (clip or "").strip()
        if "\n" in text or not utils.is_http_url(text):
            return
        if utils.file_ext(utils.filename_from_url(text)) in utils.EXT_TO_CAT or \
                utils.file_ext(utils.filename_from_url(text)) in self.settings.capture_extensions():
            AddDialog(self, url=text, from_browser=False)

    def _on_paste(self, event):
        if isinstance(event.widget, (tk.Entry, ttk.Entry)):
            return
        try:
            clip = self.root.clipboard_get().strip()
        except tk.TclError:
            return
        if utils.is_http_url(clip):
            AddDialog(self, url=clip)

    def _on_double(self, event=None):
        t = self._first_selected()
        if not t:
            return
        if t.status == "completed":
            self.open_file(t)
        else:
            self.open_progress(t)

    def _on_right_click(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
        sel = self.selected_tasks()
        if not sel:
            return
        t = sel[0]
        m = make_menu(self.root)
        done = t.status == "completed"
        m.add_command(label="Abrir", command=lambda: self.open_file(t), state="normal" if done else "disabled")
        m.add_command(label="Mostrar en la carpeta", command=lambda: self.open_folder(t))
        m.add_separator()
        m.add_command(label="Reanudar", command=self.resume_selected,
                      state="normal" if any(x.status in ("paused", "error") for x in sel) else "disabled")
        m.add_command(label="Pausar", command=self.pause_selected,
                      state="normal" if any(x.status in ACTIVE or x.status == "queued" for x in sel) else "disabled")
        m.add_command(label="Reiniciar desde cero", command=lambda: self.restart(t))
        m.add_separator()
        m.add_command(label="Actualizar dirección de descarga…", command=lambda: self.update_url(t),
                      state="disabled" if done else "normal")
        m.add_command(label="Copiar dirección", command=lambda: self.copy_url(t))
        m.add_command(label="Ver progreso y detalles", command=lambda: self.open_progress(t))
        m.add_separator()
        m.add_command(label="Eliminar…", command=self.remove_selected)
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    # ---------------------------------------------------------------- acciones
    def add_url(self):
        url = ""
        try:
            clip = self.root.clipboard_get().strip()
            if utils.is_http_url(clip) and "\n" not in clip:
                url = clip
        except tk.TclError:
            pass
        AddDialog(self, url=url)

    def resume_selected(self):
        for t in self.selected_tasks():
            if t.status in ("paused", "error"):
                self.manager.resume(t.id)
        self.refresh()

    def pause_selected(self):
        for t in self.selected_tasks():
            self.manager.pause(t.id)
        self.refresh()

    def resume_all(self):
        self.manager.resume_all()
        self.refresh()

    def pause_all(self):
        self.manager.pause_all()
        self.refresh()

    def clear_completed(self):
        n = sum(1 for t in self.manager.list_tasks() if t.status == "completed")
        if not n:
            return
        if messagebox.askyesno(utils.APP_NAME, f"¿Quitar {n} descarga(s) completada(s) de la lista?\n\n"
                                               "Los archivos NO se borran del disco.", parent=self.root):
            self.manager.clear_completed()
            self.refresh(force=True)

    def remove_selected(self):
        sel = self.selected_tasks()
        if sel:
            RemoveDialog(self, sel)

    def restart(self, t):
        if messagebox.askyesno(utils.APP_NAME, f"¿Reiniciar «{t.filename}» desde cero?\n"
                                               "Se descartará lo descargado hasta ahora.", parent=self.root):
            self.manager.restart(t.id)

    def update_url(self, t):
        UrlDialog(self, t)

    def copy_url(self, t):
        self.root.clipboard_clear()
        self.root.clipboard_append(t.url)
        self._last_clip = t.url

    def open_file(self, t):
        if os.path.exists(t.path):
            try:
                utils.open_path(t.path)
            except OSError as e:
                messagebox.showerror(utils.APP_NAME, f"No se pudo abrir el archivo:\n{e}", parent=self.root)
        else:
            messagebox.showwarning(utils.APP_NAME, "El archivo ya no existe en el disco.", parent=self.root)

    def open_folder(self, t):
        p = t.path if t.status == "completed" else t.part_path
        if not os.path.exists(p):
            p = t.path
        utils.show_in_folder(p)

    def open_progress(self, t):
        w = self.progress_windows.get(t.id)
        if w and w.winfo_exists():
            bring_to_front(w)
        else:
            self.progress_windows[t.id] = ProgressWindow(self, t.id)

    def open_options(self, tab=0):
        OptionsDialog(self, tab)

    def on_close(self):
        n = self.manager.active_count()
        if n and not messagebox.askyesno(
                utils.APP_NAME,
                f"Hay {n} descarga(s) en curso.\n\nEl progreso queda guardado y continuarán automáticamente "
                f"la próxima vez que abras {utils.APP_NAME}.\n\n¿Salir ahora?", parent=self.root):
            return
        self.quit_app()

    # ---------------------------------------------------------------- actualizaciones
    def _auto_check_updates(self):
        try:
            if self.settings["check_updates"] and updater.is_installed_copy() and updater.due(self.settings, 12):
                self.check_updates(manual=False)
        finally:
            self.root.after(3600 * 1000, self._auto_check_updates)

    def check_updates(self, manual=True, parent=None):
        if getattr(self, "_checking", False):
            return
        self._checking = True

        def work():
            try:
                m, err = updater.check(), None
            except Exception as e:
                m, err = None, e
            self.call(lambda: self._update_checked(m, err, manual, parent))
        threading.Thread(target=work, daemon=True, name="update-check").start()

    def _update_checked(self, m, err, manual, parent):
        self._checking = False
        par = parent if parent is not None and parent.winfo_exists() else self.root
        if err:
            if manual:
                messagebox.showwarning("Actualizaciones", "No se pudo comprobar si hay una versión nueva.\n\n"
                                                          f"{err}", parent=par)
            return
        self.settings.update(last_update_check=time.time())
        if not m:
            if manual:
                messagebox.showinfo("Actualizaciones", f"Ya tienes la última versión de Velox ({utils.VERSION}).",
                                    parent=par)
            return
        self.update_info = m
        if manual or m["version"] != self.settings["skipped_version"]:
            self._show_update_bar(m)
        if manual:
            UpdateDialog(self, m)
        elif m["version"] != self.settings["skipped_version"]:
            Toast(self, "Nueva versión de Velox", f"La versión {m['version']} está lista para instalar.", kind="info")

    def _show_update_bar(self, m):
        if self.update_bar is not None:
            self.update_bar.destroy()
        bar = tk.Frame(self.root, bg=C["accent_dim"])
        bar.pack(side="top", fill="x", before=self.body)
        tk.Label(bar, text=f"   ↑   Velox {m['version']} está disponible.", bg=C["accent_dim"], fg="#ffffff",
                 font=FONT_B).pack(side="left", pady=px(7))
        tk.Label(bar, text="Tus descargas se conservan al actualizar.", bg=C["accent_dim"], fg="#c9dbff",
                 font=FONT_S).pack(side="left", padx=px(10))
        close = tk.Label(bar, text="✕", bg=C["accent_dim"], fg="#c9dbff", font=FONT, cursor="hand2")
        close.pack(side="right", padx=px(12))
        close.bind("<Button-1>", lambda e: (bar.destroy(), setattr(self, "update_bar", None)))
        ttk.Button(bar, text="Ver y actualizar", style="Accent.TButton",
                   command=lambda: UpdateDialog(self, m)).pack(side="right", pady=px(5))
        self.update_bar = bar

    def quit_app(self):
        """Cierra guardando todo (las descargas activas continuarán al volver a abrir)."""
        if getattr(self, "_quitting", False):
            return
        self._quitting = True
        self.root.withdraw()
        try:
            self.manager.shutdown()
        finally:
            self.server.stop()
            self.root.destroy()


# --------------------------------------------------------------------------- panel de detalles
class DetailPanel(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=C["panel"], height=px(150))
        self.app = app
        self.pack_propagate(False)
        self.task_id = None
        self.empty = tk.Label(self, text="Selecciona una descarga para ver sus detalles", bg=C["panel"],
                              fg=C["gray"], font=FONT)
        self.box = tk.Frame(self, bg=C["panel"])
        top = tk.Frame(self.box, bg=C["panel"])
        top.pack(fill="x")
        self.name = tk.Label(top, bg=C["panel"], fg=C["fg"], font=FONT_H, anchor="w")
        self.name.pack(side="left", fill="x", expand=True)
        self.btn_folder = ttk.Button(top, text="Carpeta", command=lambda: self._act("folder"))
        self.btn_folder.pack(side="right", padx=(6, 0))
        self.btn_open = ttk.Button(top, text="Abrir", command=lambda: self._act("open"))
        self.btn_open.pack(side="right", padx=(6, 0))
        self.btn_toggle = ttk.Button(top, text="Pausar", command=lambda: self._act("toggle"))
        self.btn_toggle.pack(side="right")
        self.url = tk.Label(self.box, bg=C["panel"], fg=C["muted"], font=FONT_S, anchor="w")
        self.url.pack(fill="x", pady=(2, 8))
        self.bar = ttk.Progressbar(self.box, mode="determinate", maximum=100)
        self.bar.pack(fill="x")
        self.seg = SegmentBar(self.box, height=8)
        self.seg.pack(fill="x", pady=(4, 8))
        grid = tk.Frame(self.box, bg=C["panel"])
        grid.pack(fill="x")
        self.vals = {}
        for i, (k, lbl) in enumerate((("done", "Descargado"), ("speed", "Velocidad"), ("eta", "Restante"),
                                      ("res", "Reanudable"), ("conn", "Conexiones"), ("dir", "Carpeta"))):
            f = tk.Frame(grid, bg=C["panel"])
            f.pack(side="left", padx=(0, 28), fill="x", expand=(k == "dir"))
            tk.Label(f, text=lbl.upper(), bg=C["panel"], fg=C["gray"], font=("Segoe UI Semibold", 7),
                     anchor="w").pack(fill="x")
            v = tk.Label(f, bg=C["panel"], fg=C["fg"], font=FONT_S, anchor="w")
            v.pack(fill="x")
            self.vals[k] = v
        self.empty.place(relx=0.5, rely=0.5, anchor="center")

    def _act(self, what):
        t = self.app.manager.get(self.task_id) if self.task_id else None
        if not t:
            return
        if what == "open":
            self.app.open_file(t)
        elif what == "folder":
            self.app.open_folder(t)
        elif what == "toggle":
            if t.status in ACTIVE or t.status == "queued":
                self.app.manager.pause(t.id)
            elif t.status in ("paused", "error"):
                self.app.manager.resume(t.id)
            self.app.refresh()

    def show(self, t):
        if t is None:
            if self.task_id is not None:
                self.task_id = None
                self.box.place_forget()
                self.empty.place(relx=0.5, rely=0.5, anchor="center")
            return
        if self.task_id != t.id:
            self.task_id = t.id
            self.empty.place_forget()
            self.box.place(x=px(18), y=px(12), relwidth=1, width=-px(36), relheight=1, height=-px(20))
        self.name.configure(text=t.filename)
        self.url.configure(text=t.url if len(t.url) < 160 else t.url[:157] + "…")
        pct = t.progress()
        self.bar.configure(value=pct or 0,
                           style="Green.Horizontal.TProgressbar" if t.status == "completed" else
                           ("Red.Horizontal.TProgressbar" if t.status == "error" else
                            "Orange.Horizontal.TProgressbar" if t.status == "paused" else "Horizontal.TProgressbar"))
        self.seg.draw(t)
        self.vals["done"].configure(text=f"{human_size(t.downloaded())} de {human_size(t.total_size)}")
        self.vals["speed"].configure(text=human_speed(t.speed) or "—")
        self.vals["eta"].configure(text=human_time(t.eta()) or "—")
        self.vals["res"].configure(text=("Sí" if t.resumable else "No") if t.total_size >= 0 or t.resumable else "—",
                                   fg=C["fg"] if t.resumable or t.status == "completed" else C["yellow"])
        active = sum(1 for s in t.segments_snapshot() if s[3])
        self.vals["conn"].configure(text=f"{active} activas" if t.status in ACTIVE else str(t.connections))
        self.vals["dir"].configure(text=t.save_dir)
        if t.status in ACTIVE or t.status == "queued":
            self.btn_toggle.configure(text="Pausar")
            self.btn_toggle.state(["!disabled"])
        elif t.status in ("paused", "error"):
            self.btn_toggle.configure(text="Reanudar")
            self.btn_toggle.state(["!disabled"])
        else:
            self.btn_toggle.state(["disabled"])
        self.btn_open.state(["!disabled"] if t.status == "completed" else ["disabled"])


# --------------------------------------------------------------------------- diálogos
class Dialog(tk.Toplevel):
    def __init__(self, app, title, modal=True):
        super().__init__(app.root)
        self.app = app
        self.withdraw()
        self.title(title)
        self.configure(bg=C["bg"])
        self.resizable(False, False)
        app._set_icon(self)
        if modal and app.root.winfo_viewable():
            self.transient(app.root)
        self.bind("<Escape>", lambda e: self.destroy())

    def present(self, w=None, h=None, keep_on_top=False):
        center(self, self.app.root if self.app.root.winfo_viewable() else None, w, h)
        self.deiconify()
        dark_titlebar(self)
        bring_to_front(self, keep_on_top=keep_on_top)


def _row(parent, r, label, widget, **grid):
    ttk.Label(parent, text=label, style="Muted.TLabel").grid(row=r, column=0, sticky="w", padx=(0, 14), pady=6)
    widget.grid(row=r, column=1, sticky="we", pady=6, **grid)


class AddDialog(Dialog):
    def __init__(self, app, url="", filename="", referrer="", cookies="", user_agent="", size=0,
                 from_browser=False):
        super().__init__(app, "Nueva descarga", modal=not from_browser)
        self.referrer, self.cookies, self.user_agent = referrer, cookies, user_agent
        self.size = size or -1
        self.resumable = False
        self.mime = ""
        self._probe_id = 0
        self._probe_ok = False
        self._prog = False
        self._user = {"name": bool(filename), "cat": False, "dir": False}

        frm = ttk.Frame(self, padding=(24, 20, 24, 18))
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="Información del archivo", style="Title.TLabel").grid(row=0, column=0, columnspan=3,
                                                                                    sticky="w")
        sub = "Capturada desde el navegador" if from_browser else "Pega la dirección del archivo a descargar"
        ttk.Label(frm, text=sub, style="Small.TLabel").grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 12))

        self.url_var = tk.StringVar(value=url)
        self.name_var = tk.StringVar(value=filename)
        cat0 = utils.category_for(filename) if filename else "General"
        self.cat_var = tk.StringVar(value=cat0)
        self.dir_var = tk.StringVar(value=app.manager.default_dir(cat0))
        self.conn_var = tk.IntVar(value=app.settings["connections"])

        ue = ttk.Entry(frm, textvariable=self.url_var, width=62)
        _row(frm, 2, "Dirección", ue)
        ttk.Button(frm, text="Comprobar", command=self.probe).grid(row=2, column=2, padx=(8, 0))
        ne = ttk.Entry(frm, textvariable=self.name_var)
        _row(frm, 3, "Nombre", ne, columnspan=2)
        cb = ttk.Combobox(frm, textvariable=self.cat_var, values=CATEGORIES, state="readonly", width=20)
        _row(frm, 4, "Categoría", cb)
        cb.grid(sticky="w")
        de = ttk.Entry(frm, textvariable=self.dir_var)
        _row(frm, 5, "Guardar en", de)
        ttk.Button(frm, text="Examinar…", command=self.browse).grid(row=5, column=2, padx=(8, 0))

        info = tk.Frame(frm, bg=C["panel"], padx=14, pady=10)
        info.grid(row=6, column=0, columnspan=3, sticky="we", pady=(12, 6))
        self.info = {}
        for i, (k, lbl) in enumerate((("size", "Tamaño"), ("res", "Reanudable"), ("free", "Espacio libre"))):
            f = tk.Frame(info, bg=C["panel"])
            f.pack(side="left", padx=(0, 40))
            tk.Label(f, text=lbl.upper(), bg=C["panel"], fg=C["gray"], font=("Segoe UI Semibold", 7)).pack(anchor="w")
            v = tk.Label(f, text="—", bg=C["panel"], fg=C["fg"], font=FONT_B)
            v.pack(anchor="w")
            self.info[k] = v
        cf = tk.Frame(info, bg=C["panel"])
        cf.pack(side="right")
        tk.Label(cf, text="CONEXIONES", bg=C["panel"], fg=C["gray"], font=("Segoe UI Semibold", 7)).pack(anchor="w")
        ttk.Spinbox(cf, from_=1, to=32, textvariable=self.conn_var, width=5).pack(anchor="w")
        self.msg = ttk.Label(frm, text="", style="Small.TLabel")
        self.msg.grid(row=7, column=0, columnspan=3, sticky="w")

        btns = ttk.Frame(frm)
        btns.grid(row=8, column=0, columnspan=3, sticky="e", pady=(14, 0))
        ttk.Button(btns, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        ttk.Button(btns, text="Descargar más tarde", command=lambda: self.submit(later=True)).pack(side="left", padx=4)
        self.go = ttk.Button(btns, text="⬇  Descargar ahora", style="Accent.TButton", command=self.submit)
        self.go.pack(side="left", padx=(4, 0))
        frm.columnconfigure(1, weight=1)

        self.name_var.trace_add("write", lambda *a: self._edited("name"))
        self.dir_var.trace_add("write", lambda *a: self._edited("dir"))
        cb.bind("<<ComboboxSelected>>", lambda e: self._cat_changed(user=True))
        ue.bind("<FocusOut>", lambda e: self.probe(only_if_changed=True))
        self.bind("<Return>", lambda e: self.submit())
        self._last_probe_url = None
        if size:
            self.info["size"].configure(text=human_size(size))
        self._update_free()
        self.present(keep_on_top=from_browser)
        (ne if url else ue).focus_set()
        if url:
            self.probe()

    def _set(self, var, value):
        self._prog = True
        try:
            var.set(value)
        finally:
            self._prog = False

    def _edited(self, what):
        if not self._prog:
            self._user[what] = True
        if what == "dir":
            self._update_free()

    def _cat_changed(self, user=False):
        if user:
            self._user["cat"] = True
        if not self._user["dir"]:
            self._set(self.dir_var, self.app.manager.default_dir(self.cat_var.get()))
            self._update_free()

    def _update_free(self):
        d = self.dir_var.get().strip()
        while d and not os.path.isdir(d):
            parent = os.path.dirname(d)
            if parent == d:
                break
            d = parent
        try:
            free = shutil.disk_usage(d).free
            self.info["free"].configure(text=human_size(free),
                                        fg=C["red"] if 0 < self.size > free else C["fg"])
        except (OSError, ValueError):
            self.info["free"].configure(text="—")

    def browse(self):
        d = filedialog.askdirectory(parent=self, initialdir=self.dir_var.get() or None,
                                    title="Elegir carpeta de destino")
        if d:
            self.dir_var.set(os.path.normpath(d))

    def _headers(self):
        h = {"User-Agent": self.user_agent or self.app.settings["user_agent"], "Accept": "*/*",
             "Accept-Encoding": "identity"}
        if self.referrer:
            h["Referer"] = self.referrer
        if self.cookies:
            h["Cookie"] = self.cookies
        return h

    def probe(self, only_if_changed=False):
        url = self.url_var.get().strip()
        if only_if_changed and url == self._last_probe_url:
            return
        self._last_probe_url = url
        if not utils.is_http_url(url):
            if url:
                self.msg.configure(text="La dirección debe empezar por http:// o https://", foreground=C["red"])
            return
        self._probe_id += 1
        self._probe_ok = False
        pid = self._probe_id
        self.info["size"].configure(text="Consultando…")
        self.info["res"].configure(text="…", fg=C["fg"])
        self.msg.configure(text="Conectando con el servidor…", foreground=C["muted"])
        headers = self._headers()

        def work():
            res, err = None, None
            try:
                res = probe(url, headers, timeout=15)
            except Exception as e:
                err = friendly_error(e)
            self.app.call(lambda: self._probe_done(pid, res, err))

        threading.Thread(target=work, daemon=True).start()

    def _probe_done(self, pid, res, err):
        if pid != self._probe_id or not self.winfo_exists():
            return
        if err:
            self.info["size"].configure(text="Desconocido")
            self.info["res"].configure(text="—")
            self.msg.configure(text=f"No se pudo consultar el archivo: {err}. Puedes intentar descargarlo igualmente.",
                               foreground=C["yellow"])
            if not self._user["name"] and not self.name_var.get():
                self._set(self.name_var, utils.filename_from_url(self.url_var.get().strip()))
            return
        self._probe_ok = True
        self.size = res.size
        self.resumable = res.resumable
        self.mime = res.mime
        self.info["size"].configure(text=human_size(res.size))
        self.info["res"].configure(text="Sí" if res.resumable else "No",
                                   fg=C["green"] if res.resumable else C["yellow"])
        if not self._user["name"]:
            self._set(self.name_var, res.filename)
        if not self._user["cat"]:
            self._set(self.cat_var, utils.category_for(self.name_var.get()))
            self._cat_changed()
        self._update_free()
        self.msg.configure(text="" if res.resumable else
                           "Este servidor no permite reanudar: si se corta, la descarga empezará de nuevo.",
                           foreground=C["yellow"])

    def submit(self, later=False):
        url = self.url_var.get().strip()
        if not utils.is_http_url(url):
            messagebox.showerror("Dirección no válida", "Escribe una dirección que empiece por http:// o https://",
                                 parent=self)
            return
        name = utils.sanitize_filename(self.name_var.get().strip() or utils.filename_from_url(url))
        folder = os.path.normpath(os.path.expandvars(self.dir_var.get().strip() or
                                                     self.app.manager.default_dir(self.cat_var.get())))
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            messagebox.showerror("Carpeta no válida", f"No se puede usar la carpeta:\n{e}", parent=self)
            return
        try:
            conns = max(1, min(32, int(self.conn_var.get())))
        except (tk.TclError, ValueError):
            conns = self.app.settings["connections"]
        dups = [t for t in self.app.manager.find_by_url(url) if t.status != "completed"]
        if dups and not messagebox.askyesno("Descarga repetida",
                                            f"Ya existe una descarga sin terminar con esta dirección:\n"
                                            f"«{dups[0].filename}».\n\n¿Añadirla de todos modos?", parent=self):
            return
        t = self.app.manager.add(url, filename=name, save_dir=folder, category=self.cat_var.get(),
                                 referrer=self.referrer, cookies=self.cookies, user_agent=self.user_agent,
                                 connections=conns, start=not later, size=self.size, resumable=self.resumable,
                                 mime=self.mime, name_locked=self._user["name"] or (self._probe_ok and self._last_probe_url == url))
        self.destroy()
        self.app.refresh(force=True)
        try:
            self.app.tree.selection_set(t.id)
            self.app.tree.see(t.id)
        except tk.TclError:
            pass


class UrlDialog(Dialog):
    def __init__(self, app, task):
        super().__init__(app, "Actualizar dirección de descarga")
        self.task = task
        frm = ttk.Frame(self, padding=22)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="Actualizar dirección", style="Title.TLabel").pack(anchor="w")
        ttk.Label(frm, text="Si el enlace caducó, copia uno nuevo del mismo archivo desde la web y pégalo aquí.\n"
                            "Lo ya descargado se conserva si el archivo es el mismo.",
                  style="Small.TLabel", justify="left").pack(anchor="w", pady=(2, 12))
        ttk.Label(frm, text=task.filename, style="H.TLabel").pack(anchor="w")
        self.var = tk.StringVar(value=task.url)
        e = ttk.Entry(frm, textvariable=self.var, width=72)
        e.pack(fill="x", pady=(6, 14))
        b = ttk.Frame(frm)
        b.pack(anchor="e")
        ttk.Button(b, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        ttk.Button(b, text="Guardar y reanudar", style="Accent.TButton", command=self.ok).pack(side="left")
        self.bind("<Return>", lambda ev: self.ok())
        self.present()
        e.focus_set()
        e.select_range(0, "end")

    def ok(self):
        url = self.var.get().strip()
        if not utils.is_http_url(url):
            messagebox.showerror("Dirección no válida", "La dirección debe empezar por http:// o https://", parent=self)
            return
        self.app.manager.update_url(self.task.id, url)
        self.destroy()


class RemoveDialog(Dialog):
    def __init__(self, app, tasks):
        super().__init__(app, "Eliminar descargas")
        self.tasks = tasks
        frm = ttk.Frame(self, padding=22)
        frm.pack(fill="both", expand=True)
        n = len(tasks)
        ttk.Label(frm, text=f"¿Eliminar {n} descarga{'s' if n > 1 else ''}?", style="Title.TLabel").pack(anchor="w")
        names = "\n".join("•  " + t.filename for t in tasks[:6]) + (f"\n…y {n - 6} más" if n > 6 else "")
        ttk.Label(frm, text=names, style="Muted.TLabel", justify="left").pack(anchor="w", pady=(8, 10))
        ttk.Label(frm, text="Los archivos temporales de descargas sin terminar se borran.",
                  style="Small.TLabel").pack(anchor="w")
        self.delete_files = tk.BooleanVar(value=False)
        if any(t.status == "completed" for t in tasks):
            ttk.Checkbutton(frm, text="Borrar también los archivos completados del disco",
                            variable=self.delete_files).pack(anchor="w", pady=(10, 0))
        b = ttk.Frame(frm)
        b.pack(anchor="e", pady=(18, 0))
        ttk.Button(b, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        ttk.Button(b, text="Eliminar", style="Accent.TButton", command=self.ok).pack(side="left")
        self.present()

    def ok(self):
        for t in self.tasks:
            self.app.manager.remove(t.id, delete_file=self.delete_files.get())
            w = self.app.progress_windows.pop(t.id, None)
            if w and w.winfo_exists():
                w.destroy()
        self.destroy()
        self.app.refresh(force=True)


class OptionsDialog(Dialog):
    def __init__(self, app, tab=0):
        super().__init__(app, "Opciones")
        s = app.settings.all()
        self.v = {}
        frm = ttk.Frame(self, padding=(20, 18, 20, 16))
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="Opciones", style="Title.TLabel").pack(anchor="w", pady=(0, 10))
        nb = ttk.Notebook(frm)
        nb.pack(fill="both", expand=True)

        def page(title):
            p = ttk.Frame(nb, padding=18)
            nb.add(p, text=title)
            p.columnconfigure(1, weight=1)
            return p

        def var(key, kind=tk.StringVar):
            self.v[key] = kind(value=s[key])
            return self.v[key]

        # General
        g = page("General")
        dir_e = ttk.Entry(g, textvariable=var("base_dir"), width=52)
        _row(g, 0, "Carpeta de descargas", dir_e)
        ttk.Button(g, text="Examinar…", command=self._browse).grid(row=0, column=2, padx=(8, 0))
        r = 1
        for key, text in (("use_category_folders", "Guardar cada categoría en su propia subcarpeta (Videos, Programas, Juegos…)"),
                          ("notify_on_complete", "Mostrar aviso al terminar una descarga"),
                          ("sound_on_complete", "Reproducir un sonido al terminar"),
                          ("clipboard_monitor", "Detectar enlaces de descarga copiados al portapapeles"),
                          ("start_with_windows", "Iniciar con Windows (minimizado)"),
                          ("check_updates", "Buscar versiones nuevas de Velox automáticamente")):
            ttk.Checkbutton(g, text=text, variable=var(key, tk.BooleanVar)).grid(row=r, column=0, columnspan=3,
                                                                                 sticky="w", pady=5)
            r += 1
        upd = ttk.Frame(g)
        upd.grid(row=r, column=0, columnspan=3, sticky="w", pady=(14, 0))
        ttk.Label(upd, text=f"Versión instalada: {utils.VERSION}", style="Muted.TLabel").pack(side="left")
        ttk.Button(upd, text="Buscar actualizaciones", command=lambda: app.check_updates(manual=True, parent=self)
                   ).pack(side="left", padx=(14, 0))

        # Conexión
        c = page("Conexión")

        def spin(p, r, label, key, lo, hi, hint=""):
            ttk.Label(p, text=label, style="Muted.TLabel").grid(row=r, column=0, sticky="w", padx=(0, 14), pady=7)
            ttk.Spinbox(p, from_=lo, to=hi, textvariable=var(key, tk.IntVar), width=8).grid(row=r, column=1, sticky="w")
            if hint:
                ttk.Label(p, text=hint, style="Small.TLabel").grid(row=r, column=2, sticky="w", padx=(10, 0))

        spin(c, 0, "Conexiones por descarga", "connections", 1, 32, "8 es lo recomendable; más no siempre es mejor")
        spin(c, 1, "Descargas simultáneas", "max_concurrent", 1, 20, "las demás esperan en cola")
        spin(c, 2, "Límite de velocidad (KB/s)", "speed_limit_kbps", 0, 10_000_000, "0 = sin límite")
        spin(c, 3, "Reintentos por error", "max_retries", 0, 1000, "0 = reintentar siempre (recomendado)")
        spin(c, 4, "Tiempo de espera (s)", "timeout", 5, 300)
        ua = ttk.Entry(c, textvariable=var("user_agent"), width=60)
        _row(c, 5, "User-Agent", ua, columnspan=2)

        # Navegador
        b = page("Navegador")
        ttk.Checkbutton(b, text="Capturar las descargas del navegador automáticamente",
                        variable=var("browser_capture", tk.BooleanVar)).grid(row=0, column=0, columnspan=3, sticky="w", pady=5)
        ttk.Checkbutton(b, text="Mostrar la ventana «Información del archivo» antes de descargar",
                        variable=var("show_dialog_on_capture", tk.BooleanVar)).grid(row=1, column=0, columnspan=3,
                                                                                    sticky="w", pady=5)
        ttk.Checkbutton(b, text="Capturar cualquier tipo de archivo",
                        variable=var("capture_all", tk.BooleanVar)).grid(row=2, column=0, columnspan=3, sticky="w", pady=5)
        ext = ttk.Entry(b, textvariable=var("capture_extensions"), width=60)
        _row(b, 3, "Si no, solo estos tipos", ext, columnspan=2)
        spin(b, 4, "Ignorar archivos menores de (KB)", "min_capture_kb", 0, 1_000_000)
        ok = app.server_ok
        st = tk.Label(b, text=("●  Servidor de integración activo en el puerto %d" % app.server.port) if ok else
                      "●  El puerto %d está ocupado por otro programa" % app.server.port,
                      bg=C["bg"], fg=C["green"] if ok else C["red"], font=FONT_S)
        st.grid(row=5, column=0, columnspan=3, sticky="w", pady=(14, 4))
        names = [br.NAMES.get(x, x) for x in app.server.connected_browsers()]
        ttk.Label(b, text=("Extensión conectada en: " + ", ".join(names)) if names else
                  "La extensión todavía no está conectada en ningún navegador.",
                  style="Small.TLabel", justify="left").grid(row=6, column=0, columnspan=3, sticky="w")
        bb = ttk.Frame(b)
        bb.grid(row=7, column=0, columnspan=3, sticky="w", pady=(10, 0))
        ttk.Button(bb, text="Conectar un navegador…", style="Accent.TButton",
                   command=lambda: BrowserConnectDialog(app)).pack(side="left")
        ttk.Button(bb, text="Abrir carpeta de la extensión", command=self._open_ext).pack(side="left", padx=(8, 0))
        nb.select(tab)

        btns = ttk.Frame(frm)
        btns.pack(anchor="e", pady=(14, 0))
        ttk.Button(btns, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        ttk.Button(btns, text="Guardar", style="Accent.TButton", command=self.save).pack(side="left")
        self.present()

    def _browse(self):
        d = filedialog.askdirectory(parent=self, initialdir=self.v["base_dir"].get() or None)
        if d:
            self.v["base_dir"].set(os.path.normpath(d))

    def _open_ext(self):
        p = utils.extension_dir()
        if p:
            utils.open_path(p)

    def save(self):
        vals = {}
        try:
            for k, var in self.v.items():
                vals[k] = var.get()
        except tk.TclError:
            messagebox.showerror("Opciones", "Revisa los valores numéricos.", parent=self)
            return
        vals["connections"] = max(1, min(32, vals["connections"]))
        vals["max_concurrent"] = max(1, min(20, vals["max_concurrent"]))
        vals["speed_limit_kbps"] = max(0, vals["speed_limit_kbps"])
        vals["max_retries"] = max(0, vals["max_retries"])
        vals["timeout"] = max(5, min(300, vals["timeout"]))
        vals["min_capture_kb"] = max(0, vals["min_capture_kb"])
        vals["base_dir"] = os.path.normpath(vals["base_dir"].strip() or utils.downloads_dir())
        vals["user_agent"] = vals["user_agent"].strip() or self.app.settings["user_agent"]
        if vals["start_with_windows"] != self.app.settings["start_with_windows"]:
            try:
                utils.set_run_at_startup(vals["start_with_windows"])
            except OSError as e:
                messagebox.showwarning("Opciones", f"No se pudo configurar el inicio con Windows:\n{e}", parent=self)
                vals["start_with_windows"] = False
        self.app.settings.update(**vals)
        self.app.manager.apply_settings()
        self.destroy()


# --------------------------------------------------------------------------- ventana de progreso
class ProgressWindow(Dialog):
    def __init__(self, app, tid):
        super().__init__(app, "Progreso de la descarga", modal=False)
        self.tid = tid
        self.resizable(True, False)
        frm = ttk.Frame(self, padding=(22, 18))
        frm.pack(fill="both", expand=True)
        self.name = ttk.Label(frm, style="H.TLabel")
        self.name.pack(anchor="w")
        self.url = ttk.Label(frm, style="Small.TLabel", wraplength=px(620))
        self.url.pack(anchor="w", pady=(2, 12))
        grid = tk.Frame(frm, bg=C["panel"], padx=16, pady=12)
        grid.pack(fill="x")
        self.vals = {}
        items = (("status", "Estado"), ("size", "Tamaño"), ("done", "Descargado"), ("speed", "Velocidad"),
                 ("eta", "Tiempo restante"), ("res", "Reanudable"), ("dir", "Guardar en"))
        for i, (k, lbl) in enumerate(items):
            tk.Label(grid, text=lbl, bg=C["panel"], fg=C["muted"], font=FONT_S, anchor="w").grid(row=i, column=0,
                                                                                                sticky="w", pady=2)
            v = tk.Label(grid, bg=C["panel"], fg=C["fg"], font=FONT_S, anchor="w")
            v.grid(row=i, column=1, sticky="w", padx=(16, 0), pady=2)
            self.vals[k] = v
        self.bar = ttk.Progressbar(frm, mode="determinate", maximum=100)
        self.bar.pack(fill="x", pady=(14, 4))
        self.seg = SegmentBar(frm, height=14, bg=C["bg"])
        self.seg.pack(fill="x")
        ttk.Label(frm, text="Conexiones", style="Small.TLabel").pack(anchor="w", pady=(12, 4))
        self.conns = ttk.Treeview(frm, columns=("n", "range", "done", "state"), show="headings", height=8,
                                  style="Small.Treeview")
        for k, t, w in (("n", "N.º", 50), ("range", "Rango", 230), ("done", "Descargado", 130), ("state", "Estado", 160)):
            self.conns.heading(k, text=t)
            self.conns.column(k, width=px(w), anchor="w")
        self.conns.pack(fill="x")
        ttk.Label(frm, text="Registro", style="Small.TLabel").pack(anchor="w", pady=(12, 4))
        self.log = tk.Text(frm, height=5, bg=C["panel"], fg=C["muted"], relief="flat", font=("Consolas", 9),
                           wrap="none", bd=0, padx=8, pady=6)
        self.log.pack(fill="x")
        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(14, 0))
        self.toggle = ttk.Button(btns, text="Pausar", command=self._toggle)
        self.toggle.pack(side="left")
        ttk.Button(btns, text="Mostrar en la carpeta", command=self._folder).pack(side="left", padx=6)
        ttk.Button(btns, text="Cerrar", command=self.destroy).pack(side="right")
        self._log_len = -1
        self.bind("<Destroy>", lambda e: e.widget is self and app.progress_windows.pop(tid, None))
        self.present()
        self.refresh()

    def _task(self):
        return self.app.manager.get(self.tid)

    def _toggle(self):
        t = self._task()
        if not t:
            return
        if t.status in ACTIVE or t.status == "queued":
            self.app.manager.pause(t.id)
        elif t.status in ("paused", "error"):
            self.app.manager.resume(t.id)

    def _folder(self):
        t = self._task()
        if t:
            self.app.open_folder(t)

    def refresh(self):
        if not self.winfo_exists():
            return
        t = self._task()
        if not t:
            self.destroy()
            return
        pct = t.progress()
        self.title(f"{int(pct)}% · {t.filename}" if pct is not None else t.filename)
        self.name.configure(text=t.filename)
        self.url.configure(text=t.url)
        status = STATUS_TEXT.get(t.status, t.status)
        if t.status == "error":
            status += ": " + t.error
        elif t.status == "waiting":
            status += " (" + t.last_error + ")"
        self.vals["status"].configure(text=status, fg=C["red"] if t.status == "error" else
                                      (C["yellow"] if t.status == "waiting" else C["fg"]))
        self.vals["size"].configure(text=human_size(t.total_size))
        self.vals["done"].configure(text=f"{human_size(t.downloaded())}" + (f"  ({pct:.1f} %)".replace(".", ",")
                                                                             if pct is not None else ""))
        self.vals["speed"].configure(text=human_speed(t.speed) or "—")
        self.vals["eta"].configure(text=human_time(t.eta()) or "—")
        self.vals["res"].configure(text="Sí" if t.resumable else "No")
        self.vals["dir"].configure(text=t.save_dir)
        self.bar.configure(value=pct or 0, style="Green.Horizontal.TProgressbar" if t.status == "completed"
                           else "Horizontal.TProgressbar")
        self.seg.draw(t)
        segs = t.segments_snapshot()
        rows = self.conns.get_children()
        if len(rows) != len(segs):
            self.conns.delete(*rows)
            rows = [self.conns.insert("", "end") for _ in segs]
        for i, (iid, (start, end, dl, active)) in enumerate(zip(rows, segs)):
            size = end - start + 1 if end >= 0 else -1
            st = "Recibiendo datos" if active and t.status == "downloading" else \
                ("Completado" if size >= 0 and dl >= size else ("Reintentando" if active else "En espera"))
            self.conns.item(iid, values=(i + 1, f"{human_size(start)} – {human_size(end) if end >= 0 else '?'}",
                                         human_size(dl), st))
        if len(t.log) != self._log_len:
            self._log_len = len(t.log)
            self.log.configure(state="normal")
            self.log.delete("1.0", "end")
            self.log.insert("end", "\n".join(list(t.log)[-40:]))
            self.log.see("end")
            self.log.configure(state="disabled")
        if t.status in ACTIVE or t.status == "queued":
            self.toggle.configure(text="Pausar")
            self.toggle.state(["!disabled"])
        elif t.status in ("paused", "error"):
            self.toggle.configure(text="Reanudar")
            self.toggle.state(["!disabled"])
        else:
            self.toggle.state(["disabled"])


# --------------------------------------------------------------------------- notificación
class UpdateDialog(Dialog):
    """Novedades de la versión nueva, descarga verificada e instalación."""

    def __init__(self, app, m):
        super().__init__(app, "Actualización disponible")
        self.m = m
        self._cancel = False
        frm = ttk.Frame(self, padding=(px(24), px(20), px(24), px(18)))
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=f"Velox {m['version']} está disponible", style="Title.TLabel").pack(anchor="w")
        size = human_size(int(m.get("size") or 0))
        ttk.Label(frm, text=f"Tienes la versión {utils.VERSION}  ·  Descarga: {size}", style="Muted.TLabel").pack(
            anchor="w", pady=(2, 12))
        ttk.Label(frm, text="Novedades", style="H.TLabel").pack(anchor="w")
        notes = tk.Text(frm, height=9, width=64, bg=C["panel"], fg=C["fg"], relief="flat", wrap="word",
                        font=FONT, padx=12, pady=10, highlightthickness=0)
        notes.insert("1.0", (m.get("notes") or "Mejoras y correcciones.").strip())
        notes.configure(state="disabled")
        notes.pack(fill="both", expand=True, pady=(6, 12))
        self.bar = ttk.Progressbar(frm, mode="determinate", maximum=1000)
        self.msg = ttk.Label(frm, text="Tus descargas se guardan y continúan solas después de actualizar.",
                             style="Small.TLabel")
        self.msg.pack(anchor="w")
        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(14, 0))
        self.b_skip = ttk.Button(btns, text="Omitir esta versión", command=self.skip)
        self.b_skip.pack(side="left")
        self.b_go = ttk.Button(btns, text="Actualizar ahora", style="Accent.TButton", command=self.go)
        self.b_go.pack(side="right")
        self.b_later = ttk.Button(btns, text="Más tarde", command=self.later)
        self.b_later.pack(side="right", padx=(0, 8))
        if not updater.is_installed_copy():
            self.b_go.configure(text="Abrir página de descargas", command=self.open_page)
            self.msg.configure(text="Esta copia de Velox no está instalada: descarga el instalador nuevo desde GitHub.")
        self.protocol("WM_DELETE_WINDOW", self.later)
        self.present()

    def open_page(self):
        import webbrowser
        webbrowser.open(updater.RELEASES_PAGE)
        self.destroy()

    def skip(self):
        self.app.settings.update(skipped_version=str(self.m["version"]))
        if self.app.update_bar is not None:
            self.app.update_bar.destroy()
            self.app.update_bar = None
        self.destroy()

    def later(self):
        self._cancel = True
        self.destroy()

    def go(self):
        for b in (self.b_go, self.b_skip):
            b.state(["disabled"])
        self.b_later.configure(text="Cancelar")
        self.bar.pack(fill="x", pady=(0, 6), before=self.msg)
        self.msg.configure(text="Descargando la actualización…")

        def prog(done, total):
            def upd():
                if self.winfo_exists():
                    self.bar["value"] = int(1000 * done / total) if total else 0
                    self.msg.configure(text=f"Descargando la actualización…  {human_size(done)} de {human_size(total)}")
            self.app.call(upd)

        def work():
            try:
                path = updater.download(self.m, prog, cancelled=lambda: self._cancel)
            except InterruptedError:
                return
            except Exception as e:
                self.app.call(lambda: self.failed(e))
                return
            self.app.call(lambda: self.install(path))
        threading.Thread(target=work, daemon=True, name="update-download").start()

    def failed(self, e):
        if not self.winfo_exists():
            return
        self.msg.configure(text=f"No se pudo descargar: {e}")
        self.b_go.state(["!disabled"])
        self.b_go.configure(text="Reintentar")
        self.b_later.configure(text="Cerrar")

    def install(self, path):
        if self._cancel:
            return
        self.msg.configure(text="Verificada. Instalando… Velox se cerrará y volverá a abrirse solo.")
        self.update_idletasks()
        try:
            updater.run_installer(path)
        except Exception as e:
            self.failed(e)
            return
        self.after(400, self.app.quit_app)


class BrowserConnectDialog(Dialog):
    """Conecta la extensión en los navegadores instalados (abre su página y guía los 3 pasos)."""

    def __init__(self, app):
        super().__init__(app, "Conectar navegadores")
        frm = ttk.Frame(self, padding=(px(24), px(20), px(24), px(18)))
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="Conecta tus navegadores", style="Title.TLabel").pack(anchor="w")
        ttk.Label(frm, text="Así, al hacer clic en una descarga, se abre Velox en vez del navegador.",
                  style="Muted.TLabel").pack(anchor="w", pady=(2, 14))
        self.ext = utils.extension_dir() or ""
        self.rows = {}
        lst = tk.Frame(frm, bg=C["panel"], padx=14, pady=8)
        lst.pack(fill="x")
        found = br.detect()
        if not found:
            ttk.Label(lst, text="No se encontró Chrome, Edge, Brave, Opera ni Vivaldi.", style="Panel.TLabel").pack(
                anchor="w", pady=6)
        for b in found:
            r = tk.Frame(lst, bg=C["panel"])
            r.pack(fill="x", pady=4)
            tk.Label(r, text=b.name, bg=C["panel"], fg=C["fg"], font=FONT_B, width=16, anchor="w").pack(side="left")
            st = tk.Label(r, bg=C["panel"], font=FONT_S)
            st.pack(side="left", padx=10)
            ttk.Button(r, text="Conectar", command=lambda b=b: self.connect(b)).pack(side="right")
            self.rows[b.id] = st
        self.guide = ttk.Label(frm, text="", justify="left")
        self.guide.pack(anchor="w", pady=(14, 0))
        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(16, 0))
        ttk.Button(btns, text="Abrir carpeta de la extensión",
                   command=lambda: self.ext and utils.open_path(self.ext)).pack(side="left")
        ttk.Button(btns, text="Cerrar", command=self.destroy).pack(side="right")
        self._tick()
        self.present()

    def connect(self, b):
        self.clipboard_clear()
        self.clipboard_append(self.ext)
        try:
            b.open_extensions_page()
        except Exception as e:
            messagebox.showerror(b.name, f"No se pudo abrir {b.name}: {e}", parent=self)
        self.guide.configure(text=f"En {b.name}:\n"
                                  f"   1.  Activa «Modo de desarrollador» ({b.devmode_where}).\n"
                                  "   2.  Pulsa «Cargar descomprimida» (o «Cargar extensión sin empaquetar»).\n"
                                  "   3.  Pega la ruta con Ctrl+V (ya está copiada) y pulsa «Seleccionar carpeta».\n\n"
                                  f"Ruta: {self.ext}")

    def _tick(self):
        if not self.winfo_exists():
            return
        on = set(self.app.server.connected_browsers())
        for bid, st in self.rows.items():
            st.configure(text="●  Conectado" if bid in on else "●  Sin conectar",
                         fg=C["green"] if bid in on else C["muted"])
        self.after(700, self._tick)


class Toast(tk.Toplevel):
    def __init__(self, app, title, body, task=None, kind="ok"):
        super().__init__(app.root)
        self.W = px(360)
        self.app = app
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=C["border"])
        color = {"ok": C["green"], "error": C["red"], "info": C["accent"]}[kind]
        inner = tk.Frame(self, bg=C["panel2"])
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        tk.Frame(inner, bg=color, width=4).pack(side="left", fill="y")
        box = tk.Frame(inner, bg=C["panel2"], padx=14, pady=12)
        box.pack(side="left", fill="both", expand=True)
        top = tk.Frame(box, bg=C["panel2"])
        top.pack(fill="x")
        tk.Label(top, text=title, bg=C["panel2"], fg=C["fg"], font=FONT_B).pack(side="left")
        x = tk.Label(top, text="✕", bg=C["panel2"], fg=C["muted"], font=FONT_S, cursor="hand2")
        x.pack(side="right")
        x.bind("<Button-1>", lambda e: self.close())
        tk.Label(box, text=body, bg=C["panel2"], fg=C["muted"], font=FONT_S, justify="left", anchor="w",
                 wraplength=self.W - 50).pack(fill="x", pady=(4, 0))
        if task is not None:
            b = tk.Frame(box, bg=C["panel2"])
            b.pack(fill="x", pady=(10, 0))
            ttk.Button(b, text="Abrir", style="Accent.TButton",
                       command=lambda: (app.open_file(task), self.close())).pack(side="left")
            ttk.Button(b, text="Abrir carpeta", command=lambda: (app.open_folder(task), self.close())).pack(side="left", padx=6)
        app.toasts.append(self)
        self._hover = False
        self.bind("<Enter>", lambda e: setattr(self, "_hover", True))
        self.bind("<Leave>", lambda e: setattr(self, "_hover", False))
        self._layout()
        self.after(10000, self._auto_close)

    def _auto_close(self):
        if self._hover:
            self.after(3000, self._auto_close)
        else:
            self.close()

    def close(self):
        if self in self.app.toasts:
            self.app.toasts.remove(self)
        try:
            self.destroy()
        except tk.TclError:
            pass
        for t in self.app.toasts:
            t._layout()

    def _layout(self):
        self.update_idletasks()
        h = self.winfo_reqheight()
        wa = work_area() or (0, 0, self.winfo_screenwidth(), self.winfo_screenheight() - 48)
        idx = self.app.toasts.index(self) if self in self.app.toasts else 0
        y = wa[3] - 16 - h
        for t in self.app.toasts[:idx]:
            y -= t.winfo_reqheight() + 10
        self.geometry(f"{self.W}x{h}+{wa[2] - self.W - 16}+{y}")
