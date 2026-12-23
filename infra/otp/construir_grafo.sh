#!/bin/bash
# Construye el grafo de OTP en una EC2 temporal y lo publica en S3. La instancia se elimina sola al
# terminar, bien o mal. La lanza ingestion/tools/routing_data/grafo_compartido.py construir-aws, que
# antepone las variables: DESTINO_S3 VERSION REGION OTP_IMAGE HEAP GTFS OSM_SOURCE OSM_MD5 OSM_SHA256
# OSM_BBOX OSM_STRATEGY DEM_SOURCE DEM_SHA256
#
# DESTINO_S3/entradas/<sha256>     OSM recortado, DEM y GTFS (los GTFS los sube quien lanza)
# DESTINO_S3/graphs/<version>/     graph.obj, build-config.json, manifiesto.json, construccion.log y,
#                                  al final, graph.obj.sha256: si existe, el grafo esta completo
exec > /var/log/construir-grafo.log 2>&1
set -euxo pipefail
shutdown -h +60 || true # tope de gasto si algo se queda colgado

G=$DESTINO_S3/graphs/$VERSION
mkdir -p /opt/grafo/entradas && cd /opt/grafo

# copiar ORIGEN DESTINO: S3 con la AWS CLI en contenedor (credenciales del rol), rutas locales
# relativas a /opt/grafo. Con DESTINO_S3 en una carpeta (pruebas), cp.
copiar() {
  case "$DESTINO_S3" in
    s3://*) docker run --rm -v /opt/grafo:/aws -e AWS_DEFAULT_REGION="$REGION" amazon/aws-cli s3 cp "$1" "$2" --only-show-errors ;;
    *) case "$2" in /*) mkdir -p "$(dirname "$2")" ;; esac; cp "$1" "$2" ;;
  esac
}
terminar() {
  codigo=$?
  set +e
  echo "FIN codigo=$codigo segundos=$SECONDS"
  cp /var/log/construir-grafo.log construccion.log
  if [ "$codigo" = 0 ]; then copiar construccion.log "$G/construccion.log"; else copiar construccion.log "$G/fallo.log"; fi
  shutdown -h now
}
trap terminar EXIT
comprobar() { echo "$1  $2" | sha256sum -c -; }

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq docker.io osmium-tool curl
systemctl enable --now docker

# OSM y DEM: de S3 si ya estan; si no, de la fuente publica (y se guardan para la proxima vez).
if ! copiar "$DESTINO_S3/entradas/$OSM_SHA256" entradas/osm.pbf; then
  curl -fsSL --retry 3 -o colombia.osm.pbf "$OSM_SOURCE"
  echo "$OSM_MD5  colombia.osm.pbf" | md5sum -c -
  osmium extract -b "$OSM_BBOX" --strategy="$OSM_STRATEGY" colombia.osm.pbf -o entradas/osm.pbf --overwrite
  rm colombia.osm.pbf
  comprobar "$OSM_SHA256" entradas/osm.pbf
  copiar entradas/osm.pbf "$DESTINO_S3/entradas/$OSM_SHA256"
fi
if ! copiar "$DESTINO_S3/entradas/$DEM_SHA256" entradas/dem.tif; then
  curl -fsSL --retry 3 -o entradas/dem.tif "$DEM_SOURCE"
  comprobar "$DEM_SHA256" entradas/dem.tif
  copiar entradas/dem.tif "$DESTINO_S3/entradas/$DEM_SHA256"
fi
comprobar "$OSM_SHA256" entradas/osm.pbf
comprobar "$DEM_SHA256" entradas/dem.tif
for g in $GTFS; do # feed_id=sha256
  copiar "$DESTINO_S3/entradas/${g#*=}" "entradas/${g%%=*}.gtfs.zip"
  comprobar "${g#*=}" "entradas/${g%%=*}.gtfs.zip"
done
copiar "$G/build-config.json" build-config.json

docker run --rm -e JAVA_TOOL_OPTIONS="-Xmx$HEAP" -v /opt/grafo:/var/opentripplanner "$OTP_IMAGE" --build --save
sha256sum graph.obj > graph.obj.sha256
copiar graph.obj "$G/graph.obj"
copiar graph.obj.sha256 "$G/graph.obj.sha256"
