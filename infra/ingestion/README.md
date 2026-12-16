# Infraestructura de la ingesta de telemetria

```
                 ┌──────────────── VPC por defecto ──────────────────────────────────┐
S3 (bucket)      │                                                                   │
 raw/ config/ ◄──┼── endpoint gateway S3 ──┐                                         │
 codigo/         │                         │                                         │
 trabajo/        │   EC2 de ingesta (Docker, red mobi-ingestion)                     │
SSM Parameter ───┼──► ingestion-replay ── HTTP ──┐                                   │
 replay-api-key  │    ingestion-receiver :8081 ◄─┘ ── 9092 ──► EC2 Kafka (KRaft)     │
                 │    ingestion-normalizer ◄──── 9092 ──┤  telemetry.raw             │
                 │                         ──── 9092 ──►│  telemetry.raw.rejected    │
                 │                                      │  telemetry.vehicle-position│
                 └───────────────────────────────────── ▲ ───────────────────────────┘
                                                        │ tunel SSM 19092
                                               Monitoreo local (NestJS)
```

| Recurso | Para que |
|---|---|
| `aws_s3_bucket.ingestion` | `raw/` (CSV de la Secretaria, GTFS, placas accesibles; fuente de verdad), `config/` (replay, receptor, credenciales con hashes, normalizador, registro de fuentes), `codigo/` (lo que necesita la imagen), `trabajo/` (particiones por hora y checkpoint del replay) |
| `aws_instance.ingestion` | EC2 de ingesta (opcion A de `docs/eventos-kafka.md`, seccion 5.2): construye `ingestion/Dockerfile` y levanta `ingestion-receiver` (puerto 8081), `ingestion-normalizer` y, si `replay_enabled`, `preparar` + `ingestion-replay`, que envia al receptor. Aqui ira el consultor (etapa 3) |
| `random_password.replay_api_key`, `aws_ssm_parameter.replay_api_key` | API key del replay, en SSM `SecureString`; en S3 (`config/credenciales.json`) solo va su SHA-256 |
| `aws_instance.kafka` | Kafka de un nodo en Docker (`apache/kafka`, sin ZooKeeper); crea los tres topics de telemetria |
| `aws_vpc_endpoint.s3` | Las EC2 llegan a S3 sin NAT Gateway (el NAT costaria ~32 USD/mes) |
| Security groups | Kafka solo acepta 9092 desde la EC2 de ingesta. El 8081 del receptor esta cerrado salvo `receiver_ingress_cidrs` o `receiver_ingress_sg_ids` (vacios por defecto) |

Pensado para **AWS Academy Learner Lab** (como `infra/` e `infra/cognito`): las dos EC2 usan
`LabInstanceProfile` (S3 y SSM), porque el laboratorio no permite crear roles. Los contenedores
toman las credenciales del rol por IMDSv2 (`http_put_response_hop_limit = 2`).

La EC2 de ingesta no guarda estado propio (el checkpoint del replay vive en S3 y lo recibido en
Kafka): si cambian el codigo o la configuracion, Terraform la reemplaza y al arrancar retoma
desde el checkpoint (saltando hacia adelante si el atraso supera 10 minutos).

## Requisitos

- Terraform >= 1.10, AWS CLI v2 y, para el tunel, el
  [Session Manager plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html).
- Credenciales del Learner Lab (AWS Details -> AWS CLI) en `~/.aws/credentials`. Caducan con la
  sesion del laboratorio.

## Despliegue

```cmd
cd infra\ingestion
terraform init
terraform plan
terraform apply
```

Las EC2 tardan unos 5 minutos en instalar Docker; la de ingesta ademas construye la imagen y
ejecuta `preparar`. Hasta que Kafka responde, el normalizador se reinicia y los ticks del replay
fallan; el siguiente tick retoma desde el checkpoint.

## Verificacion

```cmd
rem Sesion en la EC2 de ingesta (sin SSH; comando completo en ingestion_session_command)
aws ssm start-session --target <ingestion_instance_id>
sudo tail /var/log/ingestion-setup.log
sudo docker logs -f ingestion-receiver
sudo docker logs -f ingestion-replay
sudo docker logs -f ingestion-normalizer

rem Estado de Kafka
aws ssm start-session --target <kafka_instance_id>
sudo tail /var/log/kafka-setup.log
```

