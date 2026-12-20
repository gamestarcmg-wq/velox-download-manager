"""Crea (una sola vez) la llave privada que firma las actualizaciones de Velox.

La llave se guarda FUERA del proyecto, en %USERPROFILE%\\.velox-release\\update_key.pem,
para que nunca se suba a GitHub. Sin ella no se pueden publicar actualizaciones:
haz una copia de seguridad de esa carpeta.

Imprime el número público (n) que va dentro de velox/updater.py.
"""
import os
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

KEY_DIR = os.path.join(os.path.expanduser("~"), ".velox-release")
KEY_PATH = os.path.join(KEY_DIR, "update_key.pem")


def main():
    if os.path.exists(KEY_PATH):
        sys.exit(f"Ya existe una llave en {KEY_PATH}. No la reemplaces: los Velox instalados "
                 "solo aceptan actualizaciones firmadas con ella.")
    os.makedirs(KEY_DIR, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    with open(KEY_PATH, "wb") as f:
        f.write(pem)
    print("Llave creada en", KEY_PATH)
    print("PUBLIC_N =", key.public_key().public_numbers().n)


if __name__ == "__main__":
    main()
