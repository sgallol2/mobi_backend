# Comunidad: reportes, incidentes y validacion

Diseño de la comunidad en la que los usuarios reportan incidentes y los validan entre ellos. Complementa a [esquemas-datos.md](esquemas-datos.md) (tablas), [eventos-kafka.md](eventos-kafka.md) (outbox y topics) y [motor-rutas-gtfs.md](motor-rutas-gtfs.md) (planificacion).

**Estado:** diseño, sin implementar. El modulo `incidents` existe solo como frontera reservada. Umbrales, vigencias y radios son valores provisionales, para calibrar en el piloto.

## 1. Decisiones

- **La comunidad confirma sola (acordado).** Un incidente con apoyo suficiente activa una alerta sin esperar a un revisor, con la etiqueta "confirmado por la comunidad". El revisor puede corregirlo despues y su decision prevalece. Motivo: un bloqueo de 45 minutos puede terminar antes de que alguien lo revise.

El resto es la propuesta de este documento:

- **Entidad `incident` entre el reporte y la alerta.** Agrupa los reportes de varias personas y recibe los votos.
- **Los reportes entran por HTTP** y se guardan en PostgreSQL. Entre modulos viajan por puerto; Kafka solo alimenta el lago.
- **PostGIS basta para ubicar un reporte.** Valhalla, OSRM y Barefoot ajustan trazas GPS; un reporte es un punto y se compara con `shape` y `stop`.
- **Sin Redis ni otro servicio nuevo** en la primera version.

## 2. Conceptos

| Concepto | Que es | Quien lo crea | Modulo |
|---|---|---|---|
| **Reporte** | Lo que dice una persona | Usuario | incidents |
| **Voto** | Opinion de otra persona sobre un incidente: "sigue ahi" o "ya no esta" | Usuario cercano | incidents |
| **Incidente** | El hecho: reune reportes y votos. Puede estar sin confirmar | El sistema, al agrupar reportes | incidents |
| **Alerta** | Consecuencia de un incidente confirmado para una ruta, parada, equipo o vehiculo | monitoring, o el personal a mano | monitoring |
| **Aviso del itinerario** | Advertencia dentro de una ruta sugerida | journeys, al planificar | journeys |
| **Notificacion** | Forma de entregar un aviso (push o correo) | Sin definir | Sin asignar; preferencias en users |

Diez personas que reportan el mismo bloqueo son diez reportes y un incidente. Un incidente sin confirmar se ve en el mapa, pero no genera alerta.

Dos tipos de reporte:

| | Situacion en vivo | Solicitud de correccion |
|---|---|---|
| Ejemplos | Via bloqueada, accidente, ascensor fuera de servicio | Parada dañada, informacion errada |
| Valida | La comunidad o un revisor | Solo un revisor |
| Crea incidente | Si | No |
| Vence | Si | No; se cierra al atenderla |

## 3. Alcance

**Primera version:**

- Reportar categoria, ubicacion y objetivo sugerido.
- Mostrar incidentes similares antes de enviar. Si la persona elige uno, se registra un voto en lugar de otro reporte.
- Votar cuando se esta cerca.
- Mapa con incidentes "sin confirmar", "confirmado por la comunidad" y "confirmado por el equipo".
- Vencimiento automatico, consulta de los reportes propios y cola de revision.
- Avisos en los itinerarios afectados.

**Despues:** notificaciones push, fotos, corroboracion con telemetria en vivo, recalculo de viajes activos, niveles de usuario y otras fuentes (TomTom, HERE).

**Fuera por ahora:** chat, comentarios publicos y reportes de robos o de personas, por la moderacion y el riesgo de señalar a alguien.

### 3.1 Categorias

| `category` | Vigencia | Radio | Causa / efecto GTFS-RT |
|---|---|---|---|
| `ROAD_BLOCKED` | 60 min | 100 m | `OTHER_CAUSE` / `DETOUR` |
| `ACCIDENT` | 45 min | 100 m | `ACCIDENT` / `SIGNIFICANT_DELAYS` |
| `DEMONSTRATION` | 2 h | 300 m | `DEMONSTRATION` / `DETOUR` |
| `SERVICE_SUSPENDED` | 60 min | 200 m de la parada o estacion | `UNKNOWN_CAUSE` / `NO_SERVICE` |
| `ELEVATOR_OUT_OF_SERVICE` | 12 h | 200 m de la estacion | `TECHNICAL_PROBLEM` / `ACCESSIBILITY_ISSUE` |
| `RAMP_BLOCKED` | 4 h | 50 m | `OTHER_CAUSE` / `ACCESSIBILITY_ISSUE` |
| `STOP_DAMAGED`, `WRONG_INFORMATION`, `OTHER` | No vence | - | Solo revisor, sin votos |
| `VEHICLE_NOT_ACCESSIBLE` | Por definir | - | Solo revisor hasta que transport tenga tablas y haya telemetria en vivo |

