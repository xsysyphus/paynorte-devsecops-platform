output "permission_set_arns" {
  description = "ARN de cada permission set."
  value       = { for name, item in aws_ssoadmin_permission_set.this : name => item.arn }
}
