# Prueba de concepto: motor de rutas, mapa y trafico

Pruebas T1 a T14 del documento *Resumen alternativas de mapa, rutas y trafico (A, B y C)*,
seccion 6. Esta carpeta es **desechable**: solo guarda lo propio de las pruebas del motor de rutas
y de Google. Lo que sobrevive a la prueba vive desde el inicio en su lugar definitivo:

| Pieza reutilizable | Donde vive |
|---|---|
| Versiones fijadas de OTP, OSM, DEM y GTFS | [`infra/otp/versions.json`](../../infra/otp/versions.json) |
| Configuracion de OTP (`build-config`, `router-config`, `otp-config`) | [`infra/otp/config/`](../../infra/otp/config/) |
| Motor de rutas de la aplicacion: despliegue en EC2, grafo compartido y guia para el backend | [`infra/otp/`](../../infra/otp/README.md) |
| OTP en local para el backend | Servicio `otp` de `docker-compose.yml` (perfil `routing`) |
| Construir el grafo en AWS y descargarlo | [`ingestion/tools/routing_data/grafo_compartido.py`](../../ingestion/tools/routing_data/) |
| Descarga, recorte y verificacion de OSM, DEM y GTFS; registro de GTFS descargados a mano | [`ingestion/tools/routing_data/`](../../ingestion/tools/routing_data/) |
| OTP en local (Docker) con las entradas fijadas; perfiles de grafo | `ingestion/tools/routing_data/otp_local.py`, [`infra/otp/perfiles/`](../../infra/otp/perfiles/) |
| GTFS de las alimentadoras (041, 022, 023, 024, 042) desde sus KML | [`ingestion/tools/gtfs_alimentadoras/`](../../ingestion/tools/gtfs_alimentadoras/) |
| GTFS del Metro con calendario extendido y festivos | [`ingestion/tools/gtfs_metro/`](../../ingestion/tools/gtfs_metro/) |
| GTFS de 31 rutas de bus con recorridos oficiales y horario observado, legal o supuesto | [`ingestion/tools/gtfs_buses_oficiales/`](../../ingestion/tools/gtfs_buses_oficiales/) |
| Cliente del motor (si T1 y T2 pasan) | `src/modules/journeys/` (puerto `RoutingEnginePort`, adaptador `infrastructure/adapters/otp/`) |
| Cliente de Google Routes (si T11 y T14 lo aprueban) | `src/modules/journeys/infrastructure/adapters/google-routes/` |

Las consultas `.graphql` que funcionen se mueven al adaptador de OTP al integrar.

## Estructura

| Carpeta | Contenido |
|---|---|
| `fixtures/` | Diseno de cada prueba con sus casos y resultados esperados, escritos antes de correr OTP. T1: variantes de `router-config` sobre el grafo real. T2: GTFS sintetico con paradas y viajes accesibles, no accesibles y desconocidos (`1`, `2`, `0`) sobre la ruta 041 |
| `viajes/` | Viajes reales de la zona piloto para T14 (`origen, destino, hora, fuente`) |
| `documentos/` | Grupo 4: actividad de OTP y MOTIS, precios y terminos de Google |
| `queries/` | Consultas GraphQL de OTP (`t1-plan.graphql`, `t2-plan.graphql`; despues T7, T14) |
| `scripts/` | Generacion de fixtures (`generar_gtfs_t2.py`), evaluacion de las pruebas (`evaluar_t1.py`, `evaluar_t2.py`, `evaluar_viajes.py`, `medir_concurrencia.py`, `probar_clave_google.py`) y analisis de datos del mapa (`analizar_datos_mapa.py`, con su imagen en `datos_mapa/`); despues T14 contra OTP y contra Google |
| `resultados/` | Resumen por prueba (versionado). De los viajes solo quedan la linea base, la referencia con ColombiaTransit, las dos corridas vigentes con fuentes oficiales y la de AWS. Lo crudo va en `resultados/crudo/` (no versionado) |

