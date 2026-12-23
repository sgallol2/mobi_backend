#!/bin/bash
# Importa el volcado la primera vez (queda en el volumen /data) y sirve la API en :2322.
set -euo pipefail

if [ ! -f /data/.imported ]; then
  rm -rf /data/photon_data
  for i in $(seq 30); do
    curl -fsSL -C - -o /tmp/dump.jsonl.zst "$PHOTON_DUMP_URL" && break
    sleep 5
  done
  md5=$(curl -fsSL "$PHOTON_DUMP_URL.md5" | cut -d' ' -f1)
  echo "$md5  /tmp/dump.jsonl.zst" | md5sum -c -
  zstd --stdout -d /tmp/dump.jsonl.zst \
    | java -jar /opt/photon.jar import -import-file - -data-dir /data -languages es
  rm /tmp/dump.jsonl.zst
  touch /data/.imported
fi

exec java -jar /opt/photon.jar serve -data-dir /data -listen-ip 0.0.0.0 -default-language es
