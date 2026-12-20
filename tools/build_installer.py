"""Compila Velox.exe y lo empaqueta en el instalador VeloxSetup-<versión>.exe.

Uso:  python tools/build_installer.py
Resultado: dist/VeloxSetup-<versión>.exe   (y dist/Velox/ con el programa sin instalar)
"""
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from velox import utils  # noqa: E402

BUILD = os.path.join(ROOT, "build")
DIST = os.path.join(ROOT, "dist")
SEP = os.pathsep  # separador de --add-data


def version_file(name, desc, original):
    v = tuple(int(x) for x in utils.VERSION.split(".")) + (0,)
    text = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('0C0A04B0', [
      StringStruct('CompanyName', 'Velox'),
      StringStruct('FileDescription', '{desc}'),
      StringStruct('FileVersion', '{utils.VERSION}'),
      StringStruct('InternalName', '{name}'),
      StringStruct('LegalCopyright', 'Velox'),
      StringStruct('OriginalFilename', '{original}'),
      StringStruct('ProductName', '{utils.APP_NAME}'),
      StringStruct('ProductVersion', '{utils.VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [0x0C0A, 1200])])
  ]
)
"""
    path = os.path.join(BUILD, f"version-{name}.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def excl(*mods):
    out = []
    for m in mods:
        out += ["--exclude-module", m]
    return out


def pyinstaller(*args):
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
           "--workpath", os.path.join(BUILD, "work"), "--specpath", BUILD, "--distpath", DIST, *args]
    print(">", " ".join(cmd[3:]))
    subprocess.run(cmd, cwd=ROOT, check=True)


def main():
    os.makedirs(BUILD, exist_ok=True)
    a = lambda *p: os.path.join(ROOT, *p)  # noqa: E731
    if not os.path.exists(a("assets", "logo28.png")):
        subprocess.run([sys.executable, a("tools", "make_icons.py")], check=True)

    # la extensión lleva la misma versión que el programa
    import json
    mpath = a("extension", "manifest.json")
    with open(mpath, encoding="utf-8") as f:
        man = json.load(f)
    if man.get("version") != utils.VERSION:
        man["version"] = utils.VERSION
        with open(mpath, "w", encoding="utf-8") as f:
            json.dump(man, f, ensure_ascii=False, indent=2)
            f.write("\n")

    print("1/3  Compilando Velox.exe …")
    # El programa no usa Pillow ni numpy (solo el instalador usa Pillow, sin numpy).
    pyinstaller("--windowed", "--name", "Velox", *excl("PIL", "numpy", "cryptography"), "--icon", a("assets", "icon.ico"),
                "--version-file", version_file("Velox", utils.APP_NAME, "Velox.exe"),
                "--add-data", f"{a('assets')}{SEP}assets",
                "--add-data", f"{a('extension')}{SEP}extension",
                a("main.py"))
    app_dir = os.path.join(DIST, "Velox")

    print("     Compilando VeloxHost.exe (abre Velox desde el navegador) …")
    pyinstaller("--onefile", "--console", "--name", "VeloxHost", *excl("tkinter", "PIL", "numpy", "cryptography"),
                "--version-file", version_file("VeloxHost", "Velox: puente con el navegador", "VeloxHost.exe"),
                a("host_main.py"))
    shutil.move(os.path.join(DIST, "VeloxHost.exe"), os.path.join(app_dir, "VeloxHost.exe"))

    print("2/3  Preparando el paquete …")
    payload = os.path.join(BUILD, "payload.zip")
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for base, _dirs, files in os.walk(app_dir):
            for fn in files:
                full = os.path.join(base, fn)
                z.write(full, os.path.relpath(full, app_dir).replace(os.sep, "/"))
        # la extensión también va visible en la carpeta del programa, para cargarla en el navegador
        for base, _dirs, files in os.walk(a("extension")):
            for fn in files:
                full = os.path.join(base, fn)
                z.write(full, "extension/" + os.path.relpath(full, a("extension")).replace(os.sep, "/"))

    print("3/3  Creando el instalador …")
    setup_name = f"VeloxSetup-{utils.VERSION}"
    pyinstaller("--onefile", "--windowed", "--name", setup_name,
                *excl("numpy", "cryptography", "PIL._avif", "PIL._webp", "PIL.ImageCms", "PIL._imagingcms",
                      "PIL.AvifImagePlugin", "PIL.WebPImagePlugin"), "--icon", a("assets", "icon.ico"),
                "--version-file", version_file("VeloxSetup", f"Instalador de {utils.APP_NAME}", setup_name + ".exe"),
                "--add-data", f"{payload}{SEP}.",
                "--add-data", f"{a('assets')}{SEP}assets",
                "--paths", ROOT,
                a("installer", "velox_setup.py"))
    out = os.path.join(DIST, setup_name + ".exe")
    print(f"\nListo: {out}  ({utils.human_size(os.path.getsize(out))})")


if __name__ == "__main__":
    main()
