# main.tf
#
# Conditionally provisions either a local Docker container or an AWS EC2 instance
# depending on the value of var.deployment_target ("docker" or "aws").
#
# To switch targets, change deployment_target in variables.tf (or via -var flag).
# No other .tf file needs to be modified.

locals {
  is_docker = var.deployment_target == "docker"
  is_aws    = var.deployment_target == "aws"
}

# ---------------------------------------------------------------------------
# Docker deployment
# ---------------------------------------------------------------------------

resource "docker_image" "pulsecheck" {
  count = local.is_docker ? 1 : 0

  name         = var.image_name
  keep_locally = true
}

resource "docker_container" "pulsecheck" {
  count = local.is_docker ? 1 : 0

  name  = var.container_name
  image = docker_image.pulsecheck[0].image_id

  ports {
    internal = 8000
    external = var.host_port
  }

  restart = "unless-stopped"
}

# ---------------------------------------------------------------------------
# AWS deployment
# ---------------------------------------------------------------------------

# Fetch the latest Amazon Linux 2023 AMI for the configured region.
data "aws_ami" "amazon_linux" {
  count = local.is_aws ? 1 : 0

  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-*-x86_64"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

resource "aws_security_group" "pulsecheck" {
  count = local.is_aws ? 1 : 0

  name        = "${var.container_name}-sg"
  description = "Allow inbound traffic on the PulseCheck service port"

  ingress {
    description = "PulseCheck service port"
    from_port   = var.host_port
    to_port     = var.host_port
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    description = "Allow all outbound traffic"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.container_name}-sg"
  }
}

resource "aws_instance" "pulsecheck" {
  count = local.is_aws ? 1 : 0

  ami                    = data.aws_ami.amazon_linux[0].id
  instance_type          = "t3.micro"
  vpc_security_group_ids = [aws_security_group.pulsecheck[0].id]

  # Install Docker and run the PulseCheck image on first boot.
  user_data = <<-EOF
    #!/bin/bash
    set -e
    dnf install -y docker
    systemctl enable --now docker
    docker pull ${var.image_name}
    docker run -d \
      --name ${var.container_name} \
      --restart unless-stopped \
      -p ${var.host_port}:8000 \
      ${var.image_name}
  EOF

  tags = {
    Name = var.container_name
  }
}
