"""
Genera el codigo Python de los contratos en infrastructure/contracts/.

Usa libs/contracts/proto/gtfs-realtime.proto si existe. Si no, toma el descriptor del paquete
gtfs-realtime-bindings como respaldo temporal (mismo archivo y paquete: gtfs-realtime.proto,
transit_realtime) y lo advierte.

Uso: python scripts/gen_proto.py
"""

import shutil
import sys
import tempfile
from pathlib import Path

import grpc_tools
from grpc_tools import protoc

RAIZ = Path(__file__).resolve().parents[1]
PROTO = RAIZ.parent / "libs" / "contracts" / "proto"
SALIDA = RAIZ / "infrastructure" / "contracts"
INCLUDE_WKT = Path(grpc_tools.__file__).parent / "_proto"  # google/protobuf/*.proto
ENVELOPE = "mobi/events/v1/envelope.proto"
RAW = "mobi/events/v1/raw.proto"
GTFS_RT = "gtfs-realtime.proto"


def correr(args):
    codigo = protoc.main(["protoc", *args])
    if codigo != 0:
        sys.exit(f"protoc fallo ({codigo}): {' '.join(args)}")


def main():
    for f in SALIDA.rglob("*_pb2.py*"):
        f.unlink()
    for d in sorted(SALIDA.glob("*/"), reverse=True):
        shutil.rmtree(d, ignore_errors=True)

    base = [f"-I{PROTO}", f"-I{INCLUDE_WKT}", f"--python_out={SALIDA}", f"--pyi_out={SALIDA}"]
    if (PROTO / GTFS_RT).exists():
        correr(base + [GTFS_RT, ENVELOPE, RAW])
        print(f"Generado desde {PROTO / GTFS_RT} (oficial)")
        return

    print(f"AVISO: falta {PROTO / GTFS_RT}; se usa el descriptor de gtfs-realtime-bindings "
          "como respaldo temporal. Copie el .proto oficial y vuelva a generar.")
    from google.protobuf import descriptor_pb2
    from google.protobuf import timestamp_pb2
    from google.transit import gtfs_realtime_pb2

    conjunto = descriptor_pb2.FileDescriptorSet()
    for mod in (gtfs_realtime_pb2, timestamp_pb2):
        fdp = descriptor_pb2.FileDescriptorProto()
        mod.DESCRIPTOR.CopyToProto(fdp)
        conjunto.file.append(fdp)
    with tempfile.TemporaryDirectory() as tmp:
        desc = Path(tmp) / "deps.desc"
        desc.write_bytes(conjunto.SerializeToString())
        # Con --descriptor_set_in las dependencias salen del descriptor, no de archivos .proto.
        # Los .proto propios se copian a una carpeta aparte para compilar solo esos.
        src = Path(tmp) / "src"
        (src / Path(ENVELOPE).parent).mkdir(parents=True)
        for archivo in (ENVELOPE, RAW):
            shutil.copy(PROTO / archivo, src / archivo)
        correr([f"--descriptor_set_in={desc}", f"-I{src}", f"--python_out={SALIDA}",
                f"--pyi_out={SALIDA}", ENVELOPE, RAW])
    # Modulo puente: el codigo generado importa `gtfs_realtime_pb2` como modulo de primer nivel.
    (SALIDA / "gtfs_realtime_pb2.py").write_text(
        "# Respaldo temporal: re-exporta gtfs-realtime-bindings hasta tener el .proto oficial.\n"
        "from google.transit.gtfs_realtime_pb2 import *  # noqa: F401,F403\n"
        "from google.transit.gtfs_realtime_pb2 import DESCRIPTOR  # noqa: F401\n",
        encoding="utf-8")
    print("Generado con respaldo (gtfs-realtime-bindings)")


if __name__ == "__main__":
    main()
