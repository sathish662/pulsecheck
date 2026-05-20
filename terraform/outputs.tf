output "service_url" {
  description = "URL at which the PulseCheck health endpoint is accessible"
  value = var.deployment_target == "docker" ? (
    "http://localhost:${var.host_port}/health"
  ) : (
    "http://${try(aws_instance.pulsecheck[0].public_dns, "")}:${var.host_port}/health"
  )
}

output "identifier" {
  description = "Container name (Docker) or EC2 instance ID (AWS) for the running PulseCheck service"
  value = var.deployment_target == "docker" ? (
    var.container_name
  ) : (
    try(aws_instance.pulsecheck[0].id, "")
  )
}
