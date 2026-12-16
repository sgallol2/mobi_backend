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

# La version de OTP, el bbox del Valle de Aburra y la fuente de OSM se leen de versions.json
# (fuente unica compartida con ingestion/tools/routing_data y la visualizacion de mapas).

# Puerto publico. 80 porque algunas redes bloquean puertos no estandar.
variable "public_port" {
  type    = number
  default = 80
}
