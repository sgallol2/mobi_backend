"""
Prueba la clave de Google Routes API con un solo viaje (V07: Santa Cruz -> C.C. Santafe, manana a
las 07:30) y muestra solo si funciono, la duracion y las lineas. No imprime la clave ni guarda la
respuesta (politica de cache de Google).

La clave se toma de la variable de entorno GOOGLE_ROUTES_API_KEY o, si no esta, de la linea
GOOGLE_ROUTES_API_KEY=... del archivo mobi_backend/.env (excluido de git).

Uso (desde mobi_backend):
  py poc\\routing\\scripts\\probar_clave_google.py
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[3]
URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
CAMPOS = "routes.duration,routes.legs.steps.travelMode,routes.legs.steps.transitDetails.transitLine.nameShort,routes.legs.steps.transitDetails.transitLine.name"


def leer_clave() -> str | None:
    clave = os.environ.get("GOOGLE_ROUTES_API_KEY")
    if clave:
        return clave.strip()
    env = REPO_DIR / ".env"
    if env.exists():
        for linea in env.read_text(encoding="utf-8").splitlines():
            if linea.strip().startswith("GOOGLE_ROUTES_API_KEY="):
                return linea.split("=", 1)[1].strip().strip('"')
    return None


def main() -> None:
    clave = leer_clave()
    if not clave:
        sys.exit("No encontre la clave: define GOOGLE_ROUTES_API_KEY o agregala a mobi_backend/.env")
    manana = date.today() + timedelta(days=1)
    cuerpo = {
        "origin": {"location": {"latLng": {"latitude": 6.303258, "longitude": -75.549158}}},
        "destination": {"location": {"latLng": {"latitude": 6.196401, "longitude": -75.574035}}},
        "travelMode": "TRANSIT",
        "departureTime": f"{manana.isoformat()}T07:30:00-05:00",
        "languageCode": "es",
    }
    req = urllib.request.Request(URL, data=json.dumps(cuerpo).encode(), method="POST", headers={
        "Content-Type": "application/json", "X-Goog-Api-Key": clave, "X-Goog-FieldMask": CAMPOS})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            datos = json.load(r)
    except urllib.error.HTTPError as e:
        error = json.load(e).get("error", {})
        print(f"La clave NO funciono (HTTP {e.code}, {error.get('status')}): {error.get('message', '')[:300]}")
        sys.exit(1)

    rutas = datos.get("routes", [])
    if not rutas:
        print("La clave funciona, pero Google no devolvio rutas para este viaje.")
        return
    print(f"La clave funciona. Viaje de prueba Santa Cruz -> C.C. Santafe, {manana} 07:30:")
    for i, ruta in enumerate(rutas, 1):
        lineas = [s["transitDetails"]["transitLine"].get("nameShort") or s["transitDetails"]["transitLine"].get("name", "?")
                  for leg in ruta.get("legs", []) for s in leg.get("steps", []) if s.get("travelMode") == "TRANSIT"]
        minutos = round(int(ruta["duration"].rstrip("s")) / 60)
        print(f"  ruta {i}: {minutos} min, lineas: {' -> '.join(lineas) or 'solo a pie'}")


if __name__ == "__main__":
    main()
