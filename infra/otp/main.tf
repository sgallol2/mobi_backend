locals {
  versions = jsondecode(file("${path.module}/versions.json"))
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
  description = "OpenTripPlanner publico 8080"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description = "OTP"
    from_port   = var.public_port
    to_port     = var.public_port
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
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
  ami                         = data.aws_ami.ubuntu.id
  instance_type               = var.instance_type
  subnet_id                   = data.aws_subnets.default.ids[0]
  vpc_security_group_ids      = [aws_security_group.otp.id]
  iam_instance_profile        = "LabInstanceProfile"
  associate_public_ip_address = true

  root_block_device {
    volume_size = 30
    volume_type = "gp3"
  }

  user_data = templatefile("${path.module}/user_data.sh.tftpl", {
    otp_image     = local.versions.otp.image
    otp_version   = local.versions.otp.tag
    osm_source    = local.versions.osm.source
    osm_strategy  = local.versions.osm.osmium_strategy
    bbox          = local.versions.osm.bbox
    public_port   = var.public_port
    build_config  = trimspace(file("${path.module}/config/build-config.json"))
    otp_config    = trimspace(file("${path.module}/config/otp-config.json"))
    router_config = trimspace(file("${path.module}/config/router-config.json"))
  })
  user_data_replace_on_change = true

  tags = { Name = var.name }
}

resource "aws_eip" "otp" {
  instance = aws_instance.otp.id
  domain   = "vpc"
  tags     = { Name = var.name }
}
