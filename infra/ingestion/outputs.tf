output "bucket" {
  value = aws_s3_bucket.ingestion.id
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
# (o ingestion-replay) y sudo tail /var/log/ingestion-setup.log
output "ingestion_session_command" {
  value = "aws ssm start-session --target ${aws_instance.ingestion.id}"
}
