mock_provider "aws" {}

variables {
  kms_key_arn = "arn:aws:kms:sa-east-1:111122223333:key/11111111-2222-3333-4444-555555555555"
  secrets = {
    "app/db" = {
      description      = "banco"
      reader_role_arns = ["arn:aws:iam::111122223333:role/leitor"]
      rotation = {
        lambda_arn = "arn:aws:lambda:sa-east-1:111122223333:function:rotacao"
        role_arn   = "arn:aws:iam::111122223333:role/rotacao"
      }
    }
  }
}

run "only_readers_and_rotation_role_can_read" {
  command = plan

  assert {
    condition = join(",", jsondecode(aws_secretsmanager_secret_policy.this["app/db"].policy).Statement[1].Condition.ArnNotEquals["aws:PrincipalArn"]) == join(",", [
      "arn:aws:iam::111122223333:role/leitor", "arn:aws:iam::111122223333:role/rotacao",
    ])
    error_message = "Só o leitor e a role da rotação podem ler o segredo."
  }
}

run "policy_only_denies_and_requires_tls" {
  command = plan

  assert {
    condition = alltrue([
      for item in jsondecode(aws_secretsmanager_secret_policy.this["app/db"].policy).Statement : item.Effect == "Deny"
    ])
    error_message = "A política do segredo só pode negar."
  }

  assert {
    condition     = jsondecode(aws_secretsmanager_secret_policy.this["app/db"].policy).Statement[0].Condition.Bool["aws:SecureTransport"] == "false"
    error_message = "O acesso sem TLS precisa ser negado."
  }
}

run "keeps_recovery_and_does_not_rotate_an_empty_secret" {
  command = plan

  assert {
    condition = (
      aws_secretsmanager_secret_policy.this["app/db"].block_public_policy &&
      aws_secretsmanager_secret.this["app/db"].recovery_window_in_days == 30 &&
      aws_secretsmanager_secret.this["app/db"].kms_key_id == var.kms_key_arn &&
      !aws_secretsmanager_secret_rotation.this["app/db"].rotate_immediately
    )
    error_message = "O segredo precisa de KMS, recuperação e bloqueio público, e não pode rotacionar sem valor."
  }
}

run "rejects_wildcard_reader" {
  command = plan

  variables {
    secrets = {
      "app/db" = { description = "banco", reader_role_arns = ["arn:aws:iam::111122223333:role/*"] }
    }
  }

  expect_failures = [var.secrets]
}

run "rejects_secret_without_reader" {
  command = plan

  variables {
    secrets = {
      "app/db" = { description = "banco", reader_role_arns = [] }
    }
  }

  expect_failures = [var.secrets]
}

run "rejects_slow_rotation" {
  command = plan

  variables {
    secrets = {
      "app/db" = {
        description      = "banco"
        reader_role_arns = ["arn:aws:iam::111122223333:role/leitor"]
        rotation = {
          lambda_arn = "arn:aws:lambda:sa-east-1:111122223333:function:rotacao"
          role_arn   = "arn:aws:iam::111122223333:role/rotacao"
          days       = 365
        }
      }
    }
  }

  expect_failures = [var.secrets]
}
