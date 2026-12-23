# Prueba de concepto: motor de rutas, mapa y trafico

**Terminada el 2026-12-23. Resultado y decisiones propuestas: [CONCLUSION.md](CONCLUSION.md).** Lo de abajo es el registro de las pruebas.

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
| `scripts/` | Generacion de fixtures (`generar_gtfs_t2.py`), evaluacion de las pruebas (`evaluar_t1.py`, `evaluar_t2.py`, `evaluar_viajes.py`, `evaluar_via_exclusion.py`, `medir_concurrencia.py`, `probar_clave_google.py`, `probar_trafico_google.py`) y analisis de datos del mapa (`analizar_datos_mapa.py`, con su imagen en `datos_mapa/`); despues T14 contra OTP y contra Google |
| `resultados/` | Resumen por prueba (versionado). De los viajes solo quedan la linea base, la referencia con ColombiaTransit, las dos corridas vigentes con fuentes oficiales y la de AWS. `trafico-google.md`: si Google tiene trafico en las vias de la zona. `via-exclusion.md`: puntos intermedios y paradas cerradas. Lo crudo va en `resultados/crudo/` (no versionado) |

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
| 2. Viajes reales | T14, T11 (cobertura) | Cobertura real de OTP y de Google en la zona piloto; p95 del tiempo de planificacion (meta del §3 de [motor-rutas-gtfs.md](../../docs/motor-rutas-gtfs.md): menos de 3 s); `via` y exclusion de paradas por solicitud | Un conjunto de viajes en `viajes/`, consultado en OTP local y en Google | Ejecutado 2026-12-22 y 23, revisado con datos ([veredictos](resultados/revision-viajes.md)), falta confirmacion de alguien de la zona. Con el GTFS del Metro corregido y un segundo intento de 60 min, 19/26 sin silla (12 correctas, 7 dudosas) ([hallazgos y tabla por perfil](viajes/README.md)). Google cubre 26/26. OTP sin silla: 15/26 con Metro y alimentadoras ([resultado](resultados/viajes.md)), 18/26 con buses de fuentes oficiales ([resultado](resultados/viajes-oficial-costos.md)) y 21/26 con el GTFS comunitario de ColombiaTransit ([resultado](resultados/viajes-colectivos.md)). En silla: 0/26 con el filtro estricto; con `costos` y fuentes oficiales, 16/26 pero p95 de 39 s, o 14/26 y p95 de 1,7 s con ventana de 10 min ([resultado](resultados/viajes-oficial-costos-ventana10.md)) Puntos intermedios: funcionan, tambien en silla. Excluir paradas: OTP no lo permite; descartar y volver a consultar sin esas rutas resuelve 92 % de los cierres simulados sin silla y 91 % en silla ([resultado](resultados/via-exclusion.md)) |
| 3. OTP en AWS | T3, T5 | Arranque con el grafo guardado en S3; memoria, arranque y costo en EC2 | Despliegue definitivo de [`infra/otp`](../../infra/otp/README.md), medido por el tunel (ver abajo) | Ejecutado 2026-12-22 (resultados abajo). T3 cumple: listo en 95 s. T5: `c7a.large` para el piloto (en silla, p95 de 1,5 s con una consulta y 1,8 s con dos a la vez); `t3.medium` para desarrollo |
| 4. Revision de documentos | T13, T11 (SKU, terminos y confirmaciones), T4 | Estabilidad de la API y actividad de OTP y MOTIS; precios y terminos de Google; frecuencias y flujo config-import-server de MOTIS | Lectura de repositorios, precios y terminos, sin codigo. T4 solo se monta si se elige MOTIS (la unica razon era la pendiente por usuario de T1) | Ejecutado 2026-12-22 ([hallazgos](documentos/README.md)). OTP y MOTIS activos. MOTIS no usa la pendiente al caminar ni en silla: no se monta. Google asequible, pero sin voz sintetizada, sin mapa OSM al lado y sin cache de tiempos. Tiene trafico en vivo en las cinco vias probadas de la zona piloto, solo para carro ([resultado](resultados/trafico-google.md)). Falta confirmar el SKU en la factura y dos preguntas a Google |

### Grupo 3: resultado de T3 y T5 (2026-12-22)

OTP 2.8.1 con el grafo `piloto-3b3e43f38c4f`, heap de 2 GB, `us-east-1`. Es el grafo anterior a corregir
el GTFS del Metro (hoy `piloto-def538d00dce`, mismo tamano); los tiempos no se repitieron en AWS.

**T3, arranque: cumple.** El grafo se queda en S3; no hace falta empaquetarlo en la imagen.

