variable "region" {
  type    = string
  default = "us-east-1"
}

variable "name" {
  type    = string
  default = "mobi-ingestion"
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

# Receptores y normalizador. preparar carga el CSV completo en memoria (la Lambda usaba 2 GB),
# por eso se evita una t3.micro.
variable "ingestion_instance_type" {
  type    = string
  default = "t3.small"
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

# false: la EC2 de ingesta no levanta el replay (el normalizador sigue arriba para otras fuentes).
# Cambiarlo reemplaza la instancia.
variable "replay_enabled" {
  type    = bool
  default = true
}

# Segundos de reloj real entre ticks del replay.
variable "replay_tick_s" {
  type    = number
  default = 60
}

# Segundos maximos entre escrituras de lake-sink en S3: es el atraso maximo del lago respecto a
# Kafka. Menos tiempo, mas archivos pequenos (unos 3.600 al dia con 120 s); la compactacion los une.
variable "lake_sink_cada_s" {
  type    = number
  default = 120
}

# Receptor HTTP (puerto 8081): quien puede llegar. Vacios por defecto: solo el replay, dentro de
# la instancia. Para un ALB, su security group; CIDR solo para pruebas puntuales.
variable "receiver_ingress_cidrs" {
  type    = list(string)
  default = []
}

variable "receiver_ingress_sg_ids" {
  type    = list(string)
  default = []
}

# API keys de agencias reales (solo hashes): python -m ingestion crear-clave --source-id ...
variable "extra_api_keys" {
  type = list(object({
    source_id = string
    sha256    = string
    nombre    = string
    activa    = bool
  }))
  default = []
}
