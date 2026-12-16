# EC2 de ingesta (docs/eventos-kafka.md, seccion 5.2, opcion A): contenedores de la ingesta con
# Docker. Hoy: receptor de replay (agencia simulada) -> telemetry.raw -> normalizador ->
# telemetry.vehicle-position. Luego, aqui mismo, el receptor HTTP y el consultor (etapas 2 y 3).
#
# El codigo se sube a S3 (codigo/) y la instancia construye la imagen con ingestion/Dockerfile.
# Si cambia el codigo o la configuracion, cambia user_data y Terraform reemplaza la instancia
# (no guarda estado propio: el checkpoint del replay vive en S3 y las posiciones en Kafka).

locals {
  config_uri      = "s3://${aws_s3_bucket.ingestion.id}/${aws_s3_object.config.key}"
  kafka_bootstrap = "${aws_instance.kafka.private_ip}:9092"
  backend_dir     = "${path.module}/../.."

  # Solo lo que necesita la imagen: paquete Python, Dockerfile, dependencias y contratos
  # (sin .venv, datos, pruebas ni herramientas).
  patrones_ingesta = [
    "*.py", "Dockerfile", "requirements.txt", "application/*.py", "domain/*.py",
    "infrastructure/*.py", "infrastructure/entrypoints/*.py", "infrastructure/contracts/__init__.py",
    "scripts/gen_proto.py",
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
  bucket      = aws_s3_bucket.ingestion.id
  key         = "codigo/${each.key}"
  source      = each.value
  source_hash = filemd5(each.value)
}

resource "aws_security_group" "ingestion" {
  name_prefix = "${var.name}-ec2-"
  description = "EC2 de ingesta: solo salida (S3 por endpoint, Kafka por IP privada, imagenes)"
  vpc_id      = data.aws_vpc.default.id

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
  # IP publica solo para salir a internet (Docker, imagenes); el security group no admite entradas.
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
    bucket          = aws_s3_bucket.ingestion.id
    kafka_bootstrap = local.kafka_bootstrap
    config_replay   = local.config_uri
    config_norm     = "s3://${aws_s3_bucket.ingestion.id}/${aws_s3_object.config_normalizador.key}"
    replay_enabled  = var.replay_enabled
    replay_tick_s   = var.replay_tick_s
    # Solo para reemplazar la instancia cuando cambian el codigo o la configuracion.
    version = sha256(join(",", [local.codigo_hash, aws_s3_object.config.etag,
    aws_s3_object.config_normalizador.etag, aws_s3_object.fuentes.etag]))
  })
  user_data_replace_on_change = true

  # La imagen se construye con lo que ya esta en S3; Kafka debe existir para crear los topics.
  depends_on = [aws_s3_object.codigo, aws_s3_object.raw, aws_vpc_endpoint.s3, aws_instance.kafka]

  tags = { Name = "${var.name}-ec2" }
}
