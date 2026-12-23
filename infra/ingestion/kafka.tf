# Kafka de un nodo (KRaft, sin ZooKeeper) en EC2 para la prueba de concepto (seccion 6.4).
# Sin puertos abiertos a internet: la EC2 de ingesta entra por 9092 (IP privada) y las personas
# por un tunel de SSM Session Manager al listener 19092 (ver README).

data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"]
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

resource "aws_security_group" "kafka" {
  name_prefix = "${var.name}-kafka-"
  description = "Kafka privado: 9092 solo desde la EC2 de ingesta"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description     = "Kafka desde la EC2 de ingesta"
    from_port       = 9092
    to_port         = 9092
    protocol        = "tcp"
    security_groups = [aws_security_group.ingestion.id]
  }

  # Salida para instalar Docker, bajar la imagen de Kafka y hablar con SSM.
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

resource "aws_instance" "kafka" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.kafka_instance_type
  subnet_id              = data.aws_subnets.default.ids[0]
  vpc_security_group_ids = [aws_security_group.kafka.id]
  iam_instance_profile   = "LabInstanceProfile" # incluye SSM: acceso sin SSH ni puertos abiertos
  # IP publica solo para salir a internet (sin NAT); el security group no admite entradas publicas.
  associate_public_ip_address = true

  root_block_device {
    volume_size = 20
    volume_type = "gp3"
  }

  metadata_options {
    http_tokens = "required" # IMDSv2
  }

  user_data = templatefile("${path.module}/kafka_user_data.sh.tftpl", {
    kafka_image = var.kafka_image
    topics      = ["telemetry.raw", "telemetry.raw.rejected", "telemetry.vehicle-position"]
    partitions  = var.kafka_topic_partitions
  })
  user_data_replace_on_change = true

  # La AMI es "la Ubuntu 24.04 mas reciente": cuando Canonical publica una nueva, sin esto el
  # siguiente apply reemplaza el broker y se pierden los mensajes retenidos y los offsets de los
  # grupos (paso el 18 de diciembre de 2026). Para actualizar el sistema: terraform apply -replace.
  lifecycle {
    ignore_changes = [ami]
  }

  tags = { Name = "${var.name}-kafka" }
}
