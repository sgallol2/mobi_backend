# Motor de rutas (OTP)

OpenTripPlanner con el grafo del Valle de Aburra (calles, relieve, Metro, alimentadoras y buses de la
zona piloto). Lo consume el backend; la app nunca le habla directo.

```mermaid
flowchart LR
    PUB["Fuentes publicas<br/>OSM y relieve"] --> C
    GT["GTFS<br/>entradas/ en S3"] --> C
    C["EC2 temporal<br/>construye y se elimina"] --> S3[("S3 privado<br/>graphs/version/")]
    S3 --> E["EC2 de OTP<br/>privada, :8080"]
    S3 -->|descargar| L["Local: docker compose<br/>localhost:8090"]
    E --> B["Backend<br/>OTP_BASE_URL"]
    L --> B
```

`grafo.json` fija la version vigente. Local y AWS sirven el mismo grafo, la misma imagen y el mismo
`router-config.piloto.json`.

## Usarlo desde el backend

| Donde corre el backend | OTP | `OTP_BASE_URL` |
|---|---|---|
| Equipo local | `docker compose --profile routing up -d --wait otp` | `http://localhost:8090` |
| `docker compose --profile app` | El mismo, con `--profile routing` | `http://otp:8080` (ya definido) |
| Equipo local contra AWS | `./infra/otp/desplegar.sh tunel` | `http://127.0.0.1:18090` |
| EC2 en la misma VPC | Su security group en `ingress_sg_ids` | `terraform output -raw otp_base_url` |

En Windows, por el tunel usar `127.0.0.1`: con `localhost` cada conexion puede sumar 2 s.

La primera vez en cada equipo hay que traer el grafo (88 MB; no hacen falta los OSM, DEM ni GTFS):

```cmd
py ingestion\tools\routing_data\grafo_compartido.py descargar
```

Sin acceso a esa cuenta de AWS: `grafo_compartido.py construir-local` (unos 4 min), con las entradas de
[`routing_data`](../../ingestion/tools/routing_data/README.md) en su ruta.

### Contrato

- `POST {OTP_BASE_URL}/otp/gtfs/v1`, GraphQL, consulta `planConnection`. Ejemplo probado:
  [`viajes-plan.graphql`](../../poc/routing/queries/viajes-plan.graphql); para explorar, `{OTP_BASE_URL}/graphiql`.
- Salud: `GET {OTP_BASE_URL}/otp/actuators/health`.
- El adaptador va en `src/modules/journeys/infrastructure/adapters/otp/`, detras de un puerto. Que campo
  del perfil va en la solicitud y cual en el post-proceso: [motor-rutas-gtfs.md, seccion 3](../../docs/motor-rutas-gtfs.md).

Variables para una persona en silla de ruedas:

```json
{
  "origen": { "coordinate": { "latitude": 6.3003, "longitude": -75.5486 } },
  "destino": { "coordinate": { "latitude": 6.2518, "longitude": -75.5636 } },
  "salida": "2027-01-13T07:30:00-05:00",
  "itinerarios": 5,
  "ventana": "PT10M",
  "preferencias": { "accessibility": { "wheelchair": { "enabled": true } } }
}
```

Lo que hay que tener en cuenta:

1. **En silla, enviar siempre `"ventana": "PT10M"`.** Sin ella muchas consultas pasan de 10 s. Sin silla,
   10 min tambien; si ninguna ruta cumple los limites de caminata y transbordos, repetir con `PT60M` y
   `"itinerarios": 50` (menos de 1 s mas; con 5 no encuentra las poco frecuentes). En silla, repetir solo si la persona lo
   pide: puede pasar de 10 s. Mostrar la hora de salida ([medicion](../../poc/routing/resultados/revision-viajes.md)).
2. **Revisar `errors` aunque el HTTP sea 200.** OTP corta a los 10 s y responde 200 con
   `TIMEOUT! The request is too resource intensive`. En el cliente, un limite de 12 s.
3. **Descartar lo no accesible en el post-proceso.** El servidor penaliza lo no accesible y lo
   desconocido, pero puede ofrecerlo si no hay otra opcion.
4. **Los horarios son en parte supuestos** (en 2 rutas de bus el horario y en 26 la velocidad): ver
   [datos-faltantes.md](../../ingestion/data/datos-faltantes.md). No presentarlos como confirmados.
5. **Una consulta en silla puede tardar unos 3 s en la `t3.medium` de desarrollo, y mas de 5 s si coinciden
   dos**; en la `c7a.large` del piloto, 1,5 y 1,8 s ([mediciones](../../poc/routing/README.md)): mostrar progreso y no lanzar varias en paralelo por usuario.
