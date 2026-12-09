variable "region" {
  type    = string
  default = "us-east-1"
}

variable "name" {
  type    = string
  default = "mobi"
}

# Callbacks/logouts del flujo OAuth (authorization code + PKCE). Ajustar a la URL real del frontend.
variable "callback_urls" {
  type    = list(string)
  default = ["http://localhost:5173/callback"]
}

variable "logout_urls" {
  type    = list(string)
  default = ["http://localhost:5173/"]
}

# SOLO DESARROLLO: habilita USER_PASSWORD_AUTH para obtener tokens con la AWS CLI.
# Apagar (false) para el piloto.
variable "enable_dev_auth_flow" {
  type    = bool
  default = true
}

# "INACTIVE" permite terraform destroy en desarrollo; usar "ACTIVE" en el piloto.
variable "deletion_protection" {
  type    = string
  default = "INACTIVE"
}
