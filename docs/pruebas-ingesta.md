# Pruebas y mediciones de la ingesta

Resultados de las pruebas de rendimiento de la ingesta de telemetria. El diseño y las decisiones que se apoyan en ellas estan en [eventos-kafka.md](eventos-kafka.md) (seccion 5.8 para el receptor y 6.1 para el normalizador); la verificacion funcional de cada pieza, en [ingestion/README.md](../ingestion/README.md) e [infra/ingestion/README.md](../infra/ingestion/README.md).

| Prueba | Fecha | Donde | Resultado principal |
|---|---|---|---|
| 1. Capacidad del normalizador | 16 de diciembre de 2026 | Portatil, un nucleo, sin Kafka | ~13.700 mensajes/s |
| 2. Carga del receptor HTTP, local | 18 de diciembre de 2026 | Docker Desktop, receptor limitado a 2 CPU | ~7.500 posiciones/s con lotes de 25; limite de un nucleo |
| 3. Carga del receptor HTTP, AWS | 21 de diciembre de 2026 | EC2 de ingesta (`t3.small`) | Igual que en local; sin errores ni perdidas |

## 1. Capacidad del normalizador

Un nucleo, lotes de 500 mensajes, sin red: **~13.700 mensajes/s** decodificando, validando, emparejando con el GTFS y codificando. Con Kafka real sera algo menos. Escenarios de carga y decision sobre Spark en [eventos-kafka.md](eventos-kafka.md), seccion 6.1.

## 2. Carga del receptor HTTP, local

Generador: `ingestion/scripts/carga_receptor.py` (lazo cerrado: cada conexion envia una solicitud y espera la respuesta). Receptor de produccion (`mobi-ingestion`, un proceso de uvicorn) limitado a 2 CPU y 2 GB como una `t3.small`, Kafka del Compose (un broker, `acks=all`), cuerpos `mobi_json_v1` con `Idempotency-Key` unica y el generador en otro contenedor de la misma red. 20 s por caso tras 3 s de calentamiento, en un portatil con Docker Desktop.

| Posiciones por solicitud | Conexiones | Solicitudes/s | Posiciones/s | p50 / p99 (ms) | CPU |
|---|---|---|---|---|---|
| 1 | 1 | 99 | 99 | 10 / 12 | 41 % |
| 1 | 10 | 440 | 440 | 23 / 29 | 89 % |
| 1 | 100 | 616 | 616 | 154 / 254 | 104 % |
| 25 (como el replay) | 1 | 85 | 2.114 | 12 / 14 | 53 % |
| 25 | 10 | 298 | 7.460 | 32 / 58 | 106 % |
| 25 | 100 | 327 | 8.164 | 301 / 375 | 107 % |
| 500 | 1 | 41 | 20.250 | 24 / 33 | 96 % |
| 500 | 10 | 41 | 20.275 | 245 / 283 | 101 % |
| 1, en 2 replicas de 1 CPU | 2 x 25 | 1.176 | 1.176 | 41 / 74 | 1 CPU c/u |
| 25, en 2 replicas de 1 CPU | 2 x 25 | 583 | 14.580 | 85 / 129 | 1 CPU c/u |

- **Sin errores:** todas las respuestas fueron `202`; en la corrida de control, los offsets de `telemetry.raw` crecieron lo mismo que las respuestas aceptadas. Memoria de 57 a 121 MB.
- **Limite: un nucleo.** El CPU se queda en ~100 % aunque haya dos (un solo proceso de Python); pasado ese punto, mas conexiones solo suben la latencia. Con una conexion, la latencia la fija la confirmacion de Kafka (`linger_ms=5` y `acks=all`), no el lenguaje.
- **Frente a la carga esperada** ([eventos-kafka.md](eventos-kafka.md), seccion 6.1): el piloto (~4 posiciones/s) usa menos del 1 % de una instancia. El Valle de Aburra estimado (~600 posiciones/s) cabe con lotes de 25 (unas 24 solicitudes/s); solo si cada bus enviara cada posicion por separado se llegaria al limite de una instancia.
- **Escala horizontal:** dos replicas de un nucleo dan casi el doble. Para producirlo, la `Idempotency-Key` y el limite por agencia (hoy en memoria, `memory_stores.py`) deben pasar a un almacen compartido (Redis o DynamoDB), en cualquier lenguaje.

