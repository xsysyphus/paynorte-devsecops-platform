output "publish_role_arn" {
  description = "Role usada pelo workflow de publicação no ECR."
  value       = aws_iam_role.publish.arn
}

output "subject" {
  description = "Valor exato aceito em sub. Compare com o token emitido para o repositório."
  value       = local.subject
}