- Los radios de estacion son mayores porque alli el GPS es impreciso.
- Mientras no exista `network.equipment`, los ascensores se reportan sobre la estacion.

## 4. Flujo entre modulos

```mermaid
flowchart LR
    APP["App"] -->|HTTP| INC["incidents<br/>agrupa y evalua"]
    INC -->|"elementos cercanos, puerto"| NET["network<br/>PostGIS"]
    INC -->|"incident.lifecycle, por puerto"| MON["monitoring<br/>active_alert"]
    MON -->|"operational-event, por puerto"| JOU["journeys<br/>viajes activos"]
    JOU -->|"alertas activas, puerto"| MON
    MON --> RT["GTFS-RT alerts"]
    INC -->|outbox| K{{"Kafka"}}
    MON -->|outbox| K
    K --> LS["lake-sink"]
```

| Modulo | Papel |
|---|---|
| incidents | Reportes, votos, agrupacion, confirmacion y reputacion |
| network | Rutas, paradas y estaciones cercanas a un punto (`FindNetworkElementsNear`, por crear). incidents no consulta su esquema |
| transport | Identidad del vehiculo reportado |
| monitoring | Crea y cierra `active_alert`; publica el feed GTFS-RT |
| journeys | Avisa o descarta itinerarios; despues, recalcula viajes activos |
| users y auth | Identidad, rol y preferencias de notificacion |
| analytics | Indicadores desde el lago |

## 5. Reglas

### 5.1 Estados del incidente

```mermaid
stateDiagram-v2
    [*] --> OPEN: primer reporte
    OPEN --> VERIFIED: apoyo suficiente o revisor
    OPEN --> DISMISSED: rechazo suficiente o revisor
    OPEN --> EXPIRED: vence
    VERIFIED --> RESOLVED: ya no esta, o revisor
    VERIFIED --> DISMISSED: el revisor lo declara falso
    VERIFIED --> EXPIRED: vence
```

Un incidente cerrado no se reabre: un reporte posterior crea otro. El revisor puede fusionar dos incidentes (`merged_into`).

`report` conserva los estados planeados. En las situaciones en vivo siguen al incidente: `VERIFIED` pasa el reporte a `CONFIRMED`; cualquier cierre lo pasa a `CLOSED`, con el motivo en `resolution_note`. En las solicitudes de correccion los cambia el revisor.

### 5.2 Agrupacion

Un reporte se une a un incidente activo (`OPEN` o `VERIFIED`) de la misma categoria si:

- tiene el mismo objetivo (parada, estacion, equipo o vehiculo); o
- es sobre la via, esta dentro del radio y comparte al menos una ruta. Si ninguno de los dos toca una ruta, basta el radio.

La busqueda y la insercion van en una transaccion con un bloqueo por categoria y zona, para que dos reportes simultaneos no creen dos incidentes. Un bloqueo de via puede afectar varias rutas: cada una es una fila de `incident_entity`.

### 5.3 Confirmacion y cierre

```
confianza = (aciertos + 2) / (aciertos + fallos + 4)     persona nueva = 0,5
cercania  = 1 dentro del radio; 0,5 hasta el doble del radio; mas lejos no se puede votar
peso      = confianza x cercania
apoyo     = suma de pesos de reportes y votos "sigue ahi"
rechazo   = suma de pesos de los votos "ya no esta" posteriores a la ultima confirmacion
```

| Cambio | Condicion |
|---|---|
| `OPEN` a `VERIFIED` | apoyo - rechazo >= 1,2 y al menos 2 personas distintas |
| `OPEN` a `DISMISSED` | rechazo >= 1,0 y mayor que el apoyo |
| `VERIFIED` a `RESOLVED` | rechazo >= 1,0 |
| A `EXPIRED` | `expires_at` cumplido; lo revisa una tarea del worker cada minuto |

- **Ejemplo:** dentro del radio, confirman 3 personas nuevas (1,5) o 2 con confianza de 0,6 o mas.
- Una persona cuenta una sola vez por incidente: puede cambiar su voto, no sumar otro. Quien reporta no vota "sigue ahi" en su incidente, pero si puede marcar "ya no esta".
- Cada reporte o voto "sigue ahi" renueva `expires_at`.
- **Revisor:** su decision prevalece. Un incidente confirmado por el equipo solo lo cierran el equipo o el vencimiento; los votos "ya no esta" lo envian a la cola de revision.
- La evaluacion es una funcion pura en `incidents/domain/services/`, sin base de datos.

