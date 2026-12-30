# MOBI backend

Backend monolitico modular en NestJS (TypeORM + PostgreSQL). Primera entrega: **usuarios,
autenticacion con Cognito y perfil de accesibilidad con consentimiento**. El modulo de
incidentes solo tiene su frontera reservada.

La arquitectura definitiva (monolito o microservicios) no esta decidida; los modulos estan
separados para poder extraerlos despues. Ver `docs/contract.md` (contrato y decisiones abiertas).

## Requisitos

Node 22, Docker, y (para Cognito) Terraform y AWS CLI con credenciales.

## Arranque local

```cmd
rem Completar COGNITO_* en el archivo .env (ver abajo).
copy .env.example .env
rem Postgres (bases user_incidents y user_incidents_test) y Kafka (localhost:9092).
docker compose up -d
npm install
npm run migration:run
rem http://localhost:3000/health
npm run start:dev
```

> `user_incidents_test` solo se crea la primera vez que se crea el volumen de Postgres. Si el
> volumen ya existia: `docker compose exec postgres createdb -U mobi user_incidents_test`.
>
> Postgres usa la imagen `postgis/postgis:16-3.5` (el esquema `network` necesita PostGIS). Si el volumen se
> creo con `postgres:16`, ver "Cambio a PostGIS" en `docs/motor-rutas-gtfs.md`, seccion 1.1.
>
> `npm run network:gtfs -- <paso>` carga los GTFS en la base (pasos y opciones en esa misma seccion). El mapa
> (`GET /network/...`) y monitoring leen de ahi: sin cargar un GTFS no hay red. Ver `src/modules/network/README.md`.

## Entorno local con Docker

`docker-compose.yml` levanta todo lo necesario para probar el flujo de telemetria sin instalar
Kafka ni Python. Los servicios opcionales van en perfiles:

| Comando | Que levanta |
|---|---|
| `npm run docker:infra` (`docker compose up -d`) | Postgres + Kafka (topics `telemetry.raw`, `telemetry.raw.rejected` y `telemetry.vehicle-position`, 3 particiones). El backend corre en el host con `npm run start:dev` y `KAFKA_BROKERS=localhost:9092` |
| `npm run docker:full` | Lo anterior + `migrate` + `network-init` + `backend` (perfil `app`) + `ingestion-prepare`, `ingestion-receiver`, `ingestion-replay`, `ingestion-normalizer` e `ingestion-lake-sink` (perfil `ingestion`) |
| `docker compose --profile tools up -d kafka-ui` | Kafka UI en http://localhost:8080 (topics, mensajes, lag) |
| `BACKEND_ROLE=api docker compose --profile app --profile worker up -d` | `backend` en rol `api` y `backend-worker` (puerto 3001, solo `/health`) consumiendo, separados como en AWS. En PowerShell: `$env:BACKEND_ROLE="api"` antes del comando |
| `npm run docker:logs` / `npm run docker:down` | Logs del backend y la ingesta / detener todo (los volumenes se conservan) |

```
ingestion-prepare ──► volumen ingestion-trabajo (particiones por hora, checkpoints)
ingestion-replay ──tick cada 60 s, POST──► ingestion-receiver :8081 ──► kafka:29092 telemetry.raw
                                                                                │
ingestion-normalizer ◄──────────────────────────────────────────────────────────┘ ──► telemetry.vehicle-position (y telemetry.raw.rejected)
                                                    │
backend (MonitoringModule) ◄────────────────────────┘ ──► postgres transport_monitoring.vehicle_state
ingestion-lake-sink ◄── los tres topics ──► ingestion/data/lago (raw/ en JSONL.gz, trusted/ en Parquet)
http://localhost:3000/monitoring/gtfs-rt/vehicle-positions.json
```

- **Ingesta**: los mismos contenedores que la EC2 de ingesta de `infra/ingestion`: el receptor HTTP
  (documentacion en http://localhost:8081/docs, puerto `RECEIVER_PORT`), el replay (agencia
  simulada que le envia con una API key de prueba, solo local), el normalizador y lake-sink, con la imagen de
  `ingestion/Dockerfile`. Usa `ingestion/config/replay_041.local.json`, `receptor.local.json`,
  `credenciales.local.json`, `normalizador.local.json`, `fuentes.local.json` y `lake_sink.local.json`; `ingestion/data/raw` y `ingestion/data/gtfs`
  se montan en solo lectura (los CSV crudos no estan versionados: deben existir en el host).
  `INGESTION_TICK_S` cambia el intervalo del replay y `LAKE_SINK_CADA_S` (60 s) el de escritura del
  lago, que queda en `ingestion/data/lago` (no versionado). Un replay puntual:
  `docker compose run --rm ingestion-replay simular --config ingestion/config/replay_041.local.json --desde 2026-12-09T13:45:00-05:00 --hasta 2026-12-09T14:16:00-05:00 --salida kafka`
  (publica directo en `telemetry.raw`, sin el receptor; el normalizador lo traduce).
