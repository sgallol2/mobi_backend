# OTP_BASE_URL del backend desplegado en la misma VPC. La IP privada se conserva al apagar y encender
# la instancia; cambia si Terraform la reemplaza.
output "otp_base_url" {
  value = "http://${aws_instance.otp.private_ip}:8080"
}

output "instance_id" {
  value = aws_instance.otp.id
}

output "security_group_id" {
  value = aws_security_group.otp.id
}

output "graph_version" {
  value = local.grafo.version
}
