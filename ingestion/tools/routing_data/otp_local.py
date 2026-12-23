"""
Construye y sirve un grafo de OpenTripPlanner en local (Docker) con las entradas fijadas en
infra/otp/versions.json: la misma imagen de OTP, el mismo OSM y DEM y los mismos GTFS que usa el
equipo, comprobados por SHA-256 antes de construir.

Que entra en cada grafo lo dice un perfil (JSON):
  infra/otp/perfiles/local.json               OSM + DEM + Metro + alimentadoras (desarrollo, T1, T7, T14)
  poc/routing/fixtures/gtfs-t2/perfil-otp.json OSM + GTFS sintetico de T2, sin DEM

Un perfil se nombra por su ruta o, si esta en infra/otp/perfiles/, por su nombre.

  osm, dem        true para incluir el archivo fijado en versions.json
  gtfs            lista de {feed_id, version} (id en versions.json) o {feed_id, path} (archivo
                  del repositorio, p. ej. un fixture). feed_id es el prefijo de los ids en OTP
                  (metro:..., alimentadoras:90210)
  build_config    configuracion base; el script le agrega osm, dem y transitFeeds
  otp_config      otp-config.json
  router_config   variantes {nombre: archivo}; la primera es la de defecto. El router-config se lee
                  al servir: cambiar de variante no reconstruye el grafo

El grafo queda en ingestion/data/trabajo/otp/<perfil>/ (no versionado) con un manifiesto de sus
entradas: si nada cambio, 'servir' no lo reconstruye.

Uso (desde mobi_backend):
  py ingestion\\tools\\routing_data\\otp_local.py construir local
  py ingestion\\tools\\routing_data\\otp_local.py servir local                  # construye si hace falta
  py ingestion\\tools\\routing_data\\otp_local.py servir poc\\routing\\fixtures\\gtfs-t2\\perfil-otp.json --variante costos
  py ingestion\\tools\\routing_data\\otp_local.py detener local

Servido: interfaz de depuracion en http://localhost:8090/, GraphQL en /otp/gtfs/v1 y GraphiQL en
/graphiql. El puerto 8080 lo usa docker-compose.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from comun import REPO_DIR, DATA_DIR, ErrorDatos, cargar_versiones, desde_repo, ejecutar, ruta_repo, sha256

PERFILES_DIR = REPO_DIR / "infra" / "otp" / "perfiles"
TRABAJO_DIR = DATA_DIR / "trabajo" / "otp"
BASE_CONTENEDOR = "/var/opentripplanner"
PUERTO = 8090
MEMORIA = "4g"


# ---------------------------------------------------------------- perfil y entradas

def cargar_perfil(nombre: str) -> dict:
    ruta = Path(nombre)
    if not ruta.suffix:
        ruta = PERFILES_DIR / f"{nombre}.json"
    elif not ruta.is_absolute():
        ruta = (Path.cwd() / ruta)
    if not ruta.is_file():
        raise ErrorDatos(f"No existe el perfil {nombre} (se busco {ruta})")
    perfil = json.loads(ruta.read_text(encoding="utf-8"))
    for campo in ("nombre", "gtfs", "build_config", "otp_config", "router_config"):
        if campo not in perfil:
            raise ErrorDatos(f"Al perfil {ruta} le falta '{campo}'")
    if not perfil["router_config"]:
        raise ErrorDatos(f"El perfil {ruta} no tiene variantes de router_config")
    return perfil


def comprobar_archivo(path: str, esperado: str | None, nombre: str) -> dict:
    archivo = desde_repo(path)
    if not archivo.is_file():
        raise ErrorDatos(f"Falta {nombre}: {path}. Copialo de los archivos compartidos (ver routing_data/README.md)")
    real = sha256(archivo)
    if esperado and real != esperado:
        raise ErrorDatos(f"{nombre}: {path} no es la version fijada en versions.json (SHA-256 {real})")
    return {"path": path, "sha256": real}


def entradas(perfil: dict, versiones: dict, solo_fijadas: bool = False) -> dict:
    """Archivos del grafo, comprobados contra versions.json, con su nombre dentro del contenedor.
    solo_fijadas: usa los SHA-256 de versions.json sin necesitar los archivos (grafo_compartido.py)."""
    def comprobar(path: str, esperado: str | None, nombre: str) -> dict:
        if not solo_fijadas:
            return comprobar_archivo(path, esperado, nombre)
        if not esperado:
            raise ErrorDatos(f"{nombre} no tiene SHA-256 en versions.json")
        return {"path": path, "sha256": esperado}

    res = {"osm": [], "dem": [], "gtfs": []}
    if perfil.get("osm", True):
        e = comprobar(versiones["osm"]["path"], versiones["osm"].get("sha256"), "OSM")
        res["osm"].append({**e, "destino": "entradas/osm.pbf"})
    if perfil.get("dem", False):
        e = comprobar(versiones["dem"]["path"], versiones["dem"].get("sha256"), "DEM")
        res["dem"].append({**e, "destino": "entradas/dem.tif"})
    gtfs_por_id = {g["id"]: g for g in versiones["gtfs"]}
    ids = [g["feed_id"] for g in perfil["gtfs"]]
    if len(ids) != len(set(ids)):
        raise ErrorDatos("feed_id repetido en el perfil")
    for g in perfil["gtfs"]:
        if "version" in g:
            fijado = gtfs_por_id.get(g["version"])
            if not fijado:
                raise ErrorDatos(f"GTFS {g['version']} no esta en versions.json")
            e = comprobar(fijado["path"], fijado.get("sha256"), f"GTFS {g['version']}")
        else:
            e = comprobar(g["path"], None, f"GTFS {g['feed_id']}")
        res["gtfs"].append({**e, "feed_id": g["feed_id"], "destino": f"entradas/{g['feed_id']}.gtfs.zip"})
    return res


def leer_json(path: str) -> dict:
    return json.loads(desde_repo(path).read_text(encoding="utf-8"))


def build_config(perfil: dict, ent: dict) -> dict:
    """Configuracion base del perfil con las entradas declaradas de forma explicita (las entradas
    van en entradas/, fuera del escaneo automatico del directorio base)."""
    cfg = leer_json(perfil["build_config"])
    for clave in ("osm", "dem", "transitFeeds"):
        if clave in cfg:
            raise ErrorDatos(f"{perfil['build_config']} no debe declarar '{clave}': lo agrega otp_local.py")
    if ent["osm"]:
        cfg["osm"] = [{"source": e["destino"]} for e in ent["osm"]]
    if ent["dem"]:
        cfg["dem"] = [{"source": e["destino"]} for e in ent["dem"]]
    cfg["transitFeeds"] = [{"type": "gtfs", "feedId": e["feed_id"], "source": e["destino"]}
                           for e in ent["gtfs"]]
    return cfg


def escribir_json(path: Path, datos: dict) -> None:
    path.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- docker

def docker(*args: str, capturar: bool = False) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["docker", *args], check=False, text=True,
                              capture_output=capturar, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise ErrorDatos("No se encontro docker. Instala Docker Desktop y vuelve a intentar")


def comprobar_docker() -> None:
    if docker("info", "--format", "{{.ServerVersion}}", capturar=True).returncode != 0:
        raise ErrorDatos("Docker no responde. Inicia Docker Desktop y vuelve a intentar")


def montajes(dir_grafo: Path, ent: dict) -> list[str]:
    args = ["-v", f"{dir_grafo}:{BASE_CONTENEDOR}"]
    for tipo in ("osm", "dem", "gtfs"):
        for e in ent[tipo]:
            args += ["-v", f"{desde_repo(e['path'])}:{BASE_CONTENEDOR}/{e['destino']}:ro"]
    return args


def imagen(versiones: dict) -> str:
    return f"{versiones['otp']['image']}:{versiones['otp']['tag']}"


def contenedor(perfil: dict) -> str:
    return f"mobi-otp-{perfil['nombre']}"


# ---------------------------------------------------------------- comandos

def crear_manifiesto(perfil: dict, versiones: dict, ent: dict) -> tuple[dict, str]:
    """Lo que determina el grafo (imagen, configuracion y entradas) y su huella."""
    manifiesto = {
        "imagen": imagen(versiones),
        "build_config": build_config(perfil, ent),
        "entradas": {t: [{k: v for k, v in e.items()} for e in ent[t]]
                     for t in ent},
    }
    return manifiesto, hashlib.sha256(json.dumps(manifiesto, sort_keys=True).encode()).hexdigest()


def construir(perfil: dict, memoria: str, forzar: bool) -> Path:
    versiones = cargar_versiones()
    ent = entradas(perfil, versiones)
    manifiesto, huella = crear_manifiesto(perfil, versiones, ent)

    dir_grafo = TRABAJO_DIR / perfil["nombre"]
    grafo = dir_grafo / "graph.obj"
    ruta_manifiesto = dir_grafo / "manifiesto.json"
    if not forzar and grafo.is_file() and ruta_manifiesto.is_file():
        previo = json.loads(ruta_manifiesto.read_text(encoding="utf-8"))
        if previo.get("huella") == huella:
            print(f"Grafo {perfil['nombre']} al dia ({ruta_repo(grafo)}); --reconstruir para forzar")
            return dir_grafo

    comprobar_docker()
    dir_grafo.mkdir(parents=True, exist_ok=True)
    (dir_grafo / "entradas").mkdir(exist_ok=True)
    for viejo in ("graph.obj", "manifiesto.json", "build-report"):
        p = dir_grafo / viejo
        if p.is_file():
            p.unlink()
    escribir_json(dir_grafo / "build-config.json", manifiesto["build_config"])
    escribir_json(dir_grafo / "otp-config.json", leer_json(perfil["otp_config"]))

    print(f"Construyendo grafo {perfil['nombre']} con {imagen(versiones)}:")
    for t in ("osm", "dem", "gtfs"):
        for e in ent[t]:
            print(f"  {t:<5} {e.get('feed_id', ''):<14} {e['path']}")
    inicio = time.monotonic()
    r = docker("run", "--rm", "-e", f"JAVA_TOOL_OPTIONS=-Xmx{memoria}", *montajes(dir_grafo, ent),
               imagen(versiones), "--build", "--save")
    if r.returncode != 0 or not grafo.is_file():
        raise ErrorDatos(f"Fallo la construccion del grafo (codigo {r.returncode}); revisa la salida de OTP")
    escribir_json(ruta_manifiesto, {"huella": huella, **manifiesto,
                                    "construido_en_s": round(time.monotonic() - inicio)})
    print(f"Grafo listo en {round(time.monotonic() - inicio)} s: {ruta_repo(grafo)} "
          f"({grafo.stat().st_size / 1e6:.0f} MB)")
    return dir_grafo


def esperar(puerto: int, limite_s: int) -> None:
    url = f"http://localhost:{puerto}/otp/actuators/health"
    fin = time.monotonic() + limite_s
    while time.monotonic() < fin:
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                if r.status == 200:
                    return
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            pass
        time.sleep(3)
    raise ErrorDatos(f"OTP no respondio en {limite_s} s ({url}). Revisa: docker logs <contenedor>")


def servir(perfil: dict, variante: str | None, puerto: int, memoria: str, forzar: bool) -> None:
    variantes = perfil["router_config"]
    variante = variante or next(iter(variantes))
    if variante not in variantes:
        raise ErrorDatos(f"Variante {variante} no existe; hay: {', '.join(variantes)}")
    dir_grafo = construir(perfil, memoria, forzar)
    versiones = cargar_versiones()
    ent = entradas(perfil, versiones)
    escribir_json(dir_grafo / "router-config.json", leer_json(variantes[variante]))
    escribir_json(dir_grafo / "otp-config.json", leer_json(perfil["otp_config"]))

    nombre = contenedor(perfil)
    docker("rm", "-f", nombre, capturar=True)
    r = docker("run", "-d", "--name", nombre, "-p", f"{puerto}:8080",
               "-e", f"JAVA_TOOL_OPTIONS=-Xmx{memoria}", *montajes(dir_grafo, ent),
               imagen(versiones), "--load", capturar=True)
    if r.returncode != 0:
        docker("rm", "-f", nombre, capturar=True)
        pista = ""
        if "port is already allocated" in r.stderr:
            otros = docker("ps", "--filter", f"publish={puerto}", "--format", "{{.Names}}", capturar=True).stdout.split()
            pista = (f"\nEl puerto {puerto} esta ocupado ({', '.join(otros) or 'otro proceso'}): "
                     f"detenlo o usa --puerto")
        raise ErrorDatos(f"No se pudo iniciar OTP: {r.stderr.strip()}{pista}")
    print(f"Cargando el grafo en {nombre} (router-config: {variante})...")
    esperar(puerto, 300)
    print(f"OTP {perfil['nombre']} ({variante}) listo:\n"
          f"  interfaz   http://localhost:{puerto}/\n"
          f"  GraphQL    http://localhost:{puerto}/otp/gtfs/v1\n"
          f"  GraphiQL   http://localhost:{puerto}/graphiql\n"
          f"  detener    py ingestion\\tools\\routing_data\\otp_local.py detener {perfil['nombre']}")


def detener(perfil: dict) -> None:
    r = docker("rm", "-f", contenedor(perfil), capturar=True)
    print(f"{contenedor(perfil)} detenido" if r.returncode == 0 else f"{contenedor(perfil)} no estaba corriendo")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="comando", required=True)
    for nombre in ("construir", "servir", "detener"):
        s = sub.add_parser(nombre)
        s.add_argument("perfil", help="nombre en infra/otp/perfiles/ o ruta a un perfil .json")
        if nombre != "detener":
            s.add_argument("--memoria", default=MEMORIA, help=f"heap de Java (defecto {MEMORIA})")
            s.add_argument("--reconstruir", action="store_true", help="construir aunque el grafo este al dia")
        if nombre == "servir":
            s.add_argument("--variante", help="variante de router_config (defecto: la primera)")
            s.add_argument("--puerto", type=int, default=PUERTO, help=f"puerto local (defecto {PUERTO})")
    a = p.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # que los mensajes salgan en orden con los de docker
    perfil = cargar_perfil(a.perfil)
    if a.comando == "construir":
        construir(perfil, a.memoria, a.reconstruir)
    elif a.comando == "servir":
        servir(perfil, a.variante, a.puerto, a.memoria, a.reconstruir)
    else:
        detener(perfil)


if __name__ == "__main__":
    ejecutar(main)
