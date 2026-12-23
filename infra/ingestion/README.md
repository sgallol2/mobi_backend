# Infraestructura de la ingesta de telemetria

```mermaid
flowchart TB
    S3[("S3 (bucket)<br/>raw/ config/ codigo/<br/>trabajo/ trusted/")]
    SSM["SSM Parameter Store<br/>replay-api-key"]
    MON["Monitoreo local<br/>(NestJS)"]
    PC["Equipo local<br/>(pruebas del receptor)"]

    subgraph VPC["VPC por defecto"]
        VPCE["Endpoint gateway S3"]
        subgraph EC2I["EC2 de ingesta (Docker, red mobi-ingestion)"]
            REP["ingestion-replay<br/>agencia simulada"]
            REC["ingestion-receiver<br/>:8081"]
            NOR["ingestion-normalizer"]
            LS["ingestion-lake-sink"]
        end
        subgraph EC2K["EC2 Kafka (KRaft)"]
            KAF{{"telemetry.raw<br/>telemetry.raw.rejected<br/>telemetry.vehicle-position"}}
        end
    end

    S3 <--> VPCE <-->|"codigo, config, trabajo"| EC2I
    SSM -->|"API key al arrancar"| REP
    REP -->|HTTP| REC
    REC -->|"9092 · raw"| KAF
    NOR <-->|"9092 · lee raw;<br/>publica vehicle-position y rejected"| KAF
    KAF -->|"9092 · los tres topics"| LS
    LS -->|"raw/telemetry, raw/quarantine,<br/>trusted/vehicle_position"| VPCE
    MON -.->|"tunel SSM 19092"| KAF
    PC -.->|"tunel SSM 18081"| REC
```

| Recurso | Para que |
|---|---|
| Bucket `mobi-ingestion-<cuenta>` (se crea con la CLI; Terraform lo lee con `data.aws_s3_bucket`) | `raw/` (CSV de la Secretaria, GTFS, placas accesibles; fuente de verdad), `config/` (replay, receptor, credenciales con hashes, normalizador, registro de fuentes), `codigo/` (lo que necesita la imagen), `trabajo/` (particiones por hora y checkpoint del replay) y el lago que escribe lake-sink: `raw/telemetry/` y `raw/quarantine/` (JSONL.gz) y `trusted/vehicle_position/` (Parquet) |
| `aws_instance.ingestion` | EC2 de ingesta (opcion A de `docs/eventos-kafka.md`, seccion 5.2): construye `ingestion/Dockerfile` y levanta `ingestion-receiver` (puerto 8081), `ingestion-normalizer`, `ingestion-lake-sink` (escribe en S3 cada `lake_sink_cada_s`, 120 s por defecto) y, si `replay_enabled`, `preparar` + `ingestion-replay`, que envia al receptor. Aqui ira el consultor (etapa 3) |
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

El bucket se crea una vez con la CLI, antes del primer `apply`: el recurso `aws_s3_bucket` de
Terraform lee la configuracion de Object Lock y el SCP del Learner Lab niega esa lectura
(`s3:GetBucketObjectLockConfiguration`), asi que Terraform solo lo referencia.

```powershell
$CUENTA = aws sts get-caller-identity --query Account --output text
aws s3api create-bucket --bucket "mobi-ingestion-$CUENTA" --region us-east-1
```

En otra cuenta, el estado de Terraform va en un bucket propio
(`aws s3api create-bucket --bucket "mobi-otp-tfstate-$CUENTA"`) y se indica al inicializar:
`terraform init -reconfigure -backend-config="bucket=mobi-otp-tfstate-$CUENTA"`.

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
sudo docker logs -f ingestion-lake-sink

rem Lo que escribio lake-sink (rutas en el output lake_uris; aparece cada lake_sink_cada_s)
aws s3 ls --recursive s3://<bucket>/trusted/vehicle_position/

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

### Prueba de carga del receptor en la EC2

Mide el receptor en la `t3.small` real (resultados locales y en AWS en `docs/pruebas-ingesta.md`; decision en `docs/eventos-kafka.md`, seccion 5.8).
Usa un receptor aparte (`carga-receptor`, puerto 8082) que escribe en el topic `carga.raw`, para
no mezclar los mensajes de prueba con la telemetria: el normalizador y lake-sink no lo leen. El
generador (`ingestion/scripts/carga_receptor.py`) va en la imagen.

