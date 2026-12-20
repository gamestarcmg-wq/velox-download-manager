"""VeloxHost: «native messaging host» de la extensión.

El navegador lo ejecuta cuando la extensión necesita a Velox y no está abierto. Recibe un
mensaje (4 bytes de longitud + JSON) por la entrada estándar, abre Velox, espera a que su
servidor local responda y contesta {"ok": true}. No hace nada más.
"""
import json
import os
import struct
import subprocess
import sys
import time
import urllib.request

PORT = int(os.environ.get("VELOX_TEST_PORT") or 47320)
DETACHED, NEW_GROUP, NO_WINDOW, BREAKAWAY = 0x8, 0x200, 0x08000000, 0x01000000


def read_message():
    raw = sys.stdin.buffer.read(4)
    if len(raw) < 4:
        return None
    n = struct.unpack("<I", raw)[0]
    if n > 1024 * 1024:
        return None
    return json.loads(sys.stdin.buffer.read(n).decode("utf-8"))


def send_message(obj):
    data = json.dumps(obj).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("<I", len(data)) + data)
    sys.stdout.buffer.flush()


def running():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{PORT}/ping", timeout=1) as r:
            return json.loads(r.read().decode("utf-8")).get("app") == "VeloxDM"
    except Exception:
        return False


def start_velox():
    exe = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "Velox.exe")
    if not os.path.isfile(exe):
        return False
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEI"))
           and k not in ("TCL_LIBRARY", "TK_LIBRARY")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    # Fuera del grupo de procesos del navegador, para que siga abierto cuando el navegador cierre el host.
    for flags in (DETACHED | NEW_GROUP | BREAKAWAY, DETACHED | NEW_GROUP):
        try:
            subprocess.Popen([exe, "--minimized"], cwd=os.path.dirname(exe), env=env, close_fds=True,
                             creationflags=flags, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return True
        except OSError:
            continue
    return False


def main():
    try:
        msg = read_message() or {}
    except Exception:
        msg = {}
    if msg.get("cmd") not in ("launch", "ping"):
        send_message({"ok": False, "error": "orden desconocida"})
        return
    ok = running()
    if not ok and msg.get("cmd") == "launch" and start_velox():
        end = time.time() + 20
        while time.time() < end and not ok:
            time.sleep(0.3)
            ok = running()
    send_message({"ok": ok})


if __name__ == "__main__":
    main()
