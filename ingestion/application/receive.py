"""
Caso de uso: recibir telemetria que una agencia nos envia por HTTP (receptor HTTP_PUSH).

No interpreta el contenido: autentica, identifica la fuente por la credencial (nunca por el
cuerpo), revisa tamaño, tipo y limite de solicitudes, y escribe lo recibido tal cual en
telemetry.raw. Responde 202 solo despues de que Kafka confirmo la escritura (acks=all); si Kafka
no esta disponible responde 503 y la agencia reintenta. Con Idempotency-Key, un reintento de algo
ya guardado responde 202 con el mismo raw_id sin volver a escribirlo.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .ports import (CodificadorRecepcion, Credenciales, Limitador, Metricas, Publicador,
                    Recepcion, RegistroFuentes, RegistroIdempotencia, TipoReceptor)

NS_IDEMPOTENCIA = uuid.UUID("9d3c6a52-1e8f-4b7d-a0c4-5f2e7b9d1c36")
MAX_IDEMPOTENCY_KEY = 200
REINTENTO_KAFKA_S = 5


@dataclass(frozen=True)
class Solicitud:
    credencial: str | None
    content_type: str | None
    cuerpo: bytes
    idempotency_key: str | None = None
    replay_run_id: str | None = None     # X-Replay-Run-Id, solo para fuentes simuladas
    remoto: str | None = None            # IP de origen (o la que informa el ALB)
    user_agent: str | None = None
    demasiado_grande: bool = False       # el adaptador dejo de leer al pasar el maximo


@dataclass(frozen=True)
class Respuesta:
    estado: int
    cuerpo: dict
    reintentar_en: int | None = None      # Retry-After (segundos)
    cabeceras: dict = field(default_factory=dict)


def _error(estado: int, codigo: str, mensaje: str, reintentar_en: int | None = None) -> Respuesta:
    return Respuesta(estado, {"error": codigo, "message": mensaje}, reintentar_en)


def tipo_base(content_type: str | None) -> str:
    """'application/json; charset=utf-8' -> 'application/json'."""
    return (content_type or "").split(";")[0].strip().lower()


class Receptor:
    def __init__(self, credenciales: Credenciales, registro: RegistroFuentes,
                 content_types_por_formato: dict[str, tuple[str, ...]],
                 codificador: CodificadorRecepcion, publicador: Publicador,
                 limitador: Limitador, idempotencia: RegistroIdempotencia, metricas: Metricas,
                 receiver_id: str, topic: str = "telemetry.raw", max_bytes: int = 1_048_576,
                 reloj: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self._credenciales = credenciales
        self._registro = registro
        self._content_types = content_types_por_formato
        self._codificador = codificador
        self._publicador = publicador
        self._limitador = limitador
        self._idempotencia = idempotencia
        self._metricas = metricas
        self.receiver_id = receiver_id
        self._topic = topic
        self.max_bytes = max_bytes
        self._reloj = reloj

    def recibir(self, s: Solicitud) -> Respuesta:
        ahora = self._reloj()
        source_id = self._credenciales.fuente_de(s.credencial) if s.credencial else None
        if source_id is None:
            return _error(401, "unauthorized", "Credencial ausente o invalida")
        r = self._recibir(s, source_id, ahora)
        self._metricas.registrar(source_id, str(r.estado), ahora)
        return r

    def _recibir(self, s: Solicitud, source_id: str, ahora: datetime) -> Respuesta:
        fuente = self._registro.obtener(source_id)
        if fuente is None or not fuente.activa:
            return _error(403, "source_inactive", "La fuente no esta registrada o esta inactiva")
        if fuente.receptor != TipoReceptor.HTTP_PUSH:
            return _error(403, "receiver_not_allowed", "La fuente no esta habilitada para enviar por HTTP")
        if s.demasiado_grande or len(s.cuerpo) > self.max_bytes:
            return _error(413, "payload_too_large", f"Maximo {self.max_bytes} bytes por solicitud")
        if not s.cuerpo:
            return _error(400, "empty_body", "El cuerpo esta vacio")
        aceptados = self._content_types.get(fuente.formato, ())
        if tipo_base(s.content_type) not in aceptados:
            return _error(415, "unsupported_media_type",
                          f"Content-Type aceptados para esta fuente: {', '.join(aceptados) or 'ninguno'}")
        if s.idempotency_key is not None and not 0 < len(s.idempotency_key) <= MAX_IDEMPOTENCY_KEY:
            return _error(400, "invalid_idempotency_key",
                          f"Idempotency-Key debe tener entre 1 y {MAX_IDEMPOTENCY_KEY} caracteres")

        if s.idempotency_key:
            previo = self._idempotencia.buscar(source_id, s.idempotency_key)
            if previo:  # reintento de algo ya guardado: no se vuelve a escribir
                return Respuesta(202, {"raw_id": previo, "source_id": source_id, "duplicate": True})

        espera = self._limitador.esperar(source_id, fuente.limite_por_minuto)
        if espera:
            return _error(429, "rate_limited", "Limite de solicitudes por minuto superado", espera)

        raw_id = (str(uuid.uuid5(NS_IDEMPOTENCIA, f"{source_id}|{s.idempotency_key}"))
                  if s.idempotency_key else str(uuid.uuid4()))
        atributos = {k: v for k, v in {"remote_addr": s.remoto, "user_agent": s.user_agent}.items()
                     if v}
        if fuente.simulada and s.replay_run_id:
            atributos["replay_run_id"] = s.replay_run_id
        rec = Recepcion(
            raw_id=raw_id, source_id=source_id, receiver_type=TipoReceptor.HTTP_PUSH,
            receiver_id=self.receiver_id, received_at=ahora,
            content_type=s.content_type or "", payload=s.cuerpo,
            request_id=s.idempotency_key or raw_id, attributes=atributos)
        try:
            self._publicador.publicar([self._codificador.codificar(rec, self._topic)])
        except Exception:  # noqa: BLE001 - cualquier fallo de Kafka: la agencia debe reintentar
            return _error(503, "unavailable", "No se pudo guardar; reintente", REINTENTO_KAFKA_S)

        if s.idempotency_key:
            self._idempotencia.guardar(source_id, s.idempotency_key, raw_id)
        return Respuesta(202, {"raw_id": raw_id, "source_id": source_id,
                               "received_at": ahora.isoformat()})
