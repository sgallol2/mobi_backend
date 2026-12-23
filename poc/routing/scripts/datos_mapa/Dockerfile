# Entorno del analisis de datos del mapa (grupo 1: T7, T9, T10). pyosmium, rasterio y pyproj
# traen sus bibliotecas en las ruedas (salvo expat, para pyosmium); se usa Docker porque Windows bloquea las DLL de pyproj.
#
#   docker build -t mobi-datos-mapa poc/routing/scripts/datos_mapa
FROM python:3.13-slim
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends libexpat1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
WORKDIR /repo
