# Infraestructura del flujo de ingesta 6.3

```
                 ┌──────────────── VPC por defecto ────────────────────────────┐
S3 (bucket)      │                                                             │
 raw/ config/ ◄──┼── endpoint gateway S3 ──┐                                   │
 trabajo/        │                         │                                   │
                 │   Lambda preparar ──────┤ (al aplicar)                      │
EventBridge ─────┼─► Lambda tick ──────────┘── 9092 ──► EC2 Kafka (KRaft)      │
 rate(1 minute)  │                                       topic telemetry.      │
                 │                                       vehicle-position (3p) │
                 └───────────────────────────────────────── ▲ ─────────────────┘
                                                            │ tunel SSM 19092
                                               Monitoreo local (NestJS)
```

| Recurso | Para que |
|---|---|
| `aws_s3_bucket.ingestion` | `raw/` (CSV de la Secretaria, GTFS, placas accesibles; fuente de verdad), `config/replay_041.json`, `trabajo/` (particiones por hora y checkpoints) |
| `aws_lambda_function.preparar` | Lee el CSV una vez y lo deja particionado. Terraform la ejecuta al aplicar y cuando cambian datos, configuracion o codigo |
| `aws_lambda_function.tick` + `aws_cloudwatch_event_rule.tick` | Cada minuto publica en Kafka lo que corresponde al reloj de replay |
| `aws_instance.kafka` | Kafka de un nodo en Docker (`apache/kafka`, sin ZooKeeper) |
| `aws_vpc_endpoint.s3` | La Lambda en la VPC llega a S3 sin NAT Gateway (el NAT costaria ~32 USD/mes) |
| Security groups | Kafka solo acepta 9092 desde las Lambdas; nada abierto a internet |

Pensado para **AWS Academy Learner Lab** (como `infra/` e `infra/cognito`): usa `LabRole` para las
Lambdas y `LabInstanceProfile` (con SSM) para la EC2, porque el laboratorio no permite crear roles.

## Requisitos

- Terraform >= 1.10, AWS CLI v2 y, para el tunel, el
  [Session Manager plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html).
- Credenciales del Learner Lab (AWS Details -> AWS CLI) en `~/.aws/credentials`. Caducan con la
  sesion del laboratorio.

## Despliegue

```cmd
rem 1. Paquete de la Lambda (desde la raiz del backend)
ingestion\.venv\Scripts\python ingestion\scripts\build_lambda.py

rem 2. Terraform
cd infra\ingestion
terraform init
terraform plan
terraform apply
```

Al terminar, `preparar_result` muestra cuantos registros quedaron listos. La EC2 tarda unos 3
minutos en instalar Docker y levantar Kafka: los primeros ticks fallan hasta entonces y el
siguiente retoma desde el checkpoint (saltando hacia adelante si el atraso supera 10 minutos).

## Verificacion

```cmd
rem Logs de los ticks (publicados, vehiculos, saltos)
aws logs tail /aws/lambda/mobi-ingestion-tick --follow

rem Estado de Kafka dentro de la EC2 (sin SSH)
aws ssm start-session --target <kafka_instance_id>
sudo tail /var/log/kafka-setup.log
```

### Monitoreo local consumiendo del Kafka en AWS

```cmd
rem Terminal 1: tunel (comando completo en el output kafka_tunnel_command)
aws ssm start-session --target <kafka_instance_id> --document-name AWS-StartPortForwardingSession --parameters portNumber=19092,localPortNumber=19092

rem Terminal 2: backend con KAFKA_BROKERS=localhost:19092 y MONITORING_FROM_BEGINNING=true
npm run start:prod
```

Kafka anuncia dos listeners: `INTERNAL` (IP privada, para la Lambda) y `TUNNEL`
(`localhost:19092`, para el tunel). Asi el cliente local recibe una direccion que puede alcanzar.

## Costos estimados (us-east-1, encendido 24x7)

| Recurso | Costo aproximado |
|---|---|
| EC2 `t3.small` | 0,0208 USD/h, ~15 USD/mes |
| IPv4 publica de la EC2 (solo salida) | 0,005 USD/h, ~3,6 USD/mes |
| EBS gp3 20 GB | ~1,6 USD/mes |
| Lambda tick (43.200 invocaciones/mes, ~1 s, 512 MB) | ~0,4 USD/mes |
| S3 (40 MB + ~260.000 solicitudes/mes) | ~0,3 USD/mes |
| Endpoint gateway S3, EventBridge, logs (7 dias) | ~0 |
| **Total** | **~21 USD/mes, ~0,03 USD por hora de laboratorio** |

El Learner Lab detiene la EC2 al cerrar la sesion y la vuelve a encender al abrirla (la IP privada
se conserva). Para no gastar invocaciones mientras no se usa: `terraform apply -var tick_enabled=false`.

```cmd
rem Borrar todo (el bucket se vacia: force_destroy_bucket = true)
terraform destroy
```

`terraform destroy` puede tardar ~20 minutos en borrar las interfaces de red de las Lambdas en VPC.

## Decisiones y limitaciones

- **Kafka en EC2 de un nodo**: suficiente para la prueba de concepto, sin replicacion ni
  autenticacion (solo accesible dentro de la VPC). Amazon MSK es la alternativa administrada, con
  un costo mucho mayor.
- **Sin concurrencia reservada para el tick**: el Learner Lab limita la concurrencia de la cuenta.
  Si dos ticks se cruzan, publican eventos con el mismo `event_id` y Monitoreo descarta el
  duplicado.
- **Fuera de alcance**: el paso 7 de la seccion 6.3 (consumidor historico a S3/Parquet) y el
  despliegue del backend NestJS (Monitoreo).
- No validado con `terraform validate` ni desplegado todavia.
