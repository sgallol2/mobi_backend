"""
Grafo de OTP de la aplicacion: se construye una vez en AWS, queda en S3 y todos (la EC2 de infra/otp y
docker-compose) sirven el mismo archivo. Normalmente se usa a traves de infra/otp/desplegar.sh.

infra/otp/grafo.json (versionado) dice cual es el grafo vigente. Su version sale de la huella de la
imagen de OTP, la configuracion y los SHA-256 de las entradas: no depende de quien lo construya.

  s3://mobi-routing-<cuenta>/entradas/<sha256>     OSM recortado, DEM y GTFS
  s3://mobi-routing-<cuenta>/graphs/<version>/     graph.obj, graph.obj.sha256, manifiesto.json, construccion.log

Comandos (desde mobi_backend):
  py ingestion\\tools\\routing_data\\grafo_compartido.py fijar             recalcula grafo.json (tras cambiar entradas o version de OTP)
  py ingestion\\tools\\routing_data\\grafo_compartido.py construir-aws     lo construye en una EC2 temporal y espera
  py ingestion\\tools\\routing_data\\grafo_compartido.py descargar         lo trae para docker-compose
  py ingestion\\tools\\routing_data\\grafo_compartido.py construir-local   alternativa sin AWS (necesita las entradas; ~4 min)
  py ingestion\\tools\\routing_data\\grafo_compartido.py verificar         versions.json, docker-compose y archivo local contra grafo.json

El bucket es privado: los GTFS del Metro no tienen licencia para redistribuirse. Quien tenga los zip los
sube la primera vez (construir-aws lo hace); despues nadie mas los necesita.
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from comun import REPO_DIR, ErrorDatos, cargar_versiones, desde_repo, ejecutar, ruta_repo, sha256
from otp_local import MEMORIA, TRABAJO_DIR, cargar_perfil, construir, crear_manifiesto, entradas, escribir_json, imagen

PERFIL = "piloto"
INFRA = REPO_DIR / "infra" / "otp"
GRAFO_JSON = INFRA / "grafo.json"
DIR_GRAFO = TRABAJO_DIR / PERFIL
GRAFO = DIR_GRAFO / "graph.obj"
MANIFIESTO = DIR_GRAFO / "manifiesto.json"

REGION = "us-east-1"
CONSTRUCTOR = "mobi-otp-constructor"
INSTANCIA = "t3.large"  # 8 GB: construir necesita mas memoria que servir
HEAP = "5g"
ESPERA_MAX_S = 45 * 60


# ---------------------------------------------------------------- AWS

def aws(*args: str, fallar: bool = True) -> str | None:
    try:
        r = subprocess.run(["aws", "--region", REGION, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise ErrorDatos("No se encontro la AWS CLI")
    if r.returncode != 0:
        if not fallar and ("404" in r.stderr or "Not Found" in r.stderr):
            return None
        raise ErrorDatos(f"aws {' '.join(args[:2])}: {r.stderr.strip()}\n(las credenciales del Learner Lab caducan con la sesion)")
    return r.stdout.strip()


def nombre_bucket(bucket: str | None) -> str:
    return bucket or f"mobi-routing-{aws('sts', 'get-caller-identity', '--query', 'Account', '--output', 'text')}"


def existe(bucket: str, clave: str) -> bool:
    return aws("s3api", "head-object", "--bucket", bucket, "--key", clave, fallar=False) is not None


def copiar(origen: str, destino: str) -> None:
    aws("s3", "cp", origen, destino, "--only-show-errors")


# ---------------------------------------------------------------- grafo fijado

def calcular() -> tuple[dict, dict, str]:
    versiones, perfil = cargar_versiones(), cargar_perfil(PERFIL)
    manifiesto, huella = crear_manifiesto(perfil, versiones, entradas(perfil, versiones, solo_fijadas=True))
    return versiones, manifiesto, huella


def cargar_fijado(huella: str) -> dict:
    if not GRAFO_JSON.is_file():
        raise ErrorDatos("No existe infra/otp/grafo.json: corre 'fijar'")
    fijado = json.loads(GRAFO_JSON.read_text(encoding="utf-8"))
    if fijado["huella"] != huella:
        raise ErrorDatos("Cambiaron las entradas, la configuracion o la version de OTP desde grafo.json: corre 'fijar'")
    return fijado


def fijar() -> None:
    _, manifiesto, huella = calcular()
    escribir_json(GRAFO_JSON, {
        "_descripcion": "Grafo de OTP vigente. Lo escribe grafo_compartido.py fijar; no editar a mano. Cambiarlo reemplaza la EC2.",
        "version": f"{PERFIL}-{huella[:12]}",
        "huella": huella,
        "imagen": manifiesto["imagen"],
        "entradas": {e.get("feed_id") or tipo: e["path"] for tipo in ("osm", "dem", "gtfs")
                     for e in manifiesto["entradas"][tipo]},
    })
    print(f"Fijado {PERFIL}-{huella[:12]} en {ruta_repo(GRAFO_JSON)}")


def datos_usuario(versiones: dict, manifiesto: dict, version: str, destino: str) -> str:
    """construir_grafo.sh con sus variables al inicio: el user_data de la EC2 temporal."""
    osm, dem = versiones["osm"], versiones["dem"]
    variables = {
        "DESTINO_S3": destino, "VERSION": version, "REGION": REGION, "OTP_IMAGE": manifiesto["imagen"], "HEAP": HEAP,
        "GTFS": " ".join(f"{e['feed_id']}={e['sha256']}" for e in manifiesto["entradas"]["gtfs"]),
        "OSM_SOURCE": osm["source"], "OSM_MD5": osm["source_md5"], "OSM_SHA256": osm["sha256"], "OSM_BBOX": osm["bbox"],
        "OSM_STRATEGY": osm["osmium_strategy"], "DEM_SOURCE": dem["source"], "DEM_SHA256": dem["sha256"],
    }
    script = (INFRA / "construir_grafo.sh").read_text(encoding="utf-8").replace("\r\n", "\n")
    cabecera, resto = script.split("\n", 1)
    return "\n".join([cabecera, *(f"{k}={shlex.quote(v)}" for k, v in variables.items()), resto])


def subir_gtfs(bucket: str, manifiesto: dict) -> None:
    for e in manifiesto["entradas"]["gtfs"]:
        clave = f"entradas/{e['sha256']}"
        if existe(bucket, clave):
            continue
        archivo = desde_repo(e["path"])
        if not archivo.is_file() or sha256(archivo) != e["sha256"]:
            raise ErrorDatos(f"El GTFS {e['feed_id']} no esta en s3://{bucket} ni en {e['path']}.\n"
                             "No se versiona por licencia: pide el zip a quien lo tenga y copialo en esa ruta (solo la primera vez)")
        copiar(str(archivo), f"s3://{bucket}/{clave}")
        print(f"  subido {e['feed_id']}")


def construir_aws(bucket: str | None) -> None:
    versiones, manifiesto, huella = calcular()
    fijado = cargar_fijado(huella)
    version, bucket = fijado["version"], nombre_bucket(bucket)
    prefijo = f"graphs/{version}"
    if existe(bucket, f"{prefijo}/graph.obj.sha256"):
        print(f"El grafo {version} ya esta en s3://{bucket}/{prefijo}/")
        return
    subir_gtfs(bucket, manifiesto)

    en_curso = aws("ec2", "describe-instances", "--filters", f"Name=tag:Name,Values={CONSTRUCTOR}", f"Name=tag:Grafo,Values={version}",
                   "Name=instance-state-name,Values=pending,running", "--query", "Reservations[].Instances[].InstanceId", "--output", "text")
    if en_curso:
        instancia = en_curso.split()[0]
        print(f"Ya hay una construccion en curso ({instancia})")
    else:
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            escribir_json(tmp / "build-config.json", manifiesto["build_config"])
            escribir_json(tmp / "manifiesto.json", {"huella": huella, **manifiesto})
            for nombre in ("build-config.json", "manifiesto.json"):
                copiar(str(tmp / nombre), f"s3://{bucket}/{prefijo}/{nombre}")
            aws("s3api", "delete-object", "--bucket", bucket, "--key", f"{prefijo}/fallo.log")
            (tmp / "user_data.sh").write_text(datos_usuario(versiones, manifiesto, version, f"s3://{bucket}"), encoding="utf-8", newline="\n")
            ami = aws("ec2", "describe-images", "--owners", "099720109477", "--filters",
                      "Name=name,Values=ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*",
                      "--query", "sort_by(Images,&CreationDate)[-1].ImageId", "--output", "text")
            instancia = aws(
                "ec2", "run-instances", "--image-id", ami, "--instance-type", INSTANCIA,
                "--iam-instance-profile", "Name=LabInstanceProfile", "--instance-initiated-shutdown-behavior", "terminate",
                "--metadata-options", "HttpTokens=required,HttpPutResponseHopLimit=2", "--associate-public-ip-address",
                "--block-device-mappings", "DeviceName=/dev/sda1,Ebs={VolumeSize=20,VolumeType=gp3,Encrypted=true,DeleteOnTermination=true}",
                "--tag-specifications", f"ResourceType=instance,Tags=[{{Key=Name,Value={CONSTRUCTOR}}},{{Key=Grafo,Value={version}}}]",
                "--user-data", f"file://{tmp / 'user_data.sh'}", "--query", "Instances[0].InstanceId", "--output", "text")
        print(f"Construyendo {version} en {instancia} ({INSTANCIA}); se elimina sola al terminar")

    inicio = time.monotonic()
    while time.monotonic() - inicio < ESPERA_MAX_S:
        time.sleep(20)
        if existe(bucket, f"{prefijo}/graph.obj.sha256"):
            print(f"Grafo listo en {round((time.monotonic() - inicio) / 60)} min: s3://{bucket}/{prefijo}/")
            return
        if existe(bucket, f"{prefijo}/fallo.log"):
            raise ErrorDatos(f"Fallo la construccion: aws s3 cp s3://{bucket}/{prefijo}/fallo.log -")
        estado = aws("ec2", "describe-instances", "--instance-ids", instancia, "--query", "Reservations[0].Instances[0].State.Name", "--output", "text")
        if estado not in ("pending", "running") and not existe(bucket, f"{prefijo}/graph.obj.sha256"):
            raise ErrorDatos(f"La instancia {instancia} termino ({estado}) sin publicar el grafo")
        print(f"  {round(time.monotonic() - inicio)} s, {estado}")
    raise ErrorDatos(f"No termino en {ESPERA_MAX_S // 60} min; revisa la instancia {instancia}")


# ---------------------------------------------------------------- uso local

def huella_local() -> str | None:
    if not (GRAFO.is_file() and MANIFIESTO.is_file()):
        return None
    return json.loads(MANIFIESTO.read_text(encoding="utf-8")).get("huella")


def descargar(bucket: str | None) -> None:
    fijado = cargar_fijado(calcular()[2])
    if huella_local() == fijado["huella"]:
        print(f"{fijado['version']} ya esta en {ruta_repo(GRAFO)}")
        return
    origen = f"s3://{nombre_bucket(bucket)}/graphs/{fijado['version']}"
    DIR_GRAFO.mkdir(parents=True, exist_ok=True)
    temporal, suma = DIR_GRAFO / "graph.obj.parcial", DIR_GRAFO / "graph.obj.sha256"
    copiar(f"{origen}/graph.obj.sha256", str(suma))
    copiar(f"{origen}/graph.obj", str(temporal))
    if sha256(temporal) != suma.read_text(encoding="utf-8").split()[0]:
        temporal.unlink()
        raise ErrorDatos("La descarga llego incompleta (SHA-256 distinto): vuelve a intentar")
    MANIFIESTO.unlink(missing_ok=True)
    temporal.replace(GRAFO)
    copiar(f"{origen}/manifiesto.json", str(MANIFIESTO))
    print(f"Descargado {fijado['version']} en {ruta_repo(GRAFO)}")


def verificar() -> None:
    versiones, _, huella = calcular()
    fijado = cargar_fijado(huella)
    if imagen(versiones).removeprefix("docker.io/") not in (REPO_DIR / "docker-compose.yml").read_text(encoding="utf-8"):
        raise ErrorDatos(f"El servicio otp de docker-compose.yml no usa {imagen(versiones)}")
    print(f"OK grafo.json al dia: {fijado['version']}")
    local = huella_local()
    print("Grafo local: " + ("falta (descargar o construir-local)" if not local else "al dia" if local == huella
                             else "de otra version (descargar o construir-local)"))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("comando", choices=("fijar", "construir-aws", "descargar", "construir-local", "verificar"))
    p.add_argument("--bucket", help="defecto: mobi-routing-<cuenta de AWS>")
    a = p.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    if a.comando == "construir-aws":
        construir_aws(a.bucket)
    elif a.comando == "descargar":
        descargar(a.bucket)
    elif a.comando == "construir-local":
        construir(cargar_perfil(PERFIL), MEMORIA, False)
    else:
        {"fijar": fijar, "verificar": verificar}[a.comando]()


if __name__ == "__main__":
    ejecutar(main)