### 5.4 Reputacion

- Se actualiza al cerrar el incidente, no al confirmarlo, para que una correccion del revisor llegue a tiempo.
- **Acierto:** haber reportado o apoyado un incidente que llego a `VERIFIED` y no fue declarado falso.
- **Fallo:** haber reportado o apoyado uno que el revisor declaro falso. Un vencimiento o un descarte por votos no afecta a nadie.
- Vive en `incidents`, no en users, y no se muestra a otras personas.

## 6. Esquema `incidents`

Reemplazaria el diagrama de la seccion 6 de [esquemas-datos.md](esquemas-datos.md).

```mermaid
erDiagram
    incident_category ||--o{ incident : "clasifica"
    incident_category ||--o{ report : "clasifica"
    incident ||--o{ report : "agrupa"
    incident ||--o{ incident_vote : "recibe"
    incident ||--o{ incident_entity : "afecta"
    incident ||--o{ incident_status_history : "evoluciona"
    report ||--o{ report_status_history : "evoluciona"

    incident_category {
        string category PK
        boolean community_enabled "false = solo revisor, no crea incidente"
        int ttl_min "nulo si no vence"
        int radius_m
        float verify_threshold
        string gtfs_cause
        string gtfs_effect
    }
    incident {
        uuid incident_id PK
        string category FK
        string status "OPEN | VERIFIED | RESOLVED | DISMISSED | EXPIRED"
        string verified_by "COMMUNITY | STAFF; nulo si no se ha confirmado"
        boolean needs_review
        geometry location "punto"
        float support_score
        float oppose_score
        timestamp first_reported_at
        timestamp last_confirmed_at
        timestamp expires_at
        timestamp closed_at
        uuid merged_into FK "nulo si no se fusiono"
        int version "control optimista"
    }
    incident_entity {
        uuid incident_entity_id PK
        uuid incident_id FK
        string feed_id
        string route_id "ref logica a network.route"
        int direction_id "nulo si no se conoce"
        string stop_id "ref logica a network.stop"
        string equipment_id "ref logica a network.equipment"
        string vehicle_id "ref logica a transport.vehicle"
        string gtfs_version
        string name_snapshot
    }
    report {
        uuid report_id PK
        uuid incident_id FK "nulo en solicitudes de correccion"
        uuid client_report_id "UK con user_id; evita duplicar reintentos"
        uuid user_id "ref logica a users; nulo si se anonimizo"
        string category FK
        string target_type "ROUTE | STOP | STATION | EQUIPMENT | VEHICLE | ROAD | OTHER"
        string target_id "nulo si es ROAD"
        string target_name_snapshot
        string gtfs_version
        string description "solo la ve el revisor"
        geometry location "lugar reportado"
        float accuracy_m
        int distance_m "de la persona al lugar"
        float weight
        string status "RECEIVED | IN_REVIEW | CONFIRMED | ATTENDED | CLOSED"
        string resolution_note
        timestamp observed_at
        timestamp created_at
        timestamp updated_at
        timestamp closed_at
    }
    incident_vote {
        uuid vote_id PK
        uuid incident_id FK "UK con user_id"
        uuid user_id "nulo si se anonimizo"
        string vote "STILL_THERE | NOT_THERE"
        float weight "al momento de votar"
        int distance_m "no se guardan coordenadas"
        timestamp voted_at
    }
    contributor {
        uuid user_id PK "ref logica a users"
        int hits
        int misses
        timestamp blocked_until
        timestamp updated_at
    }
    incident_status_history {
        uuid history_id PK
        uuid incident_id FK
        string from_status
        string to_status
        uuid actor_id "nulo si fue la comunidad o el sistema"
        string actor_role "community | reviewer | admin | system"
        string reason
        timestamp changed_at
    }
    report_status_history {
        uuid history_id PK "como en esquemas-datos.md"
    }
    outbox_event {
        uuid outbox_id PK "como en esquemas-datos.md"
        string aggregate_id "report_id o incident_id"
        string topic "incident.report | incident.lifecycle"
    }
```

Indices: GiST sobre `incident.location` y `(status, expires_at)`.

Cambios en otros esquemas:

- **monitoring.active_alert:** `origin_type` pasa a `INCIDENT | MANUAL`, `origin_ref` guarda el `incident_id` y se agrega `verified_by`.
- **network:** `FindNetworkElementsNear` lee `stop.geom` y `shape.geom` de la version activa.

