# Photon (geocodificador sobre OpenStreetMap) para desarrollo local.
FROM eclipse-temurin:21-jre
RUN apt-get update && apt-get install -y --no-install-recommends curl zstd && rm -rf /var/lib/apt/lists/*
# Con redes lentas la descarga se corta: cada intento reanuda donde quedo (-C -).
RUN for i in $(seq 30); do \
      curl -fL -C - -o /opt/photon.jar https://github.com/komoot/photon/releases/download/1.3.0/photon-1.3.0.jar && break; \
      sleep 5; \
    done \
    && echo "a89707c0045e4807b2a1180e132e68e108d998709f48b6c94b98a6e281f571a5  /opt/photon.jar" | sha256sum -c -
COPY --chmod=755 entrypoint.sh /entrypoint.sh
ENV PHOTON_DUMP_URL=https://download1.graphhopper.com/public/south-america/colombia/photon-dump-colombia-1.0-latest.jsonl.zst
WORKDIR /data
EXPOSE 2322
ENTRYPOINT ["/entrypoint.sh"]
