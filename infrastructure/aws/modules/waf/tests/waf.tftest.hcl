mock_provider "aws" {
  mock_data "aws_region" {
    defaults = { region = "sa-east-1" }
  }
}

variables {
  name        = "paynorte"
  kms_key_arn = "arn:aws:kms:sa-east-1:111122223333:key/11111111-2222-3333-4444-555555555555"
}

run "rate_limits_come_first_and_block_with_429" {
  command = plan

  assert {
    condition     = length([for item in aws_wafv2_web_acl.this.rule : item if item.priority < 10 && one(one(one(item.action).block).custom_response).response_code == 429]) == 2
    error_message = "Os dois limites precisam vir primeiro e responder 429."
  }
}

run "managed_groups_start_counting" {
  command = plan

  assert {
    condition     = length([for item in aws_wafv2_web_acl.this.rule : item if item.priority >= 10 && length(one(item.override_action).count) == 1 && length(one(item.override_action).none) == 0]) == 4
    error_message = "Na implantação, os quatro grupos gerenciados só podem contar."
  }
}

run "managed_groups_can_really_block" {
  command = plan

  variables {
    managed_rules_count_mode = false
    enable_bot_control       = true
  }

  assert {
    condition     = length([for item in aws_wafv2_web_acl.this.rule : item if item.priority >= 10 && length(one(item.override_action).none) == 1 && length(one(item.override_action).count) == 0]) == 5
    error_message = "No modo de bloqueio, os cinco grupos precisam usar override_action none."
  }
}

run "path_is_normalized_before_the_pix_limit" {
  command = plan

  assert {
    condition = toset(flatten([
      for item in aws_wafv2_web_acl.this.rule : [
        for change in one(one(one(one(item.statement).rate_based_statement).scope_down_statement).byte_match_statement).text_transformation : change.type
      ] if item.name == "pix-lookup-rate-limit"
    ])) == toset(["URL_DECODE", "NORMALIZE_PATH", "LOWERCASE"])
    error_message = "O caminho precisa ser normalizado para impedir desvio do limite."
  }
}

run "logs_hide_sensitive_fields" {
  command = plan

  assert {
    condition     = length(aws_wafv2_web_acl_logging_configuration.this.redacted_fields) == 4 && startswith(aws_cloudwatch_log_group.waf.name, "aws-waf-logs-") && aws_cloudwatch_log_group.waf.kms_key_id == var.kms_key_arn
    error_message = "Os logs precisam ser criptografados e ocultar os quatro campos sensíveis."
  }

  assert {
    condition     = !anytrue([for item in aws_wafv2_web_acl.this.rule : one(item.visibility_config).sampled_requests_enabled])
    error_message = "As amostras guardariam dados que os logs ocultam."
  }
}

run "alarm_points_to_the_pix_rule" {
  command = plan

  assert {
    condition     = aws_cloudwatch_metric_alarm.pix_blocks.dimensions["Rule"] == "pix-lookup-rate-limit" && aws_cloudwatch_metric_alarm.pix_blocks.dimensions["WebACL"] == "paynorte" && aws_cloudwatch_metric_alarm.pix_blocks.dimensions["Region"] == "sa-east-1"
    error_message = "O alarme precisa observar a regra do Pix."
  }
}

run "rejects_unsafe_values" {
  command = plan

  variables {
    pix_lookup_rate_limit = 5000
    log_retention_days    = 30
    evaluation_window_sec = 45
  }

  expect_failures = [var.pix_lookup_rate_limit, var.log_retention_days, var.evaluation_window_sec]
}