## 7. Eventos

| Topic | Clave | `event_type` | Por puerto | Por Kafka |
|---|---|---|---|---|
| `incident.report` | `report_id` | `REPORT_CREATED`, `REPORT_STATUS_CHANGED` | - | lake-sink |
| `incident.lifecycle` (nuevo) | `incident_id` | `INCIDENT_OPENED`, `INCIDENT_VERIFIED`, `INCIDENT_UPDATED`, `INCIDENT_RESOLVED`, `INCIDENT_DISMISSED`, `INCIDENT_EXPIRED` | monitoring | lake-sink |
| `monitoring.operational-event` | `alert_id` | `ALERT_ACTIVATED`, `ALERT_CLEARED` | journeys | lake-sink |

- **Cambio frente al plan:** monitoring deja de recibir `incident.report` y recibe `incident.lifecycle`.
- `INCIDENT_VERIFIED` crea la alerta; `INCIDENT_UPDATED` cambia su vigencia, sus entidades o `verified_by`; los tres cierres la terminan.
- **Contrato:** `ReportEvent` usa el campo 32, ya reservado en `envelope.proto`; `IncidentEvent` usaria el 33.
- **Votos:** no se publican uno a uno. `IncidentEvent` lleva los totales y ningun `user_id`.
- **lake-sink:** rechaza los topics que no conoce. Antes de activar estos hay que agregar sus formatos y seudonimizar `user_id`.
- **Notificaciones:** serian un segundo consumidor de `incident.lifecycle`. Segun el criterio de [eventos-kafka.md](eventos-kafka.md), seccion 1, ese consumo pasaria a Kafka.

## 8. API

| Metodo y ruta | Rol | Uso |
|---|---|---|
| `GET /incidents/suggestions?lat=&lon=` | cualquiera | Objetivos cercanos e incidentes similares |
| `POST /incidents/reports` | `citizen` | Crear un reporte. Repetir `clientReportId` devuelve el mismo |
| `GET /incidents?bbox=` | cualquiera | Incidentes activos en el mapa |
| `GET /incidents/:id` | cualquiera | Detalle, sin autores ni descripciones |
| `PUT /incidents/:id/vote` | `citizen` | Votar o cambiar el voto |
| `GET /me/reports` | cualquiera | Reportes propios y su estado |
| `GET /incidents/review` | `reviewer`, `admin` | Cola de revision |
| `POST /incidents/:id/review` | `reviewer`, `admin` | Verificar, descartar, resolver o fusionar |
| `POST /incidents/reports/:id/review` | `reviewer`, `admin` | Cambiar el estado de una solicitud de correccion |
| `GET /monitoring/gtfs-rt/alerts` | publico | Feed GTFS-RT `Alert` |

La app consulta el mapa cada 30 s. SSE queda para despues.

## 9. Efecto en las rutas

| Situacion | Que hace journeys |
|---|---|
| Incidente sin confirmar | Nada: solo se ve en el mapa |
| Alerta `DETOUR` o `SIGNIFICANT_DELAYS` | Avisa |
| Alerta `NO_SERVICE` | Descarta los itinerarios que usan lo afectado |
| Alerta `ACCESSIBILITY_ISSUE` | Descarta si la persona necesita ruta sin escalones; a los demas les avisa |

- Aplica igual a alertas de la comunidad y del equipo; el aviso muestra quien confirmo.
- Si no queda ningun itinerario, se sigue la seccion 3 de [motor-rutas-gtfs.md](motor-rutas-gtfs.md): segunda consulta y, en ultimo caso, opciones con advertencia explicita.
- Al cerrar una alerta de accesibilidad vuelve el valor de network. Nunca se marca como accesible algo desconocido.
- OTP sigue siendo el motor. **Por validar:** si sus itinerarios cambian con un feed de alertas; se asume que no, y por eso el descarte va en journeys.

## 10. Privacidad y abuso

- **Autor:** nunca se muestra. Reportar ascensores con frecuencia puede revelar una discapacidad, que es un dato sensible.
- **Ubicacion:** de quien reporta o vota se guarda solo la distancia. La politica de datos debe cubrir este uso (revision legal pendiente).
- **Descripcion:** solo la ve el revisor. El publico ve un texto generado por categoria.
- **Borrado de cuenta:** `user_id` queda nulo en reportes y votos, y se elimina la fila de `contributor`.
- **Limites:** maximo de reportes por persona y hora (por definir) y suspension con `blocked_until`.
- **Riesgo aceptado:** el GPS se puede falsificar y varias cuentas pueden ponerse de acuerdo para confirmar algo falso. Lo mitigan los limites, la reputacion, el vencimiento y la correccion del revisor; no lo impiden.

