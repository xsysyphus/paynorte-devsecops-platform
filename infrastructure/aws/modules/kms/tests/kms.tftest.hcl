mock_provider "aws" {}

# Valor válido para policy JSON que evita erro de parse no mock
override_data {
  target          = data.aws_iam_policy_document.key
  override_during = plan
  values = {
    json = "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"AWS\":\"arn:aws:iam::123456789012:root\"},\"Action\":\"kms:*\",\"Resource\":\"*\"}]}"
  }
}

variables {
  name        = "test-key"
  description = "Chave de teste"
  tags = {
    Environment = "test"
  }
}

run "security_key_rotation_enabled" {
  command = plan

  assert {
    condition     = aws_kms_key.this.enable_key_rotation == true
    error_message = "Rotação automática da chave KMS precisa estar habilitada."
  }
}

run "security_symmetric_key" {
  command = plan

  assert {
    condition     = aws_kms_key.this.customer_master_key_spec == "SYMMETRIC_DEFAULT"
    error_message = "Chave KMS precisa ser simétrica (SYMMETRIC_DEFAULT)."
  }
}

run "security_alias_exists" {
  command = plan

  assert {
    condition     = aws_kms_alias.this.name == "alias/test-key"
    error_message = "Alias da chave KMS deve seguir o padrão alias/<name>."
  }
}

run "security_key_policy_not_empty" {
  command = plan

  assert {
    condition     = aws_kms_key.this.policy != ""
    error_message = "Chave KMS precisa ter policy definida."
  }
}

run "validation_deletion_window_min" {
  command = plan

  variables {
    name                    = "test-key"
    description             = "Chave de teste"
    deletion_window_in_days = 5
  }

  expect_failures = [var.deletion_window_in_days]
}

run "validation_deletion_window_max" {
  command = plan

  variables {
    name                    = "test-key"
    description             = "Chave de teste"
    deletion_window_in_days = 35
  }

  expect_failures = [var.deletion_window_in_days]
}

# [T] grant_role_arns: roles que usam a chave para discos e grants
run "security_grant_role_arns_accepts_valid_roles" {
  command = plan

  variables {
    name        = "test-key"
    description = "Chave de teste"
    grant_role_arns = [
      "arn:aws:iam::123456789012:role/aws-service-role/autoscaling.amazonaws.com/AWSServiceRoleForAutoScaling",
    ]
    tags = {
      Environment = "test"
    }
  }

  assert {
    condition     = aws_kms_key.this.policy != ""
    error_message = "Chave KMS deve aceitar grant_role_arns válidos."
  }
}

run "security_grant_role_arns_rejects_wildcard" {
  command = plan

  variables {
    name        = "test-key"
    description = "Chave de teste"
    grant_role_arns = [
      "arn:aws:iam::123456789012:role/*",
    ]
    tags = {
      Environment = "test"
    }
  }

  expect_failures = [var.grant_role_arns]
}

run "security_grant_role_arns_rejects_non_role" {
  command = plan

  variables {
    name        = "test-key"
    description = "Chave de teste"
    grant_role_arns = [
      "arn:aws:iam::123456789012:user/admin",
    ]
    tags = {
      Environment = "test"
    }
  }

  expect_failures = [var.grant_role_arns]
}
