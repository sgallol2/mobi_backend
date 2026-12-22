variable "region" {
  type    = string
  default = "us-east-1"
}

variable "name" {
  type    = string
  default = "mobi-otp"
}

# T5 (poc/routing/README.md): alcanza para desarrollar; para el piloto, medir una c7i.large. El Learner
# Lab no permite xlarge.
variable "instance_type" {
  type    = string
  default = "t3.medium"
}

# Heap de Java. Dejar al menos 1 GB libre para el sistema y Docker.
variable "heap" {
  type    = string
  default = "2g"
}

# Security groups que pueden llamar a OTP (el del backend). Vacio: solo por el tunel de SSM.
variable "ingress_sg_ids" {
  type    = list(string)
  default = []
}

# La version de OTP y las entradas del grafo se leen de versions.json; el grafo vigente, de grafo.json.
