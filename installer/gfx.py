"""Gráficos del instalador: todo se dibuja con Pillow (suavizado) al tamaño real de la pantalla.

Tk no tiene esquinas redondeadas, degradados ni transparencias; aquí se generan como imágenes
y se usan en etiquetas y lienzos. Funciona a cualquier escala de Windows (100 %–300 %).
"""
import math
import os
import random
import tkinter as tk

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageTk

FONTS = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts")

# Paleta
BG = "#0f1117"          # fondo del contenido
CARD = "#171a22"        # tarjetas
CARD2 = "#1d212b"
LINE = "#2a2f3b"
FG = "#eef1f7"
MUTED = "#8c95a8"
DIM = "#5d6578"
ACCENT = "#3d8bfd"
ACCENT2 = "#7a5cff"
GREEN = "#2fbf71"
YELLOW = "#f2a93b"
RED = "#f05a5a"

ICON = {"download": 0xE896, "folder": 0xE8B7, "shield": 0xEA18, "bolt": 0xE945, "globe": 0xE774,
        "check": 0xE73E, "power": 0xE7E8, "desktop": 0xE7F4, "pin": 0xE718, "sync": 0xE895,
        "speed": 0xEC4A, "puzzle": 0xEA86, "link": 0xE71B, "refresh": 0xE72C, "copy": 0xE8C8,
        "open": 0xE8A7, "start": 0xE8FC, "hdd": 0xEDA2, "lock": 0xE72E, "info": 0xE946,
        "warn": 0xE7BA, "category": 0xE8FD, "pause": 0xE769}

SS = 3  # sobremuestreo para bordes suaves


class G:
    """Escala actual (se fija al crear la ventana)."""
    S = 1.0


def px(n):
    return int(round(n * G.S))


def rgb(h, a=255):
    if isinstance(h, tuple):
        return h if len(h) == 4 else tuple(h) + (a,)
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))


_font_cache = {}


def font(kind, size_px):
    files = {"regular": ["segoeui.ttf"], "semibold": ["seguisb.ttf", "segoeuib.ttf"],
             "bold": ["segoeuib.ttf"], "light": ["segoeuil.ttf", "segoeui.ttf"],
             "icons": ["SegoeIcons.ttf", "segmdl2.ttf"]}[kind]
    key = (kind, size_px)
    if key not in _font_cache:
        for f in files:
            p = os.path.join(FONTS, f)
            if os.path.exists(p):
                _font_cache[key] = ImageFont.truetype(p, size_px)
                break
        else:
            _font_cache[key] = ImageFont.load_default()
    return _font_cache[key]


def tk_icon_family(root):
    from tkinter import font as tkfont
    fams = set(tkfont.families(root))
    for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
        if f in fams:
            return f
    return "Segoe UI Symbol"


# --------------------------------------------------------------------------- primitivas
def gradient(w, h, c1, c2, horizontal=True):
    """Degradado lineal RGBA."""
    a, b = rgb(c1) if isinstance(c1, str) else c1, rgb(c2) if isinstance(c2, str) else c2
    n = w if horizontal else h
    line = Image.new("RGBA", (n, 1))
    for i in range(n):
        line.putpixel((i, 0), mix(a, b, i / max(1, n - 1)))
    if horizontal:
        return line.resize((w, h), Image.NEAREST)
    return line.transpose(Image.ROTATE_270).resize((w, h), Image.NEAREST).transpose(Image.FLIP_LEFT_RIGHT)


def rounded_mask(w, h, r):
    m = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), r * SS, fill=255)
    return m.resize((w, h), Image.LANCZOS)


def rounded(w, h, r, fill, outline=None, width=1, bg=None):
    """Rectángulo redondeado. fill puede ser un color o una imagen (degradado)."""
    base = Image.new("RGBA", (w, h), rgb(bg) if bg else (0, 0, 0, 0))
    body = fill if isinstance(fill, Image.Image) else Image.new("RGBA", (w, h), rgb(fill))
    if outline:
        ow = max(1, width)
        o = Image.new("RGBA", (w, h), rgb(outline))
        base.paste(o, (0, 0), rounded_mask(w, h, r))
        inner = rounded_mask(w - 2 * ow, h - 2 * ow, max(0, r - ow))
        base.paste(body.crop((ow, ow, w - ow, h - ow)), (ow, ow), inner)
    else:
        base.paste(body, (0, 0), rounded_mask(w, h, r))
    return base


