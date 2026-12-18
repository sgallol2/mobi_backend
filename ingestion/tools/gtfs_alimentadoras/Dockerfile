# Entorno de las herramientas GTFS de la ingesta (constructor, validador y diagnosticos).
# Sirve donde no se puede usar un entorno virtual local (p. ej. si Windows bloquea las DLL de
# pyproj). Se monta ingestion/ en /ingestion para leer data/ y escribir sus salidas.
#
#   docker build -t mobi-gtfs-tools ingestion/tools/gtfs_alimentadoras
#   docker run --rm -v "%cd%\ingestion:/ingestion" mobi-gtfs-tools python construir_gtfs.py config/feed.json
FROM python:3.13-slim
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
WORKDIR /ingestion/tools/gtfs_alimentadoras