**Google:** no se guardan respuestas de Routes API (politica de cache). Solo la solicitud y la
evaluacion propia (si cubre el viaje y si hay consenso).

## Registro de pruebas

Las 14 pruebas de la seccion 6, agrupadas para ejecutarlas juntas cuando comparten datos o
despliegue. Solo se ejecuta una prueba si su resultado cambia una decision.

### En que consiste cada prueba

"Fuera": la resuelve otro modulo o persona. A y B son las alternativas de mapa y trafico del documento.

| ID | Que valida | Que se decide con el resultado | Donde se resuelve |
|---|---|---|---|
| T1 | OTP acepta perfiles de accesibilidad distintos por solicitud, o solo uno fijo en el servidor | Si hace falta mas de un perfil: varias instancias o MOTIS | Ejecutada |
| T2 | El filtro de accesibilidad se aplica a los tramos de transporte publico | Si no filtra: reglas propias o descartar OTP | Ejecutada |
| T3 | Arranque de OTP con el grafo guardado en S3 | Si es lento: empaquetar el grafo en la imagen | Grupo 3 |
| T4 | MOTIS: frecuencias y flujo config-import-server | Si falla: MOTIS deja de ser alternativa | Grupo 4 |
| T5 | Memoria, arranque y costo de OTP en EC2 (el documento decia ECS; la arquitectura v5 lo reemplazo por Docker en EC2) | Si pasa de USD 110-140 al mes: reducir la instancia o el grafo (MOTIS quedo descartado) | Grupo 3 |
| T6 | Los `TripUpdates` se asocian por `trip_id` y `stop_id` al GTFS | Si no: ajustar Monitoreo o usar solo `VehiclePosition` | Fuera |
| T7 | Calidad de las pendientes con el DEM de Medellin | Si es pobre: buscar otro DEM | Grupo 1 |
| T8 | Ascensores y pathways: datos y estado en tiempo real | Si no hay estado: comunicarlo como desconocido | Fuera |
| T9 | Cobertura en OSM de etiquetas de accesibilidad visual | Si es baja: relevamiento propio | Grupo 1 |
| T10 | Calidad de aceras y cruces en OSM, y mapa usable con lectores de pantalla | Si falla: ajustar la capa de mapa | Grupo 1 (datos); lectores, fuera |
| T11 | Google: SKU, cobertura en Medellin, terminos y dos confirmaciones (ETA en texto junto a un mapa OSM; cache corto compartido) | Si no cubre o es costoso: A sin trafico de Google. Sin confirmacion: B condicionada | Grupo 2 (cobertura) y 4 |
| T12 | Origen de las alertas de accesibilidad | Si no existe: modelo propio de alertas | Fuera |
| T13 | Estabilidad de la API y actividad de OTP y MOTIS | Si hay senales de abandono: planificar migracion | Grupo 4 |
| T14 | Que fraccion de viajes reales resuelven OTP con nuestro GTFS y Google, y donde falla cada uno | Si OTP cubre poco: ampliar el GTFS o aceptar a Google como respaldo, sin accesibilidad verificada | Grupo 2 |

### Ejecutadas

