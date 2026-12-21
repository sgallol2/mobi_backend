# Resultado del grupo 1: calidad de datos del mapa (T7, T9, T10 datos)

Generado por `scripts/analizar_datos_mapa.py`; no editar a mano. Diseno, metricas y umbrales en
[fixtures/datos-mapa](../fixtures/datos-mapa/README.md).

- Corrida: 2026-12-21 15:19 UTC
- OSM: 2026-12-01 (`5ca7cb3bc712`); DEM fijado: `Copernicus_DSM_COG_10_N06_00_W076_00_DEM`; candidato: `fabdem-v1-2` (`1ded19406d21`)
- Zona piloto: franja de 400 m alrededor de los recorridos de `alimentadoras-kml-2026.12.0` (16.5 km2)

## T7: pendientes con el DEM

Referencia: 95 vias de OSM con `incline` numerico de al menos 30 m (todo el extracto, sin puentes ni tuneles).

| Metrica | `copernicus (fijado)` | `fabdem-v1-2` | Criterio |
|---|---|---|---|
| Mediana del error absoluto | 3.8 pp | 3.7 pp | <= 3 pp |
| Percentil 90 del error | 12.0 pp | 14.0 pp | |
| Mismo lado de 8.3 % | 91 % | 88 % | >= 80 % |
| Pendiente mediana en las vias con `incline=0` | 2.4 % | 2.4 % | (comparacion) |
| Error mediano en las demas vias | 6.4 pp | 6.2 pp | |
| Mismo sentido (subida o bajada) | 56 % | 56 % | No interpretable: solo 2 etiquetas traen signo negativo |
| **Veredicto T7** | **pobre** | **pobre** | |

47 de las 95 vias de referencia tienen `incline=0`; las demas son estimaciones redondas (20 %, 30 %).

Observado con `copernicus (fijado)`: en la zona piloto (305.3 km de calles en tramos de al menos 30 m), 49 % de la longitud por encima de 5 %, 34 % de la longitud por encima de 8.3 %, 2 % de la longitud por encima de 25 %.
Observado con `fabdem-v1-2`: en la zona piloto (305.3 km de calles en tramos de al menos 30 m), 41 % de la longitud por encima de 5 %, 29 % de la longitud por encima de 8.3 %, 2 % de la longitud por encima de 25 %.

### Comparacion entre DEM

| Candidato | Mejora del error | Mejora en vias planas | Baja del acuerdo en 8,3 % | Calles que cambian de lado de 8,3 % | Diferencia mediana entre DEM | Decision |
|---|---|---|---|---|---|---|
| `fabdem-v1-2` | 0.1 pp | 0.0 pp | 3 puntos | 13 % | 1.8 pp | **se queda copernicus (fijado): fabdem-v1-2 no mejora lo suficiente** |

Criterio: reemplaza si mejora al menos 1 pp el error o las vias planas sin bajar mas de 5 puntos el acuerdo; si menos de 5 % de las calles cambia de lado de 8,3 %, se queda el fijado.

## T9: etiquetas de accesibilidad visual

| Etiqueta | Zona piloto | Valle de Aburra | Veredicto (zona, minimo 50 %) |
|---|---|---|---|
| `tactile_paving` | 11 % de 1671 cruces | 6 % de 9565 cruces | **baja** |
| `traffic_signals:sound` | 13 % de 1117 semaforos | 9 % de 4190 semaforos | **baja** |
| `kerb` | 2 % de 1671 cruces | 2 % de 9565 cruces | **baja** |

La cobertura mide si la etiqueta existe, no si es correcta (eso necesita la muestra de campo).

## T10 (datos): aceras y cruces

| Metrica | Zona piloto | Valle de Aburra | Veredicto (zona, minimo 50 %) |
|---|---|---|---|
| Longitud de calles con informacion de acera | 29 % de 332.3 km | 7 % de 10155.0 km | **baja** |
| Intersecciones con calle principal y cruce a <= 30 m | 59 % de 1503 | 37 % de 15347 | **aceptable** |

Aceras mapeadas aparte en la zona: 529; con `width` 0 %, `surface` 27 %, `smoothness` 1 %.
