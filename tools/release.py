"""Publica una versión nueva de Velox en GitHub Releases.

    python tools/release.py --notes "Qué cambió en esta versión"

1. Compila el instalador (dist/VeloxSetup-<versión>.exe) con la versión de velox/utils.py.
2. Crea dist/latest.json con su tamaño y SHA-256, firmado con la llave privada
   (%USERPROFILE%\\.velox-release\\update_key.pem, que nunca se sube a GitHub).
3. Crea la «release» v<versión> en GitHub con ambos archivos (necesita `gh` con sesión iniciada).

Los Velox instalados encuentran la versión nueva en latest.json y se actualizan solos.
Opciones: --skip-build (usa el instalador ya compilado), --dry-run (no sube nada),
--base-url URL (solo pruebas: otra dirección de descarga).
"""
import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from velox import updater, utils  # noqa: E402

KEY_PATH = os.path.join(os.path.expanduser("~"), ".velox-release", "update_key.pem")


def sign(manifest):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    with open(KEY_PATH, "rb") as f:
        key = serialization.load_pem_private_key(f.read(), None)
    if key.public_key().public_numbers().n != updater.PUBLIC_N:
        sys.exit("La llave privada no corresponde a la llave pública de velox/updater.py.")
    sig = key.sign(updater.canonical(manifest), padding.PKCS1v15(), hashes.SHA256())
    return base64.urlsafe_b64encode(sig).decode().rstrip("=")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--notes", default="")
    ap.add_argument("--notes-file")
    ap.add_argument("--version", default=utils.VERSION, help="solo pruebas: versión anunciada")
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--base-url")
    args = ap.parse_args()
    if not os.path.exists(KEY_PATH):
        sys.exit(f"Falta la llave de firma ({KEY_PATH}). Créala una sola vez con tools/make_update_key.py.")
    notes = args.notes
    if args.notes_file:
        with open(args.notes_file, encoding="utf-8") as f:
            notes = f.read().strip()
    if not notes:
        sys.exit("Escribe las novedades con --notes \"...\" (se muestran en Velox al ofrecer la actualización).")

    if not args.skip_build:
        subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build_installer.py")], check=True)
    exe_name = f"VeloxSetup-{utils.VERSION}.exe"
    exe = os.path.join(ROOT, "dist", exe_name)
    h = hashlib.sha256()
    with open(exe, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    tag = f"v{args.version}"
    base = args.base_url or f"https://github.com/{updater.REPO}/releases/download/{tag}/"
    m = {"type": updater.MANIFEST_TYPE, "app": utils.APP_SHORT, "version": args.version,
         "url": base + exe_name, "sha256": h.hexdigest(), "size": os.path.getsize(exe),
         "notes": notes, "date": time.strftime("%Y-%m-%d")}
    m["signature"] = sign(m)
    assert updater.verify(m)
    latest = os.path.join(ROOT, "dist", "latest.json")
    with open(latest, "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=2)
    print(f"Firmado: {latest}")
    if args.dry_run:
        return
    subprocess.run(["gh", "release", "create", tag, exe, latest, "--repo", updater.REPO,
                    "--title", f"Velox {args.version}", "--notes", notes], check=True)
    print(f"Publicado: https://github.com/{updater.REPO}/releases/tag/{tag}")


if __name__ == "__main__":
    main()
