# Flujo de ingesta 6.3: S3 -> EventBridge -> Lambda -> Kafka privado (EC2).
# Red: VPC por defecto (como infra/ e infra/cognito). Sin NAT Gateway: la Lambda llega a S3 por
# un endpoint gateway (gratis) y a Kafka por IP privada.

data "aws_caller_identity" "current" {}

data "aws_iam_role" "lambda" {
  name = var.lambda_role_name
}

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
  filter {
    name   = "default-for-az"
    values = ["true"]
  }
}

data "aws_route_tables" "default" {
  vpc_id = data.aws_vpc.default.id
}

locals {
  data_dir = "${path.module}/../../ingestion/data"
  gtfs_dir = "${local.data_dir}/gtfs/041-kml-2026.12.0"
  source_id = "secretaria_aranjuez"

  raw_files = {
    "raw/secretaria/PASAJEROS_TRANSPORTES_ARANJUEZ_SANTA_CRUZ.csv"  = "${local.data_dir}/raw/secretaria/PASAJEROS_TRANSPORTES_ARANJUEZ_SANTA_CRUZ.csv"
    "raw/secretaria/RECORRIDOS_TRANSPORTES_ARANJUEZ_SANTA_CRUZ.csv" = "${local.data_dir}/raw/secretaria/RECORRIDOS_TRANSPORTES_ARANJUEZ_SANTA_CRUZ.csv"
    "raw/flota/placas_accesibles.csv"                               = "${local.data_dir}/raw/flota/placas_accesibles.csv"
    "raw/gtfs/041-kml-2026.12.0/gtfs.zip"                           = "${local.gtfs_dir}/gtfs.zip"
  }
}

# --- S3: datos crudos, configuracion y zona de trabajo del replay ---------------------------

resource "aws_s3_bucket" "ingestion" {
  bucket        = "${var.name}-${data.aws_caller_identity.current.account_id}"
  force_destroy = var.force_destroy_bucket
}

resource "aws_s3_bucket_public_access_block" "ingestion" {
  bucket                  = aws_s3_bucket.ingestion.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "ingestion" {
  bucket = aws_s3_bucket.ingestion.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# S3 Raw es la fuente de verdad de la telemetria historica (seccion 6.4).
resource "aws_s3_object" "raw" {
  for_each    = local.raw_files
  bucket      = aws_s3_bucket.ingestion.id
  key         = each.key
  source      = each.value
  source_hash = filemd5(each.value)
}

resource "aws_s3_object" "config" {
  bucket       = aws_s3_bucket.ingestion.id
  key          = "config/replay_041.json"
  content_type = "application/json"
  content = templatefile("${path.module}/replay_config.json.tftpl", {
    bucket    = aws_s3_bucket.ingestion.id
    source_id = local.source_id
    replay    = var.replay
  })
}

# --- Red ------------------------------------------------------------------------------------

# Endpoint gateway: trafico a S3 desde la VPC sin salir a internet y sin costo.
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = data.aws_vpc.default.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = data.aws_route_tables.default.ids
  tags              = { Name = "${var.name}-s3" }
}

resource "aws_security_group" "lambda" {
  name_prefix = "${var.name}-lambda-"
  description = "Lambdas de ingesta: solo salida (S3 por endpoint, Kafka por IP privada)"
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
