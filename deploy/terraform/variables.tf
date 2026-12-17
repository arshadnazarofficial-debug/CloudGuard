variable "project_name" {
  type    = string
  default = "cloudguard"
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "instance_type" {
  type    = string
  default = "t3.micro"
}

variable "vpc_id" {
  type = string
}

variable "subnet_id" {
  type = string
}

variable "key_name" {
  type = string
}

variable "admin_ssh_cidr" {
  type        = string
  description = "CIDR block allowed for SSH administration"
}
