variable "region" {
  type    = string
  default = "us-east-1"
}

variable "name" {
  type    = string
  default = "mobi-otp"
}

variable "instance_type" {
  type    = string
  default = "t3.large"
}

variable "otp_version" {
  type    = string
  default = "2.8.1"
}

# bbox Valle de Aburrá: minLon,minLat,maxLon,maxLat
variable "bbox" {
  type    = string
  default = "-75.80,5.98,-75.25,6.50"
}

# Puerto publico. 80 porque algunas redes bloquean puertos no estandar.
variable "public_port" {
  type    = number
  default = 80
}
