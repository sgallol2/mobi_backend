"""
Adaptador de salida del replay: la agencia simulada envia sus posiciones al receptor HTTP, como
haria una agencia real (Authorization, Idempotency-Key y reintentos con espera creciente).

Cada tick se envia en bloques de hasta `por_envio` registros. La Idempotency-Key de un bloque es
deterministica (corrida, vuelta y registros): si el tick falla a medias y se repite, los bloques
ya guardados responden 202 sin volver a escribirse.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable

from ..application.ports import LoteReplay
from ..application.tick import CONTENT_TYPE_JSON, cuerpo_json
from ..domain.telemetry import TelemetryRecord

NS_ENVIO = uuid.UUID("3a7e1f0c-5b2d-4c8e-9f6a-1d4b7c2e8a95")
REINTENTABLES = {408, 425, 429, 500, 502, 503, 504}
RUTA = "/telemetry/v1/positions"

# (url, cuerpo, cabeceras, timeout) -> (estado, cabeceras de respuesta, cuerpo de respuesta)
Transporte = Callable[[str, bytes, dict, float], tuple[int, dict, bytes]]


class ErrorEnvio(Exception):
    pass


def transporte_urllib(url: str, cuerpo: bytes, cabeceras: dict, timeout: float
                      ) -> tuple[int, dict, bytes]:
    req = urllib.request.Request(url, data=cuerpo, headers=cabeceras, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read()


class SalidaHttp:
    def __init__(self, url_base: str, api_key: str, por_envio: int = 500, max_intentos: int = 5,
                 espera_max_s: float = 30, timeout_s: float = 10,
                 transporte: Transporte = transporte_urllib,
                 dormir: Callable[[float], None] = time.sleep):
        self._url = url_base.rstrip("/") + RUTA
        self._api_key = api_key
        self._por_envio = por_envio
        self._max_intentos = max_intentos
        self._espera_max = espera_max_s
        self._timeout = timeout_s
        self._transporte = transporte
        self._dormir = dormir

    def enviar(self, registros: list[TelemetryRecord], lote: LoteReplay) -> None:
        for i in range(0, len(registros), self._por_envio):
            bloque = registros[i:i + self._por_envio]
            clave = str(uuid.uuid5(NS_ENVIO, "|".join([
                lote.run_id, lote.ancla, bloque[0].source_record_ref, bloque[-1].source_record_ref,
                str(len(bloque))])))
            self._enviar_bloque(cuerpo_json(bloque), clave, lote.run_id)

    def _enviar_bloque(self, cuerpo: bytes, clave: str, run_id: str) -> None:
        cabeceras = {"Authorization": f"Bearer {self._api_key}",
                     "Content-Type": CONTENT_TYPE_JSON, "Idempotency-Key": clave,
                     "X-Replay-Run-Id": run_id, "User-Agent": "mobi-ingestion-replay"}
        espera = 1.0
        for intento in range(1, self._max_intentos + 1):
            try:
                estado, resp_cab, resp = self._transporte(self._url, cuerpo, cabeceras, self._timeout)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                estado, resp_cab, resp = None, {}, str(e).encode()
            if estado == 202:
                return
            if estado is not None and estado not in REINTENTABLES:
                raise ErrorEnvio(f"El receptor rechazo el envio ({estado}): "
                                 f"{resp[:300].decode('utf-8', 'replace')}")
            if intento == self._max_intentos:
                break
            retry_after = {k.lower(): v for k, v in resp_cab.items()}.get("retry-after", "")
            pausa = float(retry_after) if retry_after.isdigit() else espera
            self._dormir(min(pausa, self._espera_max))
            espera = min(espera * 2, self._espera_max)
        raise ErrorEnvio(f"Sin respuesta 202 tras {self._max_intentos} intentos "
                         f"(ultimo: {estado or resp[:200].decode('utf-8', 'replace')})")
