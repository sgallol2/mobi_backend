# Arquitectura hexagonal

Monolito modular NestJS. Todos los modulos de `src/modules/` siguen la misma estructura; `/health`
queda delgado a proposito.

```
presentation ──▶ application ──▶ domain
infrastructure ──▶ application ──▶ domain
```

## Estructura de un modulo

```
<modulo>/
  <modulo>.module.ts          composicion: puerto -> adaptador (tokens), casos de uso, exports
  README.md                   opcional
  domain/
    entities/                 <entidad>.entity.ts
    value-objects/            <concepto>.vo.ts
    services/                 reglas puras que no pertenecen a una sola entidad
  application/
    ports/                    <entidad>.repository.ts | <concepto>.port.ts  (interfaz + token)
    use-cases/                <accion>-<entidad>.use-case.ts
    <valor>.token.ts          configuracion inyectada (p. ej. MONITORING_SETTINGS)
  infrastructure/
    adapters/<tecnologia>/    typeorm/, cognito/, kafka/, protobuf/, gtfs-directory/, network/...
  presentation/
    <modulo>.controller.ts
    dto/                      <accion>-<entidad>.dto.ts, <entidad>-response.dto.ts
    guards/, decorators/      solo en auth
    cli/                      entrada por linea de comandos (network)
```

| Capa | Contiene | No puede importar |
|---|---|---|
| `domain/` | entidades, value objects y reglas puras (`applyRoleChange`, `resolveConsent`, `matchToNetwork`), errores de dominio | paquetes externos, otras capas |
| `application/` | casos de uso (`ChangeRoleUseCase`, `ProcessVehiclePositionsUseCase`...) y puertos | TypeORM, pg, jose, express, kafkajs, protobufjs, class-validator, `@nestjs/config`, `infrastructure/`, `presentation/` |
| `infrastructure/` | adaptadores: entidades ORM (`*.orm-entity.ts`) + mappers, Cognito/JWKS, consumidores Kafka, codificadores protobuf, lectura de GTFS | — |
| `presentation/` | controllers, DTOs de entrada y respuesta, guards y decoradores | `infrastructure/` |

`src/cli/` arranca los comandos: cada uno compone su propio modulo de Nest solo con lo que necesita, sin levantar el
API. Van en `src/` y no en `scripts/` para que queden en la imagen de produccion (`node dist/cli/<comando>`).

## Convenciones

- Archivos y carpetas en `kebab-case`; clases, interfaces y tipos en `PascalCase`; tokens en `UPPER_SNAKE_CASE`.
- **Puertos**: interfaz + `Symbol` con el mismo nombre en mayusculas (`UserRepository` / `USER_REPOSITORY`,
  `TokenVerifier` / `TOKEN_VERIFIER`). Los casos de uso reciben el puerto con `@Inject(TOKEN)` y nunca
  la clase concreta. Sufijo `.repository.ts` para persistencia; `.port.ts` para el resto
  (verificador de tokens, unidades de trabajo, catalogo de la red, codificador del feed).
- **Casos de uso**: una accion por clase, metodo `execute`, sufijo `UseCase`.
- **Entidades ORM**: `*.orm-entity.ts` en `infrastructure/adapters/typeorm/` (clase `*OrmEntity`), para no
  confundirlas con las entidades de dominio.
- **Consumidores de mensajeria** (Kafka): adaptadores de entrada en `infrastructure/adapters/kafka/`; llaman
  casos de uso igual que un controller.
- **Pruebas**: `*.spec.ts` junto al codigo; fakes en memoria para los puertos. `test/` guarda el e2e.

## Codigo compartido (`src/shared/`)

Solo lo que varios modulos usan y no tiene reglas de negocio ni datos propios: errores de dominio,
value objects comunes y conexiones tecnicas (Kafka, protobuf, geocodificacion). Para la
geocodificacion, el puerto es `shared/application/ports/geocoder.port.ts` y cada modulo que la use
conecta `photonGeocoderProvider` en su `*.module.ts`.

## Integracion entre modulos

- Un modulo solo usa de otro lo que este exporta en su `*.module.ts` (casos de uso), su dominio
  compartido (`Role`, `User`) y, en el caso de `auth`, los decoradores de presentacion. Nunca su
  infraestructura ni sus puertos.
- Si un modulo necesita datos de otro, define **su propio puerto** y un adaptador que llama al caso
  de uso exportado: `monitoring` declara `NetworkCatalogPort` y `NetworkModuleCatalogAdapter` llama a
  `GetRouteLinesUseCase` y `ListActiveFeedsUseCase` de `network`. Si `network` pasa a ser un servicio aparte, solo
  cambia ese adaptador.

```
network ──GetRouteLines / ListActiveFeeds──▶ monitoring ◀── Kafka telemetry.vehicle-position
transport (flota; homologacion de vehicle_id pendiente) ─ ─ ─▶ monitoring
users ──ProvisionUserUseCase──▶ auth ──guards/decoradores──▶ controllers de todos los modulos
```

- Los errores de dominio (`NotFound`, `Forbidden`, `Conflict`, `Unprocessable`) los traduce a HTTP un filtro global (`shared/presentation/domain-error.filter.ts`); los casos de uso no conocen HTTP.
- Transacciones y bloqueos (rol: ns 1002; consentimiento por usuario: ns 1001; expiracion de viajes: ns 1003; idempotencia de
  telemetria: `processed_event`) viven en los adaptadores; la regla de negocio queda en dominio/aplicacion.
- Las reglas las impone `src/architecture.spec.ts` (corre con `npm test`): direccion de dependencias,
  pureza del dominio, ningun import a la infraestructura o los puertos de otro modulo, ningun archivo
  suelto en la raiz de un modulo y sufijos de nombre por carpeta.

## Roles del proceso (APP_ROLE)

Decision (dic. 2026): una sola imagen del backend corre en tres roles, elegidos con `APP_ROLE`
(`src/config/app-role.config.ts`).

| Rol | HTTP | Consumidores Kafka y tareas programadas | Uso |
|---|---|---|---|
| `all` (por defecto) | Todas las rutas | Si | Local, pruebas y `docker compose` por defecto: un solo contenedor |
| `api` | Todas las rutas | No | Replicas detras del ALB (2 a 4) |
| `worker` | Solo `/health` | Si | Una replica |

- **Por que separar**: si las replicas del api consumieran, cada cambio del autoescalado
  rebalancearia el consumer group y pausaria la telemetria, y las tareas programadas correrian una
  vez por replica. El worker es una sola replica, escala por el lag de Kafka y no compite con la
  latencia HTTP.
- **No es otro servicio**: el consumidor sigue siendo un adaptador de entrada del modulo y llama a
  sus casos de uso en el mismo proceso.
- **Regla para codigo nuevo**: todo consumidor de Kafka o tarea programada se enciende solo si
  `runsBackground(rol)`; ver `VehiclePositionConsumer`. Una tarea que no deba solaparse durante el
  reemplazo del worker toma ademas `pg_try_advisory_lock`.
- **No correr varias replicas en `all`**: vuelven los rebalanceos y las tareas repetidas. En AWS el
  rol siempre se fija explicitamente.

## Compromisos aceptados
- `@Injectable()`, `@Inject()` y `Logger` de `@nestjs/common` se permiten en `application/` (comodidad de Nest); no se permite nada de persistencia/HTTP/mensajeria.
- La regla "solo citizen tiene perfil de accesibilidad" usa el rol de la peticion (el cargado desde BD en el guard).
- Los tests de casos de uso usan fakes en memoria; la atomicidad real (locks, transacciones) la cubre el e2e contra Postgres.