def glyph_image(name, size_px, color=FG):
    f = font("icons", size_px)
    ch = chr(ICON.get(name, name) if isinstance(name, str) else name)
    img = Image.new("RGBA", (size_px * 2, size_px * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bbox = d.textbbox((0, 0), ch, font=f)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    d.text(((img.width - w) / 2 - bbox[0], (img.height - h) / 2 - bbox[1]), ch, font=f, fill=rgb(color))
    return img


def paste_center(dst, src, cx, cy):
    dst.alpha_composite(src, (int(cx - src.width / 2), int(cy - src.height / 2)))


def icon_tile(name, size, c1=ACCENT, c2=ACCENT2, glyph=None, bg=None):
    """Cuadro redondeado con degradado y un icono blanco: para tarjetas y listas."""
    tile = rounded(size, size, int(size * 0.28), gradient(size, size, c1, c2), bg=bg)
    paste_center(tile, glyph_image(name, glyph or int(size * 0.48), "#ffffff"), size / 2, size / 2)
    return tile


def soft_glow(size, color, alpha, blur):
    """Resplandor circular que se desvanece del todo antes del borde de la imagen (sin cortes rectos)."""
    g = Image.new("RGBA", (size, size), rgb(color, 0))
    inset = min(size // 2 - 1, int(blur * 2.6))
    ImageDraw.Draw(g).ellipse((inset, inset, size - 1 - inset, size - 1 - inset), fill=rgb(color, alpha))
    return g.filter(ImageFilter.GaussianBlur(blur))


def logo(size):
    """Logotipo de Velox (cuadro azul con flecha) dibujado a cualquier tamaño."""
    s = size * SS
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    grad = gradient(s, s, "#5aa2ff", "#2a5fe0", horizontal=False)
    m = Image.new("L", (s, s), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, s - 1, s - 1), int(s * 0.24), fill=255)
    img.paste(grad, (0, 0), m)
    d = ImageDraw.Draw(img)
    u = s / 100
    d.rectangle((41 * u, 18 * u, 59 * u, 52 * u), fill="white")
    d.polygon([(24 * u, 49 * u), (76 * u, 49 * u), (50 * u, 74 * u)], fill="white")
    d.rounded_rectangle((24 * u, 79 * u, 76 * u, 86 * u), 3 * u, fill="white")
    # brillo superior
    hl = Image.new("L", (s, s), 0)
    ImageDraw.Draw(hl).ellipse((-30 * u, -70 * u, 130 * u, 40 * u), fill=38)
    white = Image.new("RGBA", (s, s), (255, 255, 255, 255))
    img = Image.composite(white, img, ImageChops.multiply(hl, m))
    return img.resize((size, size), Image.LANCZOS)


def text(draw, xy, s, kind, size_px, fill, anchor="la"):
    draw.text(xy, s, font=font(kind, size_px), fill=rgb(fill), anchor=anchor)


# --------------------------------------------------------------------------- arte de la barra lateral
_side_cache = {}


def sidebar_art(w, h, version, steps, current):
    """Barra lateral completa (fondo, logotipo, nombre y pasos) como una sola imagen."""
    key = (w, h)
    if key not in _side_cache:
        base = gradient(w, h, "#101c40", "#0a0d18", horizontal=False)
        rnd = random.Random(7)
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        for cx, cy, r, col, a in ((0.3, 0.2, 1.1, ACCENT, 115), (1.0, 0.0, 0.9, ACCENT2, 100),
                                  (0.0, 1.0, 1.0, "#13c2c2", 38)):
            d = int(w * r * 2)
            glow = soft_glow(d, col, a, d // 9)
            layer.alpha_composite(glow, (int(w * cx - d / 2), int(h * cy - d / 2)))
        base.alpha_composite(layer)
        # líneas de velocidad
        streaks = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
        sd = ImageDraw.Draw(streaks)
        for _ in range(26):
            x = rnd.uniform(-0.3, 1.0) * w * 2
            y = rnd.uniform(0, 1) * h * 2
            ln = rnd.uniform(0.15, 0.5) * w * 2
            a = rnd.randint(14, 46)
            wd = rnd.choice((1, 1, 2, 3)) * max(1, px(1))
            sd.line((x, y, x + ln, y - ln * 0.36), fill=(140, 180, 255, a), width=wd)
        streaks = streaks.resize((w, h), Image.LANCZOS)
        base.alpha_composite(streaks)
        # puntos sutiles
        dots = ImageDraw.Draw(base)
        step = px(18)
        for yy in range(px(10), h, step):
            for xx in range(px(10), w, step):
                if rnd.random() < 0.5:
                    dots.point((xx, yy), fill=(255, 255, 255, 14))
        # logotipo con resplandor
        ls = px(84)
        cx, cy = w // 2, px(108)
        base.alpha_composite(soft_glow(ls * 3, ACCENT, 150, px(18)), (cx - ls * 3 // 2, cy - ls * 3 // 2))
        lg = logo(ls)
        shadow = Image.new("RGBA", lg.size, (0, 0, 0, 0))
        shadow.putalpha(lg.getchannel("A").point(lambda v: v * 0.5))
        base.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(px(6))), (cx - ls // 2, cy - ls // 2 + px(6)))
        base.alpha_composite(lg, (cx - ls // 2, cy - ls // 2))
        d = ImageDraw.Draw(base)
        text(d, (cx, cy + px(62)), "Velox", "semibold", px(30), "#ffffff", "mt")
        text(d, (cx, cy + px(104)), "DOWNLOAD MANAGER", "semibold", px(10.5), "#9fb3df", "mt")
        # versión en una píldora
        vt = f"Versión {version}"
        tw = d.textlength(vt, font=font("regular", px(11)))
        pw, ph = int(tw + px(22)), px(22)
        pill = rounded(pw, ph, ph // 2, "#1b2747", outline="#2b3d6b")
        base.alpha_composite(pill, (cx - pw // 2, cy + px(128)))
        text(d, (cx, cy + px(128) + ph // 2), vt, "regular", px(11), "#b8c6e8", "mm")
        _side_cache[key] = base
    img = _side_cache[key].copy()
    d = ImageDraw.Draw(img)
    # pasos
    x0, y0, gap = px(44), px(338), px(46)
    r = px(13)
    for i, s in enumerate(steps):
        y = y0 + i * gap
        if i < len(steps) - 1:
            col = rgb(GREEN, 170) if i < current else (255, 255, 255, 34)
            d.line((x0, y + 2 * r + px(5), x0, y + gap - px(5)), fill=col, width=max(1, px(2)))
        circle = Image.new("RGBA", (r * 2 * SS, r * 2 * SS), (0, 0, 0, 0))
        cd = ImageDraw.Draw(circle)
        if i < current:
            cd.ellipse((0, 0, r * 2 * SS - 1, r * 2 * SS - 1), fill=rgb(GREEN))
        elif i == current:
            cd.ellipse((0, 0, r * 2 * SS - 1, r * 2 * SS - 1), fill=rgb(ACCENT))
        else:
            cd.ellipse((0, 0, r * 2 * SS - 1, r * 2 * SS - 1), outline=(255, 255, 255, 70), width=px(1.5) * SS)
        circle = circle.resize((r * 2, r * 2), Image.LANCZOS)
        if i == current:
            img.alpha_composite(soft_glow(r * 6, ACCENT, 150, px(4)), (x0 - r * 3, y - r * 2))
        img.alpha_composite(circle, (x0 - r, y))
        if i < current:
            paste_center(img, glyph_image("check", px(12), "#ffffff"), x0, y + r)
        else:
            text(d, (x0, y + r), str(i + 1), "semibold", px(11.5), "#ffffff" if i == current else "#7d88a3", "mm")
        text(d, (x0 + r + px(14), y + r), s, "semibold" if i == current else "regular", px(13.5),
             "#ffffff" if i == current else ("#c3cbe0" if i < current else "#6f7a95"), "lm")
    return img


# --------------------------------------------------------------------------- widgets
class Img:
    """Guarda referencias a las PhotoImage (si no, Tk las borra)."""

    def __init__(self):
        self.keep = []

    def __call__(self, pil):
        ph = ImageTk.PhotoImage(pil)
        self.keep.append(ph)
        return ph


IMG = Img()


class Button(tk.Label):
    """Botón redondeado con estados (normal, encima, pulsado, deshabilitado)."""

    def __init__(self, parent, text, command=None, kind="primary", width=None, icon=None, bg=BG, font_=None):
        self._cmd = command
        self._enabled = True
        f = font_ or ("Segoe UI Semibold", 10)
        tmp = tk.Label(parent, text=text, font=f)
        tw = tmp.winfo_reqwidth()
        tmp.destroy()
        extra = px(26) if icon else 0
        w = width and px(width) or max(px(104), tw + px(40) + extra)
        h = px(40)
        r = px(9)
        if kind == "primary":
            mk = lambda c1, c2: rounded(w, h, r, gradient(w, h, c1, c2), bg=bg)
            self._imgs = {"normal": mk("#4a93ff", "#7360ff"), "hover": mk("#5c9fff", "#8473ff"),
                          "press": mk("#3a7de8", "#6150e6"), "disabled": rounded(w, h, r, "#252a36", bg=bg)}
            fg, dfg = "#ffffff", "#6a7286"
        elif kind == "ghost":
            self._imgs = {"normal": rounded(w, h, r, bg, outline=LINE, bg=bg),
                          "hover": rounded(w, h, r, "#1a1e27", outline="#3a4152", bg=bg),
                          "press": rounded(w, h, r, "#141720", outline="#3a4152", bg=bg),
                          "disabled": rounded(w, h, r, bg, outline="#1f232c", bg=bg)}
            fg, dfg = "#d6dbe7", "#4d5466"
        else:  # secondary
            self._imgs = {"normal": rounded(w, h, r, "#232835", outline="#2f3545", bg=bg),
                          "hover": rounded(w, h, r, "#2a3040", outline="#3b4357", bg=bg),
                          "press": rounded(w, h, r, "#1e222d", outline="#3b4357", bg=bg),
                          "disabled": rounded(w, h, r, "#1a1d25", outline="#22262f", bg=bg)}
            fg, dfg = "#e6e9f2", "#555c6e"
        if icon:
            for k, im in list(self._imgs.items()):
                im = im.copy()
                paste_center(im, glyph_image(icon, px(15), fg if k != "disabled" else dfg), px(22),
                             h / 2)
                self._imgs[k] = im
        self._ph = {k: IMG(v) for k, v in self._imgs.items()}
        self._fg, self._dfg = fg, dfg
        super().__init__(parent, image=self._ph["normal"], text=text, compound="center", fg=fg, bg=bg,
                         font=f, bd=0, cursor="hand2", padx=0, pady=0)
        if icon:
            self.configure(text="      " + text)
        self.bind("<Enter>", lambda e: self._set("hover"))
        self.bind("<Leave>", lambda e: self._set("normal"))
        self.bind("<ButtonPress-1>", lambda e: self._set("press"))
        self.bind("<ButtonRelease-1>", self._release)

    def _set(self, st):
        if self._enabled:
            self.configure(image=self._ph[st])

    def _release(self, e):
        if not self._enabled:
            return
        inside = 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()
        self._set("hover" if inside else "normal")
        if inside and self._cmd:
            self._cmd()

    def set_enabled(self, on):
        self._enabled = on
        self.configure(image=self._ph["normal" if on else "disabled"], fg=self._fg if on else self._dfg,
                       cursor="hand2" if on else "arrow")

    def set_text(self, t):
        self.configure(text=t)

    def invoke(self):
        if self._enabled and self._cmd:
            self._cmd()


class Toggle(tk.Label):
    """Interruptor moderno (encendido / apagado)."""

    def __init__(self, parent, variable, bg=CARD, command=None):
        w, h = px(44), px(24)
        on = rounded(w, h, h // 2, gradient(w, h, "#4a93ff", "#7360ff"), bg=bg)
        off = rounded(w, h, h // 2, "#2a2f3c", outline="#3a4152", bg=bg)
        k = h - px(6)
        knob = Image.new("RGBA", (k * SS, k * SS), (0, 0, 0, 0))
        ImageDraw.Draw(knob).ellipse((0, 0, k * SS - 1, k * SS - 1), fill=(255, 255, 255, 255))
        knob = knob.resize((k, k), Image.LANCZOS)
        on.alpha_composite(knob, (w - k - px(3), px(3)))
        off_knob = knob.copy()
        off_knob.putalpha(knob.getchannel("A").point(lambda v: int(v * 0.75)))
        off.alpha_composite(off_knob, (px(3), px(3)))
        self._on, self._off = IMG(on), IMG(off)
        self.var = variable
        self._cmd = command
        super().__init__(parent, image=self._on if variable.get() else self._off, bg=bg, bd=0, cursor="hand2")
        self.bind("<Button-1>", self.toggle)
        variable.trace_add("write", lambda *a: self.configure(image=self._on if self.var.get() else self._off))

    def toggle(self, e=None):
        self.var.set(not self.var.get())
        if self._cmd:
            self._cmd()


class Card(tk.Canvas):
    """Tarjeta redondeada; los widgets se colocan dentro con .inner (un Frame del color de la tarjeta)."""

    def __init__(self, parent, width, height, fill=CARD, outline="#22262f", bg=BG, radius=12, pad=16):
        w, h = px(width), px(height)
        super().__init__(parent, width=w, height=h, bg=bg, highlightthickness=0, bd=0)
        self._img = IMG(rounded(w, h, px(radius), fill, outline=outline, bg=bg))
        self.create_image(0, 0, image=self._img, anchor="nw")
        self.inner = tk.Frame(self, bg=fill)
        p = px(pad)
        self.create_window(p, p, window=self.inner, anchor="nw", width=w - 2 * p, height=h - 2 * p)


class Progress(tk.Canvas):
    """Barra de progreso con degradado y un brillo que se desplaza."""

    def __init__(self, parent, width, height=10, bg=BG):
        self.W, self.H = px(width), px(height)
        super().__init__(parent, width=self.W, height=self.H, bg=bg, highlightthickness=0, bd=0)
        self._track = IMG(rounded(self.W, self.H, self.H // 2, "#232733", bg=bg))
        self.create_image(0, 0, image=self._track, anchor="nw")
        self._full = rounded(self.W, self.H, self.H // 2, gradient(self.W, self.H, "#4a93ff", "#8a63ff"))
        sh = Image.new("RGBA", (px(90), self.H), (0, 0, 0, 0))
        for x in range(sh.width):
            a = int(90 * math.sin(math.pi * x / sh.width) ** 2)
            ImageDraw.Draw(sh).line((x, 0, x, self.H), fill=(255, 255, 255, a))
        self._shine = sh
        self._bg = bg
        self.frac = 0.0
        self._phase = 0
        self._item = None
        self._ph = None
        self._anim()

    def set(self, frac):
        self.frac = max(0.0, min(1.0, frac))
        self._draw()

    def _draw(self):
        w = int(self.W * self.frac)
        if w < self.H:
            w = self.H if self.frac > 0 else 0
        if w <= 0:
            if self._item:
                self.delete(self._item)
                self._item = None
            return
        im = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        mask = rounded_mask(w, self.H, self.H // 2)
        im.paste(self._full.crop((0, 0, w, self.H)), (0, 0), mask)
        if self.frac < 1:
            sx = int((self._phase % (w + self._shine.width)) - self._shine.width)
            shine = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
            shine.alpha_composite(self._shine, (max(0, sx), 0), (max(0, -sx), 0))
            shine.putalpha(ImageChops.multiply(shine.getchannel("A"), im.getchannel("A")))
            im.alpha_composite(shine)
        self._ph = ImageTk.PhotoImage(im)
        if self._item:
            self.itemconfigure(self._item, image=self._ph)
        else:
            self._item = self.create_image(0, 0, image=self._ph, anchor="nw")

    def _anim(self):
        if not self.winfo_exists():
            return
        self._phase += px(9)
        if 0 < self.frac < 1:
            self._draw()
        self.after(30, self._anim)


def pill(textv, color, bg=CARD):
    f = font("semibold", px(11))
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    tw = d.textlength(textv, font=f)
    h = px(24)
    w = int(tw + px(30))
    im = rounded(w, h, h // 2, mix(rgb(bg), rgb(color), 0.16), outline=mix(rgb(bg), rgb(color), 0.45), bg=bg)
    dd = ImageDraw.Draw(im)
    r = px(3.5)
    cx, cy = px(12), h / 2
    dd.ellipse((cx - r, cy - r, cx + r, cy + r), fill=rgb(color))
    dd.text((px(20), h / 2), textv, font=f, fill=rgb(color), anchor="lm")
    return im


def success_badge(size, bg=BG):
    im = Image.new("RGBA", (size * 2, size * 2), rgb(bg))
    im.alpha_composite(soft_glow(size * 2, GREEN, 130, size // 7), (0, 0))
    c = Image.new("RGBA", (size * SS, size * SS), (0, 0, 0, 0))
    m = Image.new("L", c.size, 0)
    ImageDraw.Draw(m).ellipse((0, 0, c.width - 1, c.height - 1), fill=255)
    c.paste(gradient(c.width, c.height, "#38d17f", "#1d9f63", horizontal=False), (0, 0), m)
    c = c.resize((size, size), Image.LANCZOS)
    im.alpha_composite(c, (size // 2, size // 2))
    paste_center(im, glyph_image("check", int(size * 0.46), "#ffffff"), size, size)
    return im
