output "secret_arns" {
  description = "ARN de cada segredo. Nenhum valor é exposto."
  value       = { for name, item in aws_secretsmanager_secret.this : name => item.arn }
}
