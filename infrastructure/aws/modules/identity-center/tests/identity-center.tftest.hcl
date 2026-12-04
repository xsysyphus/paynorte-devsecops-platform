mock_provider "aws" {}

variables {
  instance_arn = "arn:aws:sso:::instance/ssoins-1111222233334444"
  permission_sets = {
    ReadOnly = {
      description         = "leitura"
      session_duration    = "PT4H"
      managed_policy_arns = ["arn:aws:iam::aws:policy/ReadOnlyAccess"]
    }
    BreakGlass = {
      description         = "emergência"
      session_duration    = "PT1H"
      managed_policy_arns = ["arn:aws:iam::aws:policy/AdministratorAccess"]
    }
  }
  assignments = {
    leitura = { permission_set = "ReadOnly", group_id = "11111111-2222-3333-4444-555555555555", account_id = "111122223333" }
  }
}

run "access_goes_to_groups_and_breakglass_lasts_one_hour" {
  command = plan

  assert {
    condition     = alltrue([for item in aws_ssoadmin_account_assignment.this : item.principal_type == "GROUP"])
    error_message = "O acesso só pode ser dado a grupos."
  }

  assert {
    condition     = aws_ssoadmin_permission_set.this["BreakGlass"].session_duration == "PT1H"
    error_message = "A sessão do BreakGlass precisa ser de 1 hora."
  }
}

run "rejects_four_hour_breakglass" {
  command = plan

  variables {
    assignments = {}
    permission_sets = {
      BreakGlass = { description = "emergência", session_duration = "PT4H" }
    }
  }

  expect_failures = [var.permission_sets]
}

run "rejects_administrator_outside_breakglass" {
  command = plan

  variables {
    assignments = {}
    permission_sets = {
      Operacao = {
        description         = "operação"
        session_duration    = "PT1H"
        managed_policy_arns = ["arn:aws:iam::aws:policy/AdministratorAccess"]
      }
    }
  }

  expect_failures = [var.permission_sets]
}

run "rejects_administrator_hidden_in_inline_policy" {
  command = plan

  variables {
    assignments = {}
    permission_sets = {
      Operacao = {
        description      = "operação"
        session_duration = "PT1H"
        inline_policy    = "{\"Statement\":{\"Effect\":\"Allow\",\"Action\":\"*\",\"Resource\":\"*\"}}"
      }
    }
  }

  expect_failures = [var.permission_sets]
}

run "rejects_allow_with_not_action" {
  command = plan

  variables {
    assignments = {}
    permission_sets = {
      Operacao = {
        description      = "operação"
        session_duration = "PT1H"
        inline_policy    = "{\"Statement\":[{\"Effect\":\"Allow\",\"NotAction\":\"s3:GetObject\",\"Resource\":\"*\"}]}"
      }
    }
  }

  expect_failures = [var.permission_sets]
}

run "rejects_long_session" {
  command = plan

  variables {
    assignments = {}
    permission_sets = {
      ReadOnly = { description = "leitura", session_duration = "PT12H" }
    }
  }

  expect_failures = [var.permission_sets]
}

run "rejects_unknown_permission_set" {
  command = plan

  variables {
    assignments = {
      erro = { permission_set = "Inexistente", group_id = "11111111-2222-3333-4444-555555555555", account_id = "111122223333" }
    }
  }

  expect_failures = [var.assignments]
}
