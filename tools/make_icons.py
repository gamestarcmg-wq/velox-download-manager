"""Genera los iconos (PNG e ICO) sin dependencias externas."""
import os
import struct
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def png_bytes(w, h, pixels):
    raw = b"".join(b"\x00" + bytes(pixels[y * w * 4:(y + 1) * w * 4]) for y in range(h))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def inside_rounded(x, y, s, r):
    cx = min(max(x, r), s - r)
    cy = min(max(y, r), s - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def inside_arrow(x, y, s):
    # flecha hacia abajo + barra inferior
    u = s / 100.0
    if 40 * u <= x <= 60 * u and 18 * u <= y <= 52 * u:
        return True
    if 52 * u <= y <= 72 * u:
        half = (72 * u - y) * 1.15
        if abs(x - 50 * u) <= half:
            return True
    if 76 * u <= y <= 84 * u and 24 * u <= x <= 76 * u:
        return True
    return False


def render(size, ss=4):
    px = []
    S = size * ss
    for y in range(size):
        for x in range(size):
            acc = [0, 0, 0, 0]
            for sy in range(ss):
                for sx in range(ss):
                    X, Y = x * ss + sx + 0.5, y * ss + sy + 0.5
                    if not inside_rounded(X, Y, S, S * 0.22):
                        continue
                    t = Y / S
                    r, g, b = int(0x4f + (0x24 - 0x4f) * t), int(0x9c + (0x5f - 0x9c) * t), int(0xff + (0xe0 - 0xff) * t)
                    if inside_arrow(X, Y, S):
                        r, g, b = 255, 255, 255
                    acc[0] += r
                    acc[1] += g
                    acc[2] += b
                    acc[3] += 255
            n = ss * ss
            a = acc[3] // n
            if a:
                cov = acc[3] / 255
                px += [int(acc[0] / cov), int(acc[1] / cov), int(acc[2] / cov), a]
            else:
                px += [0, 0, 0, 0]
    return png_bytes(size, size, px)


def main():
    ext_dir = os.path.join(ROOT, "extension", "icons")
    assets = os.path.join(ROOT, "assets")
    os.makedirs(ext_dir, exist_ok=True)
    os.makedirs(assets, exist_ok=True)
    pngs = {}
    for s in (16, 24, 32, 48, 64, 128, 256):
        pngs[s] = render(s)
    # logotipos para el instalador (según el escalado de pantalla)
    for s in (24, 28, 32, 36, 44, 72, 96, 120, 144):
        with open(os.path.join(assets, f"logo{s}.png"), "wb") as f:
            f.write(render(s))
    for s in (16, 32, 48, 128):
        with open(os.path.join(ext_dir, f"icon{s}.png"), "wb") as f:
            f.write(pngs[s])
    with open(os.path.join(assets, "icon.png"), "wb") as f:
        f.write(pngs[64])
    # ICO con imágenes PNG embebidas
    sizes = [16, 24, 32, 48, 64, 256]
    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries, data = b"", b""
    for s in sizes:
        d = pngs[s]
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(d), offset + len(data))
        data += d
    with open(os.path.join(assets, "icon.ico"), "wb") as f:
        f.write(header + entries + data)
    print("Iconos generados")


if __name__ == "__main__":
    main()
