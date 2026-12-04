output "key_arn" {
  value       = aws_kms_key.this.arn
  description = "ARN da chave KMS."
}

output "key_id" {
  value       = aws_kms_key.this.key_id
  description = "ID da chave KMS."
}

output "alias_name" {
  value       = aws_kms_alias.this.name
  description = "Nome do alias (alias/<name>)."
}
