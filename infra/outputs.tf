output "otp_url" {
  value = "http://${aws_eip.otp.public_ip}:${var.public_port}"
}

output "health_url" {
  value = "http://${aws_eip.otp.public_ip}:${var.public_port}/otp/actuators/health"
}

output "instance_id" {
  value = aws_instance.otp.id
}
