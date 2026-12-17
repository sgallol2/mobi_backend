output "bucket" {
  value = data.aws_s3_bucket.ingestion.id
}

output "config_uri" {
  value = local.config_uri
}

output "kafka_instance_id" {
  value = aws_instance.kafka.id
}

output "kafka_bootstrap_vpc" {
  description = "Bootstrap para clientes dentro de la VPC"
  value       = local.kafka_bootstrap
}

output "ingestion_instance_id" {
  value = aws_instance.ingestion.id
}

# Tunel para consumir desde un equipo local (Monitoreo con KAFKA_BROKERS=localhost:19092).
output "kafka_tunnel_command" {
  value = "aws ssm start-session --target ${aws_instance.kafka.id} --document-name AWS-StartPortForwardingSession --parameters portNumber=19092,localPortNumber=19092"
}

# Abre una sesion en la EC2 de ingesta; dentro: sudo docker logs -f ingestion-normalizer
# (o ingestion-receiver, ingestion-replay, ingestion-lake-sink) y sudo tail /var/log/ingestion-setup.log
output "ingestion_session_command" {
  value = "aws ssm start-session --target ${aws_instance.ingestion.id}"
}

# Dentro de la VPC (o desde lo autorizado en el security group).
output "receiver_url_vpc" {
  value = "http://${aws_instance.ingestion.private_ip}:8081"
}

# Probar el receptor desde un equipo local: abrir el tunel y usar http://localhost:18081/docs
output "receiver_tunnel_command" {
  value = "aws ssm start-session --target ${aws_instance.ingestion.id} --document-name AWS-StartPortForwardingSession --parameters portNumber=8081,localPortNumber=18081"
}

# Lo que escribe lake-sink: aws s3 ls --recursive <uri>
output "lake_uris" {
  value = {
    raw_telemetry    = "s3://${data.aws_s3_bucket.ingestion.id}/raw/telemetry/"
    raw_quarantine   = "s3://${data.aws_s3_bucket.ingestion.id}/raw/quarantine/"
    vehicle_position = "s3://${data.aws_s3_bucket.ingestion.id}/trusted/vehicle_position/"
  }
}

output "replay_api_key_parameter" {
  description = "Parametro SSM con la API key del replay (aws ssm get-parameter --with-decryption)"
  value       = aws_ssm_parameter.replay_api_key.name
}
