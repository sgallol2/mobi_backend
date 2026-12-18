"""
Genera libs/contracts/fixtures/: mensajes EventEnvelope{VehiclePosition} producidos por el
codificador real de la ingesta. Monitoreo (NestJS) los decodifica en sus pruebas: si un lado
cambia el contrato de forma incompatible, la prueba del otro lado falla.

Uso (desde la raiz del backend):
    ingestion\\.venv\\Scripts\\python ingestion\\scripts\\gen_contract_fixture.py
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from google.protobuf.json_format import MessageToDict  # noqa: E402

from ingestion.application.ports import ContextoPublicacion, RutaGtfs  # noqa: E402
from ingestion.application.tick import a_reloj_simulado  # noqa: E402
from ingestion.domain.replay_clock import RelojReplay  # noqa: E402
from ingestion.domain.telemetry import TelemetryRecord  # noqa: E402
from ingestion.infrastructure.contracts import envelope  # noqa: E402
from ingestion.infrastructure.gtfs_rt_encoder import CodificadorGtfsRt  # noqa: E402

SALIDA = RAIZ / "libs" / "contracts" / "fixtures"
UTC = timezone.utc


def main():
    inicio = datetime(2026, 3, 19, 10, 0, tzinfo=UTC)
    reloj = RelojReplay(inicio, inicio.replace(hour=23), datetime(2026, 12, 9, 10, 0, tzinfo=UTC))
    ctx = ContextoPublicacion(
        source_mode="REPLAY", replay_run_id="fixture", trace_id="fixture:1",
        ingest_ts=datetime(2026, 12, 9, 12, 5, 30, tzinfo=UTC),
        zona_horaria="America/Bogota", gtfs_version="alimentadoras-kml-2026.12.0",
        placas_accesibles=frozenset({"EQR887"}))
    # Registros del 19 de marzo tal como los publica el receptor de replay (reloj simulado: 9 de
    # diciembre; el instante historico queda en original_event_ts).
    casos = {
        # Paradero 1 del KML (54409, sobre el trazado oficial), ruta 041 del GTFS.
        "vehicle_position_041": (TelemetryRecord(
            source_id="secretaria_aranjuez", source_record_ref="8909119066EQR88719032026070012#1",
            source_vehicle_id="6522", plate="EQR887",
            event_ts=datetime(2026, 3, 19, 12, 5, 0, tzinfo=UTC), lat=6.285937, lon=-75.550006,
            speed_mps=5.0, source_route_code="041 I", source_trip_ref="8909119066EQR88719032026070012",
            trip_start_ts=datetime(2026, 3, 19, 12, 0, tzinfo=UTC), boarded=2, alighted=1,
            quality_flags=()), RutaGtfs("90210", "90210_CIRCULAR", 0)),
        # Ruta que no esta en el GTFS (Campo Valdes Oriental, sin KML): sale sin trip y con ROUTE_NOT_IN_GTFS.
        "vehicle_position_sin_ruta": (TelemetryRecord(
            source_id="secretaria_aranjuez", source_record_ref="8909119066ZZZ99919032026080000#1",
            source_vehicle_id="placa-ZZZ999", plate="ZZZ999",
            event_ts=datetime(2026, 3, 19, 13, 1, 0, tzinfo=UTC), lat=6.27, lon=-75.56,
            speed_mps=None, source_route_code="51-52 CV-O", source_trip_ref="8909119066ZZZ99919032026080000",
            trip_start_ts=None, quality_flags=("NO_DISPATCH", "UNKNOWN_VEHICLE")), None),
    }
    SALIDA.mkdir(parents=True, exist_ok=True)
    cod = CodificadorGtfsRt("telemetry.vehicle-position")
    for nombre, (registro, ruta) in casos.items():
        m = cod.codificar(a_reloj_simulado(registro, reloj), ruta, ctx)
        (SALIDA / f"{nombre}.bin").write_bytes(m.valor)
        dec = MessageToDict(envelope.EventEnvelope.FromString(m.valor), preserving_proto_field_name=True)
        (SALIDA / f"{nombre}.json").write_text(
            json.dumps({"key": m.clave.decode(), "value": dec}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        print(f"{nombre}: {len(m.valor)} bytes")


if __name__ == "__main__":
    main()