## 3. Carga del receptor HTTP, en la EC2 de ingesta

Pasos en [infra/ingestion/README.md](../infra/ingestion/README.md) ("Prueba de carga del receptor en la EC2"). `t3.small` real (2 vCPU Intel Xeon Platinum 8175M a 2,5 GHz, 2 GB), Kafka en su EC2 por la red privada. Un receptor aparte (`carga-receptor`, sin limite de CPU) escribe en el topic `carga.raw`, para no mezclarse con la telemetria; el generador corre en la misma instancia, junto al receptor, el normalizador, lake-sink y el replay de produccion.

| Posiciones por solicitud | Conexiones | Solicitudes/s | Posiciones/s | p50 / p95 / p99 (ms) |
|---|---|---|---|---|
| 1 | 1 | 94 | 94 | 10 / 14 / 31 |
| 1 | 10 | 529 | 529 | 19 / 22 / 24 |
| 1 | 50 | 743 | 743 | 66 / 85 / 109 |
| 25 | 1 | 83 | 2.075 | 11 / 16 / 35 |
| 25 | 10 | 303 | 7.575 | 32 / 46 / 53 |
| 25 | 50 | 273 | 6.834 | 162 / 331 / 707 |
| 500 | 1 | 34 | 16.900 | 29 / 32 / 34 |
| 500 | 10 | 34 | 17.025 | 292 / 315 / 346 |
| 500 | 50 | 31 | 15.400 | 1.509 / 2.587 / 2.826 |

- **Sin errores y sin perdida:** las 42.476 respuestas medidas fueron `202`; `carga.raw` termino con 49.054 mensajes (la diferencia, ~6.600, son los 3 s de calentamiento de cada caso, que escriben pero no se cuentan). Memoria del receptor: 84 MB.
- **Como en local:** hasta 10 conexiones los numeros son parecidos o mejores que en el portatil (con lotes de 25, ~300 solicitudes/s y ~7.500 posiciones/s en ambos; con posiciones sueltas, 529 contra 440 solicitudes/s). Con 50 conexiones la latencia cola sube mas (p99 de 707 ms con lotes de 25) porque el generador y los demas contenedores comparten los dos vCPU con el receptor; con lotes de 500, el Xeon rinde ~17 % menos por nucleo que el portatil (16.900 contra 20.250 posiciones/s).
- **Todo cayo en una particion** (`carga.raw:2`): la clave es el `source_id` y la prueba uso una sola fuente. Es lo esperado (orden por fuente) y es lo que la seccion 6.1 de [eventos-kafka.md](eventos-kafka.md) propone cambiar (`source_id:vehiculo`) si una agencia grande satura una particion del normalizador.
- **CPU y creditos (CloudWatch, cada 5 min):** la instancia llego a un maximo de 57 % (promedio de los dos vCPU, con el generador incluido) y gasto ~3,2 creditos en los 5 minutos mas intensos, con el saldo entre 4,7 y 6,5. Una `t3.small` gana 24 creditos por hora (20 % de cada vCPU): la recepcion a pleno, un nucleo al 100 %, no es sostenible sin creditos; en modo `unlimited` (el de las `t3` por defecto) no se frena, pero se cobra el exceso. Sostenido dentro de la linea base, una instancia daria del orden del 40 % de lo medido (estimado: ~3.000 posiciones/s con lotes de 25), cinco veces la carga estimada del Valle de Aburra.
- **No cubierto:** ALB, TLS e internet entre la agencia y el receptor; con el ALB, la latencia de red se suma a la de la tabla.