## 11. Telemetria como evidencia (despues)

No se usa en la primera version:

- La telemetria del piloto es un replay de marzo de 2026: no dice nada de lo que pasa hoy. Solo se podra usar `source_mode = LIVE`.
- `OFF_SHAPE` no indica por si solo un desvio: en la prueba del 9 de diciembre, 12 de 21 buses de la 041 salian asi en operacion normal ([README de monitoring](../src/modules/monitoring/README.md)). Hace falta comparar con lo habitual de cada ruta.

## 12. Orden de implementacion

1. **Base:** `FindNetworkElementsNear`, migracion de `incidents` y tablas de alertas en monitoring.
2. **Comunidad minima:** reportar, agrupar, votar, revisar y vencer. El backend aun no tiene tareas programadas: el vencimiento seria la primera y corre solo en el worker.
3. **Efecto:** outbox con entrega por puerto, `active_alert`, feed GTFS-RT y avisos en `POST /journeys/plan`.
4. **Lago:** productor Kafka, topics en Compose y Terraform, contratos y lake-sink. Metricas: tiempo hasta confirmar, porcentaje corregido por revisores y porcentaje vencido sin votos.
5. **Ampliaciones** de la seccion 3.

## 13. Pendiente

**Por decidir:**

- Quien envia las notificaciones y por que canal.
- Limite de reportes por hora y valores definitivos de vigencias, radios y umbrales.
- Tiempo de retencion de reportes y votos.

**Documentos por actualizar** con este diseño:

- [esquemas-datos.md](esquemas-datos.md): secciones 0.1, 0.3.1, 0.4, 3, 6 y 8.
- [eventos-kafka.md](eventos-kafka.md): secciones 2, 3.1, 4 y 7.
- [contract.md](contract.md): decision abierta 4 (duplicados y entidad incidente quedan resueltos; fotos sigue abierta).

## 14. Herramientas de reportes ciudadanos evaluadas

Se revisaron un estandar y tres plataformas de codigo abierto. Revision de su documentacion publica, sin instalarlas (30 de diciembre de 2026).

| Herramienta | Que es | Por que no se implementa |
|---|---|---|
| [Open311 (GeoReport v2)](https://wiki.open311.org/GeoReport_v2/) | Estandar abierto, no un programa: define la API con la que una app envia solicitudes georreferenciadas a una ciudad y consulta su estado | Modela solicitudes que atiende una entidad. No cubre los votos, la vigencia ni las alertas que necesita la comunidad; habria que extenderlo |
| [FixMyStreet](https://fixmystreet.org/) | Plataforma de mySociety (Reino Unido) para marcar en un mapa problemas de la calle. Los envia a la autoridad responsable por correo u Open311 | Su objetivo es que una autoridad repare algo. Su documentacion no menciona confirmacion por votos ni vencimiento, y esta hecha sobre todo en Perl, que el proyecto no usa |
| [Mark-a-Spot](https://github.com/markaspot/mark-a-spot) | Plataforma municipal de Civic Patches (Alemania) sobre Drupal 11, con licencia GPL y API Open311. Agrupa reportes en el mapa | Agrega otra aplicacion (Drupal) con sus propios datos. Su documentacion no menciona votos ni vencimiento, y el panel para el personal no es parte de la version abierta |
| [Pinpoint 311](https://pinpoint311.org/) | Sistema de solicitudes para municipios, con licencia MIT, API Open311, FastAPI y PostGIS. Antes de enviar muestra reportes similares cercanos para unirse a uno | Es la mas parecida en la agrupacion, pero gestiona solicitudes por dependencia municipal. No menciona votos de los usuarios ni vencimiento, y suma otra aplicacion con Redis y Celery |

**Motivo comun.** Estas herramientas buscan que una entidad resuelva un problema, en dias o semanas. La comunidad busca saber que pasa ahora y si afecta un viaje: la validan otros usuarios, vence en minutos u horas y genera una alerta para las rutas. Adoptar una exigiria mantener otro sistema, integrarlo con los usuarios de Cognito y el GTFS, y construir de todas formas los votos por cercania, la reputacion, el vencimiento y las alertas.

**En su lugar:** el modulo `incidents`, con PostGIS para ubicar y agrupar reportes, y `monitoring` para publicar las alertas en GTFS-Realtime.

**Cuando reconsiderarlo:** Open311 serviria para enviar a la Alcaldia las solicitudes de correccion (p. ej. una parada dañada), si su sistema lo acepta.