### Receptor HTTP desde un equipo local

```cmd
rem Tunel (comando completo en receiver_tunnel_command); luego http://localhost:18081/docs
aws ssm start-session --target <ingestion_instance_id> --document-name AWS-StartPortForwardingSession --parameters portNumber=8081,localPortNumber=18081
curl http://localhost:18081/metrics
```

Para una agencia real: `python -m ingestion crear-clave --source-id <fuente>` (desde la raiz del
backend), entregarle la clave por un canal seguro, agregar su fuente al registro
(`aws_s3_object.fuentes` en `main.tf`, `receptor = "HTTP_PUSH"`) y la entrada con el hash en
`extra_api_keys`. Mientras no haya ALB con TLS, el 8081 solo debe abrirse a CIDR concretos de prueba.

### Monitoreo local consumiendo del Kafka en AWS

```cmd
rem Terminal 1: tunel (comando completo en el output kafka_tunnel_command)
aws ssm start-session --target <kafka_instance_id> --document-name AWS-StartPortForwardingSession --parameters portNumber=19092,localPortNumber=19092

rem Terminal 2: backend con KAFKA_BROKERS=localhost:19092 y MONITORING_FROM_BEGINNING=true
npm run start:prod
```

Kafka anuncia dos listeners: `INTERNAL` (IP privada, para la EC2 de ingesta) y `TUNNEL`
(`localhost:19092`, para el tunel). Asi el cliente local recibe una direccion que puede alcanzar.

## Costos estimados (us-east-1, encendido 24x7)

| Recurso | Costo aproximado |
|---|---|
| 2 EC2 `t3.small` (Kafka e ingesta) | 2 x 0,0208 USD/h, ~30 USD/mes |
| 2 IPv4 publicas (solo salida) | 2 x 0,005 USD/h, ~7,2 USD/mes |
| EBS gp3 2 x 20 GB | ~3,2 USD/mes |
| S3 (40 MB + ~220.000 solicitudes/mes: checkpoint y particiones de cada tick) | ~0,3 USD/mes |
| Endpoint gateway S3 | ~0 |
| **Total** | **~41 USD/mes, ~0,06 USD por hora de laboratorio** |

El Learner Lab detiene las EC2 al cerrar la sesion y las vuelve a encender al abrirla (la IP
privada se conserva y Docker reinicia los contenedores). Para dejar de reproducir el historico sin
destruir nada: `terraform apply -var replay_enabled=false` (reemplaza la EC2 de ingesta; el
normalizador sigue arriba).

```cmd
rem Borrar todo (el bucket se vacia: force_destroy_bucket = true)
terraform destroy
```

## Decisiones y limitaciones

- **Kafka en EC2 de un nodo**: suficiente para la prueba de concepto, sin replicacion ni
  autenticacion (solo accesible dentro de la VPC). Amazon MSK es la alternativa administrada, con
  un costo mucho mayor.
- **Receptor sin ALB ni TLS**: hoy solo lo usa el replay, dentro de la instancia. El ALB con
  ACM y la regla `ingest.<dominio>` (seccion 5.2 de `docs/eventos-kafka.md`) se agregan cuando
  haya una agencia real; entonces su security group va en `receiver_ingress_sg_ids`.
- **API key en el estado de Terraform**: `random_password` guarda la clave en el estado (cifrado en
  el bucket de estado). Es la del replay; las de agencias solo entran como hash.
- **Proveedor `random` y SSM** agregados en la etapa 2; no probados todavia en el Learner Lab.
- **Un solo replay y un solo normalizador**: si un tick se repite (reinicio antes de guardar el
  checkpoint), el normalizador produce los mismos `event_id` y Monitoreo descarta el duplicado.
- **La imagen se construye en la instancia** (sin ECR): mas lento al arrancar, pero sin otro
  servicio que pagar ni permisos que el laboratorio no da.
- **Fuera de alcance**: `lake-sink` (copia de los topics a S3) y el despliegue del backend NestJS
  (Monitoreo).
- Validado con `terraform validate`; no desplegado todavia.
