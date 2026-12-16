"""
Adaptador de entrada: receptor HTTP de telemetria (FastAPI). La documentacion interactiva para las
agencias queda en /docs (OpenAPI en /openapi.json).

  POST /telemetry/v1/positions   cuerpo en el formato registrado para la fuente
  GET  /health                   para el balanceador y Docker
  GET  /metrics                  por fuente: respuestas por codigo y ultima recepcion aceptada
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from ..application.receive import Receptor, Solicitud
from .memory_stores import MetricasMemoria

DESCRIPCION = """
Recepcion de posiciones de vehiculos de las agencias de transporte.

**Autenticacion:** `Authorization: Bearer <api key>` (o `X-API-Key`). La clave identifica a la
agencia; el `source_id` nunca se toma del cuerpo.

**Formato:** el acordado con cada agencia en el registro de fuentes. Hoy: GTFS Realtime
`FeedMessage` (`application/x-protobuf`), JSON de MOBI `mobi_json_v1` (`application/json`) o el
JSON propio de una fuente.

**Entrega:** `202` significa que lo recibido quedo guardado. Ante `429`, `503` o un error de red,
reintente con espera creciente (respetando `Retry-After`) y la misma `Idempotency-Key`: un
reintento de algo ya guardado responde `202` con el mismo `raw_id` y no se duplica.
"""

RESPUESTAS = {
    202: {"description": "Guardado. Cuerpo: raw_id, source_id, received_at (o duplicate=true)"},
    400: {"description": "Cuerpo vacio o Idempotency-Key invalida"},
    401: {"description": "Credencial ausente o invalida"},
    403: {"description": "Fuente inactiva o no habilitada para HTTP"},
    413: {"description": "Cuerpo demasiado grande"},
    415: {"description": "Content-Type no aceptado para la fuente"},
    429: {"description": "Limite de solicitudes superado; reintente despues de Retry-After"},
    503: {"description": "No se pudo guardar; reintente despues de Retry-After"},
}

CUERPO_OPENAPI = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {"schema": {"type": "object"}, "example": {"positions": [{
                "vehicle_id": "6522", "timestamp": "2026-12-16T07:05:00-05:00",
                "lat": 6.285937, "lon": -75.550006, "plate": "EQR887", "speed_mps": 5.0,
                "route_code": "041 I", "trip_ref": "despacho-123",
                "trip_start": "2026-12-16T07:00:00-05:00"}]}},
            "application/x-protobuf": {"schema": {"type": "string", "format": "binary"}},
        },
    },
    "parameters": [
        {"name": "Idempotency-Key", "in": "header", "required": False,
         "schema": {"type": "string", "maxLength": 200},
         "description": "Identificador unico del envio; repetirlo en los reintentos"},
    ],
}


def _credencial(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return request.headers.get("x-api-key") or None


def _remoto(request: Request) -> str | None:
    reenviado = request.headers.get("x-forwarded-for")  # detras del ALB
    if reenviado:
        return reenviado.split(",")[0].strip()
    return request.client.host if request.client else None


async def _leer_limitado(request: Request, maximo: int) -> bytes | None:
    """Lee el cuerpo sin pasar de `maximo` bytes (None si lo supera), aunque no traiga
    Content-Length (transferencia por bloques)."""
    largo = request.headers.get("content-length")
    if largo and largo.isdigit() and int(largo) > maximo:
        return None
    partes, total = [], 0
    async for parte in request.stream():
        total += len(parte)
        if total > maximo:
            return None
        partes.append(parte)
    return b"".join(partes)


def crear_app(receptor: Receptor, metricas: MetricasMemoria) -> FastAPI:
    app = FastAPI(title="MOBI - Receptor de telemetria", version="1.0.0", description=DESCRIPCION)

    @app.post("/telemetry/v1/positions", status_code=202, responses=RESPUESTAS,
              openapi_extra=CUERPO_OPENAPI, summary="Enviar posiciones de vehiculos")
    async def recibir_posiciones(request: Request):
        cuerpo = await _leer_limitado(request, receptor.max_bytes)
        s = Solicitud(
            credencial=_credencial(request),
            content_type=request.headers.get("content-type"),
            cuerpo=cuerpo or b"",
            demasiado_grande=cuerpo is None,  # el caso de uso responde 413 (despues de autenticar)
            idempotency_key=request.headers.get("idempotency-key"),
            replay_run_id=request.headers.get("x-replay-run-id"),
            remoto=_remoto(request),
            user_agent=request.headers.get("user-agent"))
        r = await run_in_threadpool(receptor.recibir, s)  # Kafka bloquea: fuera del bucle
        cabeceras = dict(r.cabeceras)
        if r.reintentar_en:
            cabeceras["Retry-After"] = str(r.reintentar_en)
        if r.estado == 401:
            cabeceras["WWW-Authenticate"] = "Bearer"
        return JSONResponse(r.cuerpo, status_code=r.estado, headers=cabeceras)

    @app.get("/health", summary="Estado del receptor")
    def salud():
        return {"status": "ok", "receiver_id": receptor.receiver_id}

    @app.get("/metrics", summary="Respuestas por fuente")
    def metricas_por_fuente():
        return metricas.resumen()

    return app