| ID | Que valida | Estado | Versiones (`versions.json`) | Resultado | Decision |
|---|---|---|---|---|---|
| T1 | Perfiles de accesibilidad por solicitud o fijos en el servidor | Ejecutada 2026-12-18 ([resultado](resultados/t1.md), [hallazgos](fixtures/t1/README.md#resultado-2026-12-18-otp-281)) | OTP 2.8.1, OSM 2026-12-01, DEM Copernicus, GTFS `metro-2025-ext-2026.12.0` y `alimentadoras-kml-2026.12.0` | Por solicitud: silla si/no, velocidad de caminata, transbordos maximos y tiempo de transbordo, con perfiles distintos en paralelo en un servidor. Solo en `router-config` (reinicio de 11-15 s): que tan estricto es el filtro de accesibilidad y la pendiente maxima. 6/7 (A1 falla por un umbral mal calibrado, no por OTP). Con los datos actuales y el filtro por defecto, en silla no hay transporte publico | Por decidir: la pendiente es por usuario en el modelo y por servidor en OTP (post-proceso, una instancia por rango o MOTIS); completar `wheelchair_accessible` del Metro o usar costos |
| T2 | Filtro de accesibilidad en tramos de transporte publico | Ejecutada 2026-12-18 ([resultado](resultados/t2.md), [hallazgos](fixtures/gtfs-t2/README.md#resultado-2026-12-18-otp-281)) | OTP 2.8.1, OSM 2026-12-01, sin DEM, GTFS `t2-sintetico-2026.12.0` | OTP filtra paradas y viajes: 17/17 por coordenada en estricto y costos. Con una parada no accesible como `stopLocation`, estricto no devuelve nada; costos admite viajes no accesibles si no hay otro | Por decidir: cumple el criterio (no hace falta descartar OTP). Propuesta: consultar por coordenadas y marcar en el post-proceso los tramos no accesibles |

### Por grupo

En el orden sugerido (el 4 se adelanto al 3 porque no cuesta nada):

| Grupo | Pruebas | Que valida | Como se ejecuta | Estado |
|---|---|---|---|---|
| 1. Calidad de datos del mapa | T7, T9, T10 (datos) | Pendientes con el DEM; cobertura de etiquetas de accesibilidad visual; aceras y cruces en OSM | `scripts/analizar_datos_mapa.py` sobre el OSM y el DEM fijados, en una franja de 400 m alrededor de las alimentadoras | Ejecutado 2026-12-18 ([resultado](resultados/datos-mapa.md), [hallazgos](fixtures/datos-mapa/README.md#resultado-2026-12-18)). T7 pobre segun el criterio pero con referencia debil (`incline` de OSM). Comparado con FABDEM: igual frente a OSM (se queda Copernicus), pero los dos DEM discrepan en 13 % de las calles respecto a 8,3 %: falta la muestra de campo en esos tramos. T9 baja (tactil 11 %, sonoro 13 %, bordillo 2 %): relevamiento propio. T10 aceras baja (29 %), cruces 59 % |
| 2. Viajes reales | T14, T11 (cobertura) | Cobertura real de OTP y de Google en la zona piloto; p95 del tiempo de planificacion (meta del §3 de [motor-rutas-gtfs.md](../../docs/motor-rutas-gtfs.md): menos de 3 s); `via` y exclusion de paradas por solicitud | Un conjunto de viajes en `viajes/`, consultado en OTP local y en Google | Ejecutado 2026-12-22, falta la revision humana ([hallazgos y tabla por perfil](viajes/README.md)). Google cubre 26/26. OTP sin silla: 15/26 con Metro y alimentadoras ([resultado](resultados/viajes.md)), 18/26 con buses de fuentes oficiales ([resultado](resultados/viajes-oficial-costos.md)) y 21/26 con el GTFS comunitario de ColombiaTransit ([resultado](resultados/viajes-colectivos.md)). En silla: 0/26 con el filtro estricto; con `costos` y fuentes oficiales, 16/26 pero p95 de 39 s, o 14/26 y p95 de 1,7 s con ventana de 10 min ([resultado](resultados/viajes-oficial-costos-ventana10.md)) |
| 3. OTP en AWS | T3, T5 | Arranque con el grafo guardado en S3; memoria, arranque y costo en EC2 | Despliegue definitivo de [`infra/otp`](../../infra/otp/README.md), medido por el tunel (ver abajo) | Ejecutado 2026-12-22 en una `t3.medium` (resultados abajo). T3 cumple: listo en 95 s. T5: memoria y costo cumplen; el tiempo queda en el limite con una consulta en silla y no cumple con dos a la vez. Falta elegir la instancia |
| 4. Revision de documentos | T13, T11 (SKU, terminos y confirmaciones), T4 | Estabilidad de la API y actividad de OTP y MOTIS; precios y terminos de Google; frecuencias y flujo config-import-server de MOTIS | Lectura de repositorios, precios y terminos, sin codigo. T4 solo se monta si se elige MOTIS (la unica razon era la pendiente por usuario de T1) | Ejecutado 2026-12-22 ([hallazgos](documentos/README.md)). OTP y MOTIS activos. MOTIS no usa la pendiente al caminar ni en silla: no se monta. Google asequible, pero sin voz sintetizada, sin mapa OSM al lado y sin cache de tiempos. Falta confirmar el SKU en la factura y dos preguntas a Google |

### Grupo 3: resultado de T3 y T5 (2026-12-22)

OTP 2.8.1 con el grafo `piloto-3b3e43f38c4f`, heap de 2 GB, `us-east-1`.

**T3, arranque: cumple.** El grafo se queda en S3; no hace falta empaquetarlo en la imagen.

| Etapa | Segundos |
|---|---|
| Encender e iniciar el script | 16 |
| Instalar Docker | 33 |
| Descargar imagenes | 18 |
| Descargar el grafo de S3 (88 MB) | 5 |
| Cargar el grafo y responder | 23 |
| **Total desde el arranque** | **95** |

Construir el grafo en la EC2 temporal (`t3.large`) tardo 11,4 min, de los cuales OTP uso 7,5.

**T5, tiempo con 26 viajes en silla y ventana de 10 min**, medido dentro de la EC2 (sin tunel):

| Consultas a la vez | p95 en `t3.medium` | p95 en local (2 CPU) |
|---|---|---|
| 1 | 2,9 a 3,4 s (3 corridas) | 1,7 s |
| 2 | 5,2 a 5,8 s (3 corridas) | 2,8 s |
| 4 | 10,2 s | 4,5 s |
| 8 | 12,5 s | 9,0 s |

- Cobertura identica a la local, viaje por viaje: 15/26 y 14/26 ([resultado](resultados/viajes-piloto-piloto-ventana10-aws-t3-medium.md)).
  Sin silla, p95 de 0,45 s con el tunel incluido.
- **Memoria: sobra.** 1,0 GB en reposo y 1,5 GB bajo carga, de 3,7. **El limite es la CPU** (llega al 200 %).
- La `t3` casi agoto sus creditos de CPU en unos minutos de carga; con uso sostenido AWS cobra el excedente.
- Costo estimado encendida todo el mes, con precios de lista **por confirmar**: `t3.medium` unos USD 35 con
  disco e IP; `c6i.large` o `c7i.large` (2 CPU sin creditos) unos USD 70. Ambos bajo el limite de USD 110-140,
  que cubre toda la plataforma.

**Decision pendiente:** la instancia. La `t3.medium` sirve para desarrollar. Para el piloto conviene medir una
`c7i.large`, que el laboratorio permite (las `xlarge` no, asi que la `r6i.xlarge` de la arquitectura no se
puede usar alli). Otras salidas: ventana de 5 min en silla, o una segunda instancia.

**Repetir la medicion**, con `./infra/otp/desplegar.sh tunel` abierto en otra terminal:

```cmd
py poc\routing\scripts\evaluar_viajes.py --url http://127.0.0.1:18090 --etiqueta aws-<instancia> --perfil piloto --variante piloto --ventana 10 --sin-google
py poc\routing\scripts\medir_concurrencia.py --url http://127.0.0.1:18090
```

`./infra/otp/desplegar.sh registro` da los tiempos de arranque y la memoria.

### Fuera de la PoC del motor

Se registran aqui solo para seguirlas; las resuelve otro modulo o persona.

| ID | Que valida | Quien lo resuelve | Estado |
|---|---|---|---|
| T6 | TripUpdates asociados por `trip_id` y `stop_id` al GTFS | Monitoreo e ingesta | Pendiente |
| T8 | Ascensores y pathways del Metro y su estado en tiempo real | Solicitud de datos al Metro (su GTFS no trae `pathways.txt` ni `levels.txt`) | Pendiente |
| T10 (lectores de pantalla) | Mapa usable con lectores de pantalla | App movil, cuando exista la capa de mapa | Pendiente |
| T12 | Origen de las alertas de accesibilidad | Reunion con operadores | Pendiente |
