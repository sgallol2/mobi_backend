# EC2 de ingesta (docs/eventos-kafka.md, seccion 5.2, opcion A): contenedores de la ingesta con
# Docker. Hoy: replay (agencia simulada) -> receptor HTTP -> telemetry.raw -> normalizador ->
# telemetry.vehicle-position, y lake-sink (los tres topics -> S3 Raw y Trusted). Luego, aqui mismo,
# el consultor de feeds (etapa 3).
#
# El codigo se sube a S3 (codigo/) y la instancia construye la imagen con ingestion/Dockerfile.
# Si cambia el codigo o la configuracion, cambia user_data y Terraform reemplaza la instancia
# (no guarda estado propio: el checkpoint del replay vive en S3 y las posiciones en Kafka).

locals {
  config_uri      = "s3://${data.aws_s3_bucket.ingestion.id}/${aws_s3_object.config.key}"
  kafka_bootstrap = "${aws_instance.kafka.private_ip}:9092"
  backend_dir     = "${path.module}/../.."

  # Solo lo que necesita la imagen: paquete Python, Dockerfile, dependencias y contratos
  # (sin .venv, datos, pruebas ni herramientas). carga_receptor.py: prueba de carga desde la EC2.
  patrones_ingesta = [
    "*.py", "Dockerfile", "requirements.txt", "application/*.py", "domain/*.py",
    "infrastructure/*.py", "infrastructure/entrypoints/*.py", "infrastructure/contracts/__init__.py",
    "scripts/gen_proto.py", "scripts/carga_receptor.py",
  ]
  codigo = merge(
    { for f in flatten([for p in local.patrones_ingesta : fileset("${local.backend_dir}/ingestion", p)]) :
    "ingestion/${f}" => "${local.backend_dir}/ingestion/${f}" },
    { for f in fileset("${local.backend_dir}/libs/contracts/proto", "**/*.proto") :
    "libs/contracts/proto/${f}" => "${local.backend_dir}/libs/contracts/proto/${f}" },
  )
  codigo_hash = sha256(join(",", [for k in sort(keys(local.codigo)) : "${k}:${filemd5(local.codigo[k])}"]))
}

resource "aws_s3_object" "codigo" {
  for_each    = local.codigo
  bucket      = data.aws_s3_bucket.ingestion.id
  key         = "codigo/${each.key}"
  source      = each.value
  source_hash = filemd5(each.value)
}

# --- Receptor HTTP -----------------------------------------------------------------------------

# API key del replay (la agencia simulada). En S3 solo va su hash; la clave, en SSM cifrada.
resource "random_password" "replay_api_key" {
  length  = 43
  special = false
}

locals {
  replay_api_key = "mobi_${random_password.replay_api_key.result}"
}

resource "aws_ssm_parameter" "replay_api_key" {
  name        = "/${var.name}/replay-api-key"
  description = "API key con la que el replay envia al receptor HTTP"
  type        = "SecureString"
  value       = local.replay_api_key
}

# Hashes de las API keys de las agencias. Para una agencia real: python -m ingestion crear-clave
# y agregar la entrada aqui (o en extra_api_keys).
resource "aws_s3_object" "credenciales" {
  bucket       = data.aws_s3_bucket.ingestion.id
  key          = "config/credenciales.json"
  content_type = "application/json"
  content = jsonencode({
    claves = concat([{
      source_id = local.source_id
      sha256    = sha256(local.replay_api_key)
      nombre    = "replay (agencia simulada)"
      activa    = true
    }], var.extra_api_keys)
  })
}

resource "aws_s3_object" "config_receptor" {
  bucket       = data.aws_s3_bucket.ingestion.id
  key          = "config/receptor.json"
  content_type = "application/json"
  content = jsonencode({
    fuentes_uri      = "s3://${data.aws_s3_bucket.ingestion.id}/${aws_s3_object.fuentes.key}"
    credenciales_uri = "s3://${data.aws_s3_bucket.ingestion.id}/${aws_s3_object.credenciales.key}"
    kafka            = { topic = "telemetry.raw" }
    max_bytes        = 1048576
    receiver_id      = "http-ec2"
  })
}

