# Nenhum valor passa por aqui: ele entra por um processo próprio e nunca vai para o state.
resource "aws_secretsmanager_secret" "this" {
  for_each = var.secrets

  name                    = each.key
  description             = each.value.description
  kms_key_id              = var.kms_key_arn
  recovery_window_in_days = var.recovery_window_in_days
  tags                    = var.tags
}

resource "aws_secretsmanager_secret_policy" "this" {
  for_each = var.secrets

  secret_arn          = aws_secretsmanager_secret.this[each.key].arn
  block_public_policy = true

  # Só nega. A permissão de leitura continua vindo da role, e esta política impede que outra permissão ampla na conta
  # alcance o valor. Em uma sessão, aws:PrincipalArn é o ARN da role.
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "secretsmanager:*"
        Resource  = "*"
        Condition = { Bool = { "aws:SecureTransport" = "false" } }
      },
      {
        Sid       = "DenyOtherReaders"
        Effect    = "Deny"
        Principal = "*"
        Action    = "secretsmanager:GetSecretValue"
        Resource  = "*"
        Condition = {
          ArnNotEquals = {
            "aws:PrincipalArn" = concat(
              each.value.reader_role_arns,
              each.value.rotation == null ? [] : [each.value.rotation.role_arn],
            )
          }
        }
      },
    ]
  })
}

resource "aws_secretsmanager_secret_rotation" "this" {
  for_each = { for name, item in var.secrets : name => item.rotation if item.rotation != null }

  secret_id           = aws_secretsmanager_secret.this[each.key].id
  rotation_lambda_arn = each.value.lambda_arn
  # o segredo nasce sem valor: a primeira rotação é iniciada depois que ele recebe um
  rotate_immediately = false

  rotation_rules {
    automatically_after_days = each.value.days
  }

  depends_on = [aws_secretsmanager_secret_policy.this]
}
