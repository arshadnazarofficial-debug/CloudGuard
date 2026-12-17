output "cloudguard_public_ip" {
  value = aws_instance.cloudguard_host.public_ip
}

output "cloudguard_instance_id" {
  value = aws_instance.cloudguard_host.id
}

output "iam_instance_profile" {
  value = aws_iam_instance_profile.cloudguard_profile.name
}