resource "aws_security_group" "ingestion" {
  name_prefix = "${var.name}-ec2-"
  description = "EC2 de ingesta: salida, y el receptor HTTP solo desde lo que se autorice"
  vpc_id      = data.aws_vpc.default.id

  # Receptor HTTP: cerrado por defecto. Para un ALB, su security group en receiver_ingress_sg_ids;
  # para pruebas, CIDR en receiver_ingress_cidrs (nunca 0.0.0.0/0 sin TLS delante).
  dynamic "ingress" {
    for_each = length(var.receiver_ingress_cidrs) > 0 ? [1] : []
    content {
      description = "Receptor HTTP (CIDR autorizados)"
      from_port   = 8081
      to_port     = 8081
      protocol    = "tcp"
      cidr_blocks = var.receiver_ingress_cidrs
    }
  }

  dynamic "ingress" {
    for_each = length(var.receiver_ingress_sg_ids) > 0 ? [1] : []
    content {
      description     = "Receptor HTTP (balanceador)"
      from_port       = 8081
      to_port         = 8081
      protocol        = "tcp"
      security_groups = var.receiver_ingress_sg_ids
    }
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_instance" "ingestion" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.ingestion_instance_type
  subnet_id              = data.aws_subnets.default.ids[0]
  vpc_security_group_ids = [aws_security_group.ingestion.id]
  iam_instance_profile   = "LabInstanceProfile" # S3 y SSM; el laboratorio no permite crear roles
  # IP publica para salir a internet (Docker, imagenes); entradas solo las del security group.
  associate_public_ip_address = true

  root_block_device {
    volume_size = 20
    volume_type = "gp3"
  }

  metadata_options {
    http_tokens                 = "required" # IMDSv2
    http_put_response_hop_limit = 2          # los contenedores obtienen las credenciales del rol
  }

  user_data = templatefile("${path.module}/ingestion_user_data.sh.tftpl", {
    region          = var.region
    bucket          = data.aws_s3_bucket.ingestion.id
    kafka_bootstrap = local.kafka_bootstrap
    config_replay   = local.config_uri
    config_norm     = "s3://${data.aws_s3_bucket.ingestion.id}/${aws_s3_object.config_normalizador.key}"
    config_receptor = "s3://${data.aws_s3_bucket.ingestion.id}/${aws_s3_object.config_receptor.key}"
    config_lago     = "s3://${data.aws_s3_bucket.ingestion.id}/${aws_s3_object.config_lake_sink.key}"
    ssm_api_key     = aws_ssm_parameter.replay_api_key.name
    replay_enabled  = var.replay_enabled
    replay_tick_s   = var.replay_tick_s
    # Solo para reemplazar la instancia cuando cambian el codigo o la configuracion.
    version = sha256(join(",", [local.codigo_hash, aws_s3_object.config.etag,
      aws_s3_object.config_normalizador.etag, aws_s3_object.fuentes.etag,
      aws_s3_object.credenciales.etag, aws_s3_object.config_receptor.etag,
    aws_s3_object.config_lake_sink.etag]))
  })
  user_data_replace_on_change = true

  # No se reemplaza solo porque salio una AMI nueva (ver kafka.tf); si cambia el codigo o la
  # configuracion, la instancia nueva ya toma la AMI mas reciente.
  lifecycle {
    ignore_changes = [ami]
  }

  # La imagen se construye con lo que ya esta en S3; Kafka debe existir para crear los topics.
  depends_on = [aws_s3_object.codigo, aws_s3_object.raw, aws_vpc_endpoint.s3, aws_instance.kafka]

  tags = { Name = "${var.name}-ec2" }
}