```bash
# 1. En la EC2 de Kafka: topic de prueba
sudo docker exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server 127.0.0.1:19092 \
  --create --topic carga.raw --partitions 3 --replication-factor 1

# 2. En la EC2 de ingesta: fuente y clave de prueba (solo existen en este receptor)
KAFKA=$(sudo docker inspect ingestion-normalizer --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n 's/^KAFKA_BOOTSTRAP=//p')
CLAVE=$(openssl rand -hex 32); HASH=$(printf %s "$CLAVE" | sha256sum | cut -d' ' -f1)
mkdir -p /tmp/carga && cd /tmp/carga
echo '{"fuentes":[{"source_id":"prueba_carga","receptor":"HTTP_PUSH","simulada":true,"formato":"mobi_json_v1","limite_por_minuto":100000000,"activa":true}]}' > fuentes.json
echo "{\"claves\":[{\"source_id\":\"prueba_carga\",\"sha256\":\"$HASH\",\"nombre\":\"prueba de carga\",\"activa\":true}]}" > credenciales.json
echo '{"fuentes_uri":"fuentes.json","credenciales_uri":"credenciales.json","kafka":{"topic":"carga.raw"},"max_bytes":1048576,"receiver_id":"http-carga"}' > receptor.json
sudo docker run -d --name carga-receptor --network mobi-ingestion -e KAFKA_BOOTSTRAP=$KAFKA \
  -v /tmp/carga:/carga:ro mobi-ingestion recibir --config /carga/receptor.json --puerto 8082

# 3. Casos (conexiones, segundos, posiciones por solicitud); una linea JSON por caso
for N in 1 25 500; do for C in 1 10 50; do
  sudo docker run --rm --network mobi-ingestion --entrypoint python mobi-ingestion \
    ingestion/scripts/carga_receptor.py carga-receptor 8082 "$CLAVE" $C 20 $N
done; done | tee resultados.txt
# En otra sesion, mientras corre: sudo docker stats carga-receptor

# 4. Limpiar (en la EC2 de Kafka: kafka-topics.sh ... --delete --topic carga.raw)
sudo docker rm -f carga-receptor && rm -rf /tmp/carga
```

El generador corre en la misma instancia y le quita CPU al receptor; la `t3.small` gasta creditos
de CPU mientras dura la prueba (unos 3 minutos con los 9 casos).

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
rem Borrar todo. El bucket no es de Terraform: se vacia y borra aparte
terraform destroy
aws s3 rb s3://mobi-ingestion-<cuenta> --force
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
- **Proveedor `random` y SSM** agregados en la etapa 2; funcionan en el Learner Lab.
- **Un solo replay y un solo normalizador**: si un tick se repite (reinicio antes de guardar el
  checkpoint), el normalizador produce los mismos `event_id` y Monitoreo descarta el duplicado.
- **La imagen se construye en la instancia** (sin ECR): mas lento al arrancar, pero sin otro
  servicio que pagar ni permisos que el laboratorio no da.
- **lake-sink en la EC2 de ingesta**, no en la de Kafka: un fallo suyo solo atrasa el lago y no
  compite por memoria con el broker. Escribe en este mismo bucket; las tablas de Glue y Athena
  todavia no se crean.
- **AMI fija despues de crear**: las EC2 usan la Ubuntu 24.04 mas reciente al crearse, con
  `ignore_changes = [ami]`. Sin eso, cada AMI nueva de Canonical reemplazaba el broker en el
  siguiente `apply` (paso el 18 de diciembre de 2026) y se perdian los mensajes retenidos y los
  offsets. Para actualizar el sistema a proposito: `terraform apply -replace=aws_instance.kafka`.
- **Fuera de alcance**: el despliegue del backend NestJS (Monitoreo).
- **Desplegado y probado en el AWS Academy Learner Lab (diciembre de 2026)**: replay, receptor,
  normalizador y lake-sink funcionando de punta a punta, con archivos en `raw/telemetry/`,
  `raw/quarantine/` y `trusted/vehicle_position/`. Unico ajuste: el bucket se crea con la CLI
  (ver Despliegue) por el SCP que niega la lectura de Object Lock.
