terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

data "aws_ami" "ubuntu_24_04" {
  most_recent = true
  owners      = ["099720109477"] # Canonical
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

resource "aws_iam_role" "cloudguard_ec2_role" {
  name = "${var.project_name}-ec2-readonly-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "cloudguard_readonly" {
  name   = "${var.project_name}-readonly-policy"
  role   = aws_iam_role.cloudguard_ec2_role.id
  policy = file("${path.module}/../iam/cloudguard-readonly-policy.json")
}

resource "aws_iam_instance_profile" "cloudguard_profile" {
  name = "${var.project_name}-instance-profile"
  role = aws_iam_role.cloudguard_ec2_role.name
}

resource "aws_security_group" "cloudguard_sg" {
  name        = "${var.project_name}-web-sg"
  description = "Allow HTTP/HTTPS and restricted SSH to CloudGuard host"
  vpc_id      = var.vpc_id

  ingress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = [var.admin_ssh_cidr]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_instance" "cloudguard_host" {
  ami                    = data.aws_ami.ubuntu_24_04.id
  instance_type          = var.instance_type
  subnet_id              = var.subnet_id
  vpc_security_group_ids = [aws_security_group.cloudguard_sg.id]
  iam_instance_profile   = aws_iam_instance_profile.cloudguard_profile.name
  key_name               = var.key_name

  metadata_options {
    http_tokens = "required" # Enforce IMDSv2
  }

  tags = {
    Name    = "${var.project_name}-server"
    Project = var.project_name
  }
}
