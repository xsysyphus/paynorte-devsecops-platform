# Identidade da conta e região
data "aws_caller_identity" "current" {}

data "aws_partition" "current" {}

# Documento de política KMS
data "aws_iam_policy_document" "key" {
  # Habilita o IAM da própria conta (gerenciamento via console, CLI, etc.)
  statement {
    effect = "Allow"
    principals {
      type        = "AWS"
      identifiers = ["arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
    actions   = ["kms:*"]
    resources = ["*"]
  }

  # Roles que usam a chave em discos (Encrypt, Decrypt, ReEncrypt*, GenerateDataKey*, DescribeKey)
  dynamic "statement" {
    for_each = length(var.grant_role_arns) > 0 ? [1] : []
    content {
      effect = "Allow"
      principals {
        type        = "AWS"
        identifiers = var.grant_role_arns
      }
      actions = [
        "kms:Encrypt",
        "kms:Decrypt",
        "kms:ReEncryptFrom",
        "kms:ReEncryptTo",
        "kms:GenerateDataKey",
        "kms:GenerateDataKeyWithoutPlaintext",
        "kms:DescribeKey",
      ]
      resources = ["*"]
    }
  }

  # Grants para as mesmas roles, com condição Bool kms:GrantIsForAWSResource
  dynamic "statement" {
    for_each = length(var.grant_role_arns) > 0 ? [1] : []
    content {
      effect = "Allow"
      principals {
        type        = "AWS"
        identifiers = var.grant_role_arns
      }
      actions = [
        "kms:CreateGrant",
        "kms:ListGrants",
        "kms:RevokeGrant",
      ]
      resources = ["*"]
      condition {
        test     = "Bool"
        variable = "kms:GrantIsForAWSResource"
        values   = ["true"]
      }
    }
  }

  # Libera os service principals recebidos
  dynamic "statement" {
    for_each = var.service_principals
    content {
      effect = "Allow"
      principals {
        type        = "Service"
        identifiers = [statement.key]
      }
      actions = statement.value.actions

      dynamic "condition" {
        for_each = statement.value.conditions
        content {
          test     = condition.value.test
          variable = condition.value.variable
          values   = condition.value.values
        }
      }

      resources = ["*"]
    }
  }
}

# Chave KMS
resource "aws_kms_key" "this" {
  description              = var.description
  deletion_window_in_days  = var.deletion_window_in_days
  enable_key_rotation      = true
  key_usage                = "ENCRYPT_DECRYPT"
  customer_master_key_spec = "SYMMETRIC_DEFAULT"
  policy                   = data.aws_iam_policy_document.key.json

  tags = var.tags
}

resource "aws_kms_alias" "this" {
  name          = "alias/${var.name}"
  target_key_id = aws_kms_key.this.key_id
}
