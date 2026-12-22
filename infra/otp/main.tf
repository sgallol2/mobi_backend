# Motor de rutas de la aplicacion: una EC2 que sirve con OTP el grafo fijado en grafo.json.
# Privado: solo entra lo que se autorice (el backend). El grafo lo construye antes una EC2 temporal
# (construir_grafo.sh). Se despliega con desplegar.sh; ver README.md.

data "aws_caller_identity" "current" {}

locals {
  versions = jsondecode(file("${path.module}/versions.json"))
  grafo    = jsondecode(file("${path.module}/grafo.json"))
  # Lo crea desplegar.sh: el SCP del Learner Lab impide gestionar buckets con Terraform.
  bucket    = "mobi-routing-${data.aws_caller_identity.current.account_id}"
  otp_image = "${local.versions.otp.image}:${local.versions.otp.tag}"
}

# Se sube al final de la construccion: si no existe, el grafo no esta completo y el plan falla.
data "aws_s3_object" "grafo" {
  bucket = local.bucket
  key    = "graphs/${local.grafo.version}/graph.obj.sha256"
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

data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"]
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

resource "aws_security_group" "otp" {
  name_prefix = "${var.name}-"
  description = "OTP: solo desde el backend"
  vpc_id      = data.aws_vpc.default.id

  # Cerrado por defecto. Backend en AWS: su security group en ingress_sg_ids. Desde un equipo
  # local: desplegar.sh tunel, que no necesita abrir nada.
  dynamic "ingress" {
    for_each = length(var.ingress_sg_ids) > 0 ? [1] : []
    content {
      description     = "OTP (backend)"
      from_port       = 8080
      to_port         = 8080
      protocol        = "tcp"
      security_groups = var.ingress_sg_ids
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

resource "aws_instance" "otp" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.instance_type
  subnet_id              = data.aws_subnets.default.ids[0]
  vpc_security_group_ids = [aws_security_group.otp.id]
  iam_instance_profile   = "LabInstanceProfile" # S3 y SSM; el laboratorio no permite crear roles
  # IP publica solo para salir a internet sin NAT Gateway; el security group no deja entrar.
  associate_public_ip_address = true

  root_block_device {
    volume_size = 20
    volume_type = "gp3"
    encrypted   = true
  }

  metadata_options {
    http_tokens                 = "required" # IMDSv2
    http_put_response_hop_limit = 2          # los contenedores obtienen las credenciales del rol
  }

  user_data = templatefile("${path.module}/user_data.sh.tftpl", {
    region        = var.region
    otp_image     = local.otp_image
    graph_uri     = trimsuffix("s3://${local.bucket}/${data.aws_s3_object.grafo.key}", ".sha256")
    heap          = var.heap
    otp_config    = trimspace(file("${path.module}/config/otp-config.json"))
    router_config = trimspace(file("${path.module}/config/router-config.piloto.json"))
  })
  user_data_replace_on_change = true

  lifecycle {
    ignore_changes = [ami] # no reemplazar solo porque salio una AMI nueva
    precondition {
      condition     = local.grafo.imagen == local.otp_image
      error_message = "grafo.json se construyo con otra version de OTP que la de versions.json: corre grafo_compartido.py fijar y desplegar.sh grafo."
    }
  }

  tags = { Name = var.name }
}
