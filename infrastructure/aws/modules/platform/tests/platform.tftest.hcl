mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111122223333" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_data "aws_region" {
    defaults = { region = "sa-east-1" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::111122223333:role/simulada" }
  }
  mock_resource "aws_kms_key" {
    defaults = { arn = "arn:aws:kms:sa-east-1:111122223333:key/11111111-2222-3333-4444-555555555555" }
  }
  mock_resource "aws_ecr_repository" {
    defaults = { arn = "arn:aws:ecr:sa-east-1:111122223333:repository/simulado" }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = { arn = "arn:aws:logs:sa-east-1:111122223333:log-group:simulado" }
  }
  mock_resource "aws_secretsmanager_secret" {
    defaults = { arn = "arn:aws:secretsmanager:sa-east-1:111122223333:secret:simulado-AbCdEf" }
  }
  mock_resource "aws_wafv2_web_acl" {
    defaults = { arn = "arn:aws:wafv2:sa-east-1:111122223333:regional/webacl/simulada/11111111-2222-3333-4444-555555555555" }
  }
  mock_resource "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:sa-east-1:111122223333:plantao" }
  }
}

variables {
  environment       = "prd"
  vpc_cidr          = "10.40.0.0/16"
  azs               = ["sa-east-1a", "sa-east-1b", "sa-east-1c"]
  node_scaling      = { min = 3, desired = 3, max = 6 }
  audit_bucket_name = "paynorte-prd-auditoria"
}

# "apply" com provider simulado: nenhum recurso real é criado
run "modules_fit_together" {
  command = apply

  assert {
    condition     = output.cluster_name == "paynorte-prd" && output.publish_role_arn == null
    error_message = "A composição precisa funcionar com a publicação desativada."
  }

  assert {
    condition     = toset(keys(module.secrets.secret_arns)) == toset(["paynorte/prd/payments-api/db", "paynorte/prd/ai-security-intelligence/principals"])
    error_message = "Os nomes precisam ser os mesmos usados pelos ExternalSecrets."
  }

  assert {
    condition     = contains(jsondecode(aws_sns_topic_policy.on_call.policy).Statement[0].Principal.Service, "events.amazonaws.com")
    error_message = "Sem esta permissão, os alertas do EventBridge não chegam ao plantão."
  }
}

run "publishing_works_when_the_repository_is_informed" {
  command = apply

  variables {
    github_repository = { owner = "dono", owner_id = "123", name = "repo", id = "456" }
  }

  assert {
    condition     = output.publish_role_arn != null
    error_message = "A role de publicação precisa existir."
  }
}

run "rejects_single_nat_in_production" {
  command = plan

  variables {
    single_nat_gateway = true
  }

  expect_failures = [var.single_nat_gateway]
}

run "rejects_less_than_one_node_per_zone_in_production" {
  command = plan

  variables {
    node_scaling = { min = 1, desired = 1, max = 2 }
  }

  expect_failures = [var.node_scaling]
}

run "rejects_unknown_environment" {
  command = plan

  variables {
    environment = "teste"
  }

  expect_failures = [var.environment]
}