- **Backend**: toma `COGNITO_*` del `.env` de la raiz; sin el, solo responden las rutas publicas
  (`/health` y el feed). Compose fija `DATABASE_URL` y `KAFKA_BROKERS` para la red
  interna, y `network-init` carga el GTFS de las alimentadoras si la base no lo tiene. Corre en el puerto `BACKEND_PORT` (3000 por defecto): no lo levante a la vez que
  `npm run start:dev`.
- **Roles**: por defecto el backend corre con `APP_ROLE=all` (HTTP, consumidor y tareas en un solo
  proceso). `api` y `worker` reproducen la separacion de AWS; ver
  [docs/architecture.md](docs/architecture.md#roles-del-proceso-app_role).
- **Datos**: los volumenes `pgdata`, `kafka-data` e `ingestion-trabajo` sobreviven a `down`.
  `docker compose down -v` los borra (incluida la base local).
- Las pruebas (`npm test`, `npm run test:e2e`) siguen corriendo en el host contra `localhost:5432`.

## Cognito

```cmd
cd infra/cognito
terraform init
terraform plan
terraform apply
rem Copiar el resultado a .env.
terraform output env_snippet
```

Sin atributos personalizados ni grupos: **el rol vive en la base de datos**. El flag
`enable_dev_auth_flow` (solo desarrollo) permite obtener tokens por CLI:

```cmd
set "POOL=user_pool_id"
set "CLIENT=app_client_id"

aws cognito-idp admin-create-user --user-pool-id %POOL% --username persona@ejemplo.com ^
  --user-attributes Name=email,Value=persona@ejemplo.com Name=email_verified,Value=true ^
  --message-action SUPPRESS
aws cognito-idp admin-set-user-password --user-pool-id %POOL% --username persona@ejemplo.com ^
  --password "Clave-de-prueba01" --permanent

rem El backend valida el ACCESS token.
aws cognito-idp initiate-auth --auth-flow USER_PASSWORD_AUTH --client-id %CLIENT% ^
  --auth-parameters USERNAME=persona@ejemplo.com,PASSWORD=Clave-de-prueba01 ^
  --query "AuthenticationResult.AccessToken" --output text

curl -H "Authorization: Bearer ACCESS_TOKEN" http://localhost:3000/me
```

## Primer administrador

1. La persona inicia sesion y llama a `GET /me` una vez (se crea su perfil como `citizen`).
2. Obtener su `sub`: `aws cognito-idp admin-get-user --user-pool-id %POOL% --username correo@ejemplo.com`.
3. `npm run admin:promote -- "COGNITO_SUB"`. El script es idempotente y crea el perfil si no existia.

## Pruebas

```cmd
rem Unitarias (token, guards): no requieren base de datos.
npm test
rem Integracion: requieren Postgres (docker compose up -d).
npm run test:e2e
```

El e2e **destruye y recrea** `user_incidents_test` (`TEST_DATABASE_URL` para cambiarla). Firma
sus propios tokens con una llave local: no usa Cognito real.

## Postman

`docs/postman/` trae la coleccion y el environment `MOBI local`. Importar ambos, completar `client_id`
y las credenciales de DOS usuarios de prueba (admin, ya promovido con `npm run admin:promote`, y
citizen), ejecutar `0. Auth` y correr el resto con el Collection Runner. La coleccion es repetible
(restaura idioma y rol). Los tokens duran 1 hora.

## Estructura

Monolito modular con arquitectura hexagonal en todos los modulos (detalle y convenciones de nombres
en `docs/architecture.md`). Cada modulo: `domain/` (entidades, value objects, reglas puras) ·
`application/` (casos de uso + puertos) · `infrastructure/adapters/` (TypeORM, Cognito, Kafka,
protobuf) · `presentation/` (controllers, DTOs, guards).

```
src/modules/auth/           validacion de access token (puerto TokenVerifier -> adaptador Cognito/jose), guards
src/modules/users/          user_profile, /me, cambio de rol (solo admin)
src/modules/accessibility/  accessibility_profile + consent_record
src/modules/network/        Gestion de la Red: catalogo GTFS estatico vigente y su carga en la base
src/modules/transport/      flota y homologacion de vehiculos (frontera reservada: modelo y puerto)
src/modules/monitoring/     Monitoreo del Transporte: consumidor Kafka, vehicle_state, feed GTFS-RT
src/modules/incidents/      frontera reservada (sin logica)
src/shared/                 DomainError + filtro HTTP, geometria, cargador de .proto, cliente Kafka
src/cli/                    comandos del backend compilado (network-gtfs: carga del GTFS)
src/database/migrations/    esquema (synchronize apagado)
infra/otp/                  motor de rutas OTP (EC2 y docker-compose); como usarlo desde el backend en su README
infra/cognito/              user pool y app client
infra/ingestion/            S3 + EC2 de ingesta (receptor HTTP, replay y normalizador) + Kafka en EC2
ingestion/tools/gtfs_alimentadoras/  GTFS de las rutas alimentadoras desde sus KML (041, 022, 023, 024, 042)
ingestion/tools/routing_data/  descarga y verificacion de OSM, DEM y GTFS contra versions.json
ingestion/tools/gtfs_metro/    GTFS del Metro con calendario extendido (feed derivado)
poc/routing/                pruebas T1-T14 del motor de rutas y Google (desechable)
scripts/promote-admin.ts    primer administrador
```
