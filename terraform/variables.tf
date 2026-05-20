variable "image_name" {
  description = "Name of the Docker image to deploy (e.g., pulsecheck:latest)"
  default     = "pulsecheck:latest"
}

variable "container_name" {
  description = "Name to assign to the running container or AWS resource"
  default     = "pulsecheck"
}

variable "host_port" {
  description = "Host port to map to the container's application port"
  default     = 8000
}

variable "deployment_target" {
  description = "Target deployment platform. Valid values: \"docker\" or \"aws\""
  default     = "docker"

  validation {
    condition     = contains(["docker", "aws"], var.deployment_target)
    error_message = "deployment_target must be either \"docker\" or \"aws\"."
  }
}

variable "aws_region" {
  description = "AWS region to deploy resources into (used when deployment_target is \"aws\")"
  default     = "us-east-1"
}
