"""
Codigo generado de los contratos (scripts/gen_proto.py). No editar los *_pb2.py.

protoc genera imports de primer nivel (`import gtfs_realtime_pb2`, `from mobi.events.v1 ...`),
por eso esta carpeta se agrega a sys.path.
"""

import sys
from pathlib import Path

_AQUI = str(Path(__file__).resolve().parent)
if _AQUI not in sys.path:
    sys.path.insert(0, _AQUI)

import gtfs_realtime_pb2 as gtfs_rt  # noqa: E402
from mobi.events.v1 import envelope_pb2 as envelope  # noqa: E402
from mobi.events.v1 import raw_pb2 as raw  # noqa: E402

__all__ = ["gtfs_rt", "envelope", "raw"]
