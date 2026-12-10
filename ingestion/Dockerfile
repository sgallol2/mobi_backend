# Ingesta de telemetria (CLI). Replica local de la Lambda: mismo paquete, otro punto de entrada.
# Contexto de build: la raiz del backend (necesita libs/contracts/proto).

# 1. Codigo generado de los contratos (gen_proto.py necesita grpcio-tools solo aqui).
FROM python:3.13-slim AS contracts
WORKDIR /app
RUN pip install --no-cache-dir grpcio-tools==1.86.0
COPY libs/contracts/proto ./libs/contracts/proto
COPY ingestion/scripts/gen_proto.py ./ingestion/scripts/gen_proto.py
COPY ingestion/infrastructure/contracts/__init__.py ./ingestion/infrastructure/contracts/__init__.py
RUN python ingestion/scripts/gen_proto.py

# 2. Imagen final: dependencias de ejecucion (las mismas de la Lambda) + paquete + contratos.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY ingestion/requirements.txt ./ingestion/requirements.txt
RUN pip install --no-cache-dir -r ingestion/requirements.txt
COPY ingestion ./ingestion
COPY --from=contracts /app/ingestion/infrastructure/contracts ./ingestion/infrastructure/contracts
# data/raw y data/gtfs llegan como volumenes de solo lectura; data/trabajo es un volumen propio.
RUN useradd --create-home --uid 1000 app \
 && mkdir -p ingestion/data/trabajo \
 && chown -R app:app ingestion/data
USER app
ENTRYPOINT ["python", "-m", "ingestion"]
CMD ["--help"]
