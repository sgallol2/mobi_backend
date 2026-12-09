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

output "preparar_result" {
  value = var.prepare_on_apply ? jsondecode(aws_lambda_invocation.preparar[0].result) : null
}

# Tunel para consumir desde un equipo local (Monitoreo con KAFKA_BROKERS=localhost:19092).
output "kafka_tunnel_command" {
  value = "aws ssm start-session --target ${aws_instance.kafka.id} --document-name AWS-StartPortForwardingSession --parameters portNumber=19092,localPortNumber=19092"
}

output "tick_logs_command" {
  value = "aws logs tail ${aws_cloudwatch_log_group.tick.name} --follow"
}
