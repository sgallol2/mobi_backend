"""
Credenciales de las agencias (API keys) en un archivo JSON que solo guarda hashes:

{"claves": [{"source_id": "secretaria_aranjuez", "sha256": "<hex>", "nombre": "replay local",
             "activa": true}]}

La clave en claro solo la conoce la agencia (y el gestor de secretos donde se entregue). Una
agencia puede tener varias claves activas para rotarlas sin cortar el envio.
"""

from __future__ import annotations

import hashlib
import json
import secrets

PREFIJO = "mobi_"


def hash_clave(clave: str) -> str:
    return hashlib.sha256(clave.encode("utf-8")).hexdigest()


def nueva_clave() -> tuple[str, str]:
    """Devuelve (clave en claro, sha256)."""
    clave = PREFIJO + secrets.token_urlsafe(32)
    return clave, hash_clave(clave)


class CredencialesJson:
    def __init__(self, texto: str):
        self._por_hash = {c["sha256"].lower(): c["source_id"]
                          for c in json.loads(texto)["claves"] if c.get("activa", True)}

    def fuente_de(self, credencial: str) -> str | None:
        return self._por_hash.get(hash_clave(credencial))