6. Los ids vienen con prefijo de feed: `metro:`, `alimentadoras:`, `integrados:`, `buses:`.

## Desplegar en AWS

Requisitos: Terraform >= 1.10, AWS CLI, Python 3.10+, Session Manager plugin (para el tunel) y
credenciales vigentes del Learner Lab. En Git Bash, macOS o Linux, desde `mobi_backend`:

```bash
./infra/otp/desplegar.sh          # todo; pide confirmacion antes de aplicar
./infra/otp/desplegar.sh grafo    # solo construye el grafo en AWS y lo guarda en S3
./infra/otp/desplegar.sh plan     # solo muestra que cambiaria
./infra/otp/desplegar.sh registro # tiempos de arranque y memoria de la EC2
./infra/otp/desplegar.sh tunel    # OTP de AWS en http://127.0.0.1:18090
./infra/otp/desplegar.sh destruir # elimina la EC2; el grafo sigue en S3
```

`desplegar.sh` crea los buckets que falten, construye el grafo si esa version no esta en S3 y aplica
Terraform. Se puede repetir: lo que ya existe se salta.

- **Los GTFS son lo unico que no sale de un clon.** El repositorio es publico y los del Metro no tienen
  licencia para redistribuirse. Quien los tenga los sube al correr el script la primera vez; despues, en
  esa cuenta, nadie mas los necesita. En una cuenta nueva hay que pedir los zip (unos 7 MB).
- **La EC2 temporal** (`t3.large`) se elimina al terminar, bien o mal, y en todo caso a los 60 min. Si falla,
  el registro queda en `graphs/<version>/fallo.log`.
- **El primer `apply` reemplaza la instancia anterior** (publica, solo con OSM) y elimina su IP elastica: la
  URL publica deja de existir.
- La EC2 de OTP genera costo mientras este encendida. Para desarrollar, usar OTP local; en AWS, `t3.medium`
  (por defecto). Para el piloto o pruebas de carga: `desplegar.sh todo -var instance_type=c7a.large`.

En PowerShell: `& "C:\Program Files\Git\bin\bash.exe" infra/otp/desplegar.sh grafo`.

## Construir el grafo

El grafo es el mapa ya procesado que OTP carga al arrancar: calles, relieve y horarios. Se construye una
vez por version, no en cada arranque.

| Donde | Comando | Que necesita |
|---|---|---|
| AWS (lo normal) | `./infra/otp/desplegar.sh grafo` | Credenciales; los GTFS, solo la primera vez en la cuenta |
| Local, sin AWS | `py ingestion\tools\routing_data\grafo_compartido.py construir-local` | Docker con 4 GB libres y todas las entradas (OSM, DEM y GTFS) en su ruta; unos 4 min |

En AWS, el comando sube los GTFS que falten y lanza la EC2 temporal, que ejecuta `construir_grafo.sh`:
trae OSM y relieve (de S3 o de su fuente publica), comprueba el SHA-256 de cada entrada, construye con la
imagen fijada de OTP, guarda `graph.obj` en `graphs/<version>/` y se elimina. Si el comando se corta, se
repite: retoma la construccion en curso.

## Cambiar el grafo

1. Editar `versions.json`, `perfiles/piloto.json` o `config/build-config.json`.
2. `py ingestion\tools\routing_data\grafo_compartido.py fijar` y commit de `grafo.json`.
3. `./infra/otp/desplegar.sh`.

La version sale de la huella de la imagen de OTP, la configuracion y las entradas, asi que no depende de
quien construya. Para volver atras se recupera el `grafo.json` anterior: su grafo sigue en S3. Al cambiar la
version de OTP hay que cambiar tambien la imagen en `docker-compose.yml` (`verificar` lo comprueba).

Cuando la aplicacion este en produccion, el paso 3 lo puede lanzar un pipeline o el caso de uso
`ExportRoutingData` de network ([diseno](../../docs/motor-rutas-gtfs.md)): la construccion ya no depende de
ningun equipo local.

## Archivos

| Archivo | Que es |
|---|---|
| `desplegar.sh` | Despliegue completo y tareas de operacion |
| `construir_grafo.sh` | Lo que corre la EC2 temporal |
| `grafo.json` | Grafo vigente. Lo escribe `fijar` |
| `config/router-config.piloto.json` | Configuracion de la aplicacion: accesibilidad con costos y corte a 10 s |
| `perfiles/piloto.json` | Entradas del grafo de la aplicacion |
| `versions.json` | Versiones de OTP, OSM, DEM y GTFS |
| `perfiles/local*.json`, `config/router-config.json` y `router-config.costos.json` | Solo para las pruebas de `poc/routing` |
