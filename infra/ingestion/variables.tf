variable "region" {
  type    = string
  default = "us-east-1"
}

variable "name" {
  type    = string
  default = "mobi-ingestion"
}

# Rol unico disponible en AWS Academy Learner Lab (no se pueden crear roles IAM).
variable "lambda_role_name" {
  type    = string
  default = "LabRole"
}

variable "kafka_instance_type" {
  type    = string
  default = "t3.small"
}

variable "kafka_image" {
  type    = string
  default = "apache/kafka:3.9.1"
}

variable "kafka_topic_partitions" {
  type    = number
  default = 3
}

# Paquete de la Lambda generado por ingestion/scripts/build_lambda.py
variable "lambda_zip" {
  type    = string
  default = "../../ingestion/build/lambda.zip"
}

# Ventana del historico que se reproduce (hora local). Por defecto el 19 de marzo de 2026 (041 I).
variable "replay" {
  type = object({
    run_id         = string
    inicio         = string
    fin            = string
    modo           = string
    velocidad      = number
    max_atraso_min = number
  })
  default = {
    run_id         = "replay-20260319"
    inicio         = "2026-03-19T00:00:00"
    fin            = "2026-03-19T23:59:59"
    modo           = "alineado"
    velocidad      = 1
    max_atraso_min = 10
  }
}

# Apagar (false) para detener la publicacion sin destruir nada.
variable "tick_enabled" {
  type    = bool
  default = true
}

# Ejecuta la Lambda "preparar" al aplicar (y de nuevo si cambian los CSV o la configuracion).
variable "prepare_on_apply" {
  type    = bool
  default = true
}

# true permite terraform destroy aunque el bucket tenga objetos (laboratorio).
variable "force_destroy_bucket" {
  type    = bool
  default = true
}