| Etapa | Segundos |
|---|---|
| Encender e iniciar el script | 16 |
| Instalar Docker | 33 |
| Descargar imagenes | 18 |
| Descargar el grafo de S3 (88 MB) | 5 |
| Cargar el grafo y responder | 23 |
| **Total desde el arranque** | **95** |

Construir el grafo en la EC2 temporal (`t3.large`) tardo 11,4 min, de los cuales OTP uso 7,5. Al reiniciar o cambiar de
instancia, con todo ya descargado, OTP responde a los 20 a 24 s de encender (medido en `c7i.large` y `c7a.large`).

**T5, tiempo: `c7a.large` para el piloto, `t3.medium` para desarrollo** (la que queda desplegada). p95 de 26 viajes en silla con ventana de 10 min, medido dentro de la EC2
(sin tunel) y con OTP ya en uso. Con 1 y 2 consultas, rango de 3 corridas en `t3.medium` y 2 en las `c7`; con
4 y 8, una sola corrida:

| Consultas a la vez | `t3.medium` | `c7i.large` | **`c7a.large`** | Local (2 CPU) |
|---|---|---|---|---|
| 1 | 2,9 a 3,4 s | 1,6 a 1,7 s | **1,5 s** | 1,7 s |
| 2 | 5,2 a 5,8 s | 3,0 a 3,3 s | **1,7 a 1,8 s** | 2,8 s |
| 4 | 10,2 s | 5,6 s | **3,4 s** | 4,5 s |
| 8 | 12,5 s | 7,4 s | **4,5 s** | 9,0 s |
| Mediana con 1 consulta | 0,6 s | 0,3 s | 0,2 s | |
| Mediana con 8 consultas | 5,4 s | 3,3 s | 1,9 s | |
| Consultas por segundo, maximo | 1,2 | 2,1 | **3,6** | |
| Nucleos fisicos | 1 | 1 | **2** | |
| USD al mes, encendida siempre | 36 | 70 | **80** | |

- **El limite es la CPU** (llega al 200 %). Las tres tienen 2 vCPU, pero solo en la `c7a` son dos nucleos.
- **Memoria: sobra.** 1,0 GB en reposo y hasta 1,9 GB bajo carga, de 3,7.
- La `t3` casi agoto sus creditos de CPU en unos minutos de carga; las `c7` no los usan.
- Cobertura identica a la local, viaje por viaje, en `t3.medium` ([resultado](resultados/viajes-piloto-piloto-ventana10-aws-t3-medium.md))
  y en `c7a.large`: 15/26 y 14/26. Sin silla, p95 de 0,45 s y 0,27 s, con el tunel incluido.
- Costo: 730 h con precios de Vantage consultados el 2026-12-22 (0,0416, 0,0893 y 0,1026 USD/h) mas unos USD 5
  de disco e IP; por confirmar en la calculadora de AWS. El limite de USD 110-140 cubre toda la plataforma.
- El laboratorio nego la `c6i.xlarge`; la `r6i.xlarge` de la arquitectura, del mismo tamano, no se probo y ademas
  su memoria sobraria.

**Escalar:** primero vertical, porque una consulta la atiende una sola maquina. Una segunda instancia con balanceador
tiene sentido si son frecuentes cuatro o mas consultas en silla a la vez, o si no se admiten caidas.

**Repetir la medicion**, con `./infra/otp/desplegar.sh tunel` abierto en otra terminal:

```cmd
py poc\routing\scripts\evaluar_viajes.py --url http://127.0.0.1:18090 --etiqueta aws-<instancia> --perfil piloto --variante piloto --ventana 10 --sin-google
py poc\routing\scripts\medir_concurrencia.py --url http://127.0.0.1:18090
```

Tras un reinicio, correr antes una pasada de prueba y descartarla: las primeras consultas son mas lentas.
`./infra/otp/desplegar.sh registro` da los tiempos de arranque y la memoria.

### Fuera de la PoC del motor

Se registran aqui solo para seguirlas; las resuelve otro modulo o persona.

| ID | Que valida | Quien lo resuelve | Estado |
|---|---|---|---|
| T6 | TripUpdates asociados por `trip_id` y `stop_id` al GTFS | Monitoreo e ingesta | Pendiente |
| T8 | Ascensores y pathways del Metro y su estado en tiempo real | Solicitud de datos al Metro (su GTFS no trae `pathways.txt` ni `levels.txt`) | Pendiente |
| T10 (lectores de pantalla) | Mapa usable con lectores de pantalla | App movil, cuando exista la capa de mapa | Pendiente |
| T12 | Origen de las alertas de accesibilidad | Reunion con operadores | Pendiente |
