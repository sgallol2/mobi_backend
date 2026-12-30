"""Adaptadores de almacenamiento: carpeta local o prefijo de S3, con la misma interfaz."""

from __future__ import annotations

from pathlib import Path


class AlmacenLocal:
    def __init__(self, raiz: str | Path):
        self.raiz = Path(raiz)

    def leer(self, ruta: str) -> bytes | None:
        p = self.raiz / ruta
        return p.read_bytes() if p.exists() else None

    def escribir(self, ruta: str, datos: bytes) -> None:
        p = self.raiz / ruta
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_bytes(datos)
        tmp.replace(p)  # escritura atomica: un checkpoint nunca queda a medias

    def listar(self, prefijo: str) -> list[str]:
        base = self.raiz / prefijo
        if not base.exists():
            return []
        return sorted(str(p.relative_to(self.raiz)).replace("\\", "/")
                      for p in base.rglob("*") if p.is_file() and not p.name.endswith(".tmp"))

    def borrar(self, ruta: str) -> None:
        (self.raiz / ruta).unlink(missing_ok=True)


class AlmacenS3:
    def __init__(self, bucket: str, prefijo: str = "", cliente=None):
        import boto3  # solo hace falta con s3://

        self.bucket = bucket
        self.prefijo = prefijo.strip("/")
        self.s3 = cliente or boto3.client("s3")

    def _clave(self, ruta: str) -> str:
        return f"{self.prefijo}/{ruta}" if self.prefijo else ruta

    def leer(self, ruta: str) -> bytes | None:
        try:
            return self.s3.get_object(Bucket=self.bucket, Key=self._clave(ruta))["Body"].read()
        except self.s3.exceptions.NoSuchKey:
            return None

    def escribir(self, ruta: str, datos: bytes) -> None:
        self.s3.put_object(Bucket=self.bucket, Key=self._clave(ruta), Body=datos)

    def listar(self, prefijo: str) -> list[str]:
        claves, base = [], self._clave(prefijo)
        for pagina in self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket,
                                                                       Prefix=base):
            for o in pagina.get("Contents", []):
                k = o["Key"]
                claves.append(k[len(self.prefijo) + 1:] if self.prefijo else k)
        return sorted(claves)

    def borrar(self, ruta: str) -> None:
        self.s3.delete_object(Bucket=self.bucket, Key=self._clave(ruta))


def abrir_almacen(uri: str):
    """s3://bucket/prefijo o carpeta local."""
    if uri.startswith("s3://"):
        bucket, _, prefijo = uri[5:].partition("/")
        return AlmacenS3(bucket, prefijo)
    return AlmacenLocal(uri)


def leer_objeto(uri: str) -> bytes:
    """Lee un objeto individual (s3://bucket/clave o archivo local)."""
    if uri.startswith("s3://"):
        bucket, _, clave = uri[5:].partition("/")
        dato = AlmacenS3(bucket).leer(clave)
    else:
        dato = AlmacenLocal(Path(uri).parent).leer(Path(uri).name)
    if dato is None:
        raise FileNotFoundError(uri)
    return dato
