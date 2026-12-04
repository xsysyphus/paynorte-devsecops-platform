data "aws_region" "current" {}

locals {
  managed_rule_groups = {
    AWSManagedRulesAmazonIpReputationList = 10
    AWSManagedRulesCommonRuleSet          = 20
    AWSManagedRulesKnownBadInputsRuleSet  = 30
    AWSManagedRulesSQLiRuleSet            = 40
  }
  # sem isto, caminhos como /api/v1/pix/%6Beys/ ou /api//v1/ escapariam do limite da rota
  path_transformations = { URL_DECODE = 0, NORMALIZE_PATH = 1, LOWERCASE = 2 }
  pix_rule_name        = "pix-lookup-rate-limit"
}

# Amostras de requisições ficam desligadas: elas guardariam dados fora dos logs, que ocultam os campos sensíveis.
resource "aws_wafv2_web_acl" "this" {
  name        = var.name
  description = "Protege a API Pix. O limite por cliente fica na aplicacao."
  scope       = "REGIONAL"
  tags        = var.tags

  default_action {
    allow {}
  }

  # os limites vêm antes dos grupos gerenciados e bloqueiam desde o início
  rule {
    name     = "ip-rate-limit"
    priority = 1

    action {
      block {
        custom_response {
          response_code = 429
        }
      }
    }

    statement {
      rate_based_statement {
        limit                 = var.ip_rate_limit
        aggregate_key_type    = "IP"
        evaluation_window_sec = var.evaluation_window_sec
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "ip-rate-limit"
      sampled_requests_enabled   = false
    }
  }

  rule {
    name     = local.pix_rule_name
    priority = 2

    action {
      block {
        custom_response {
          response_code = 429
        }
      }
    }

    statement {
      rate_based_statement {
        limit                 = var.pix_lookup_rate_limit
        aggregate_key_type    = "IP"
        evaluation_window_sec = var.evaluation_window_sec

        scope_down_statement {
          byte_match_statement {
            positional_constraint = "STARTS_WITH"
            search_string         = var.pix_lookup_path_prefix

            field_to_match {
              uri_path {}
            }

            dynamic "text_transformation" {
              for_each = local.path_transformations
              content {
                type     = text_transformation.key
                priority = text_transformation.value
              }
            }
          }
        }
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = local.pix_rule_name
      sampled_requests_enabled   = false
    }
  }

  dynamic "rule" {
    for_each = local.managed_rule_groups
    content {
      name     = rule.key
      priority = rule.value

      # grupo gerenciado sempre exige override_action: count observa, e none aplica as ações do grupo
      override_action {
        dynamic "count" {
          for_each = var.managed_rules_count_mode ? [1] : []
          content {}
        }
        dynamic "none" {
          for_each = var.managed_rules_count_mode ? [] : [1]
          content {}
        }
      }

      statement {
        managed_rule_group_statement {
          name        = rule.key
          vendor_name = "AWS"
        }
      }

      visibility_config {
        cloudwatch_metrics_enabled = true
        metric_name                = rule.key
        sampled_requests_enabled   = false
      }
    }
  }

  dynamic "rule" {
    for_each = var.enable_bot_control ? [1] : []
    content {
      name     = "bot-control-pix"
      priority = 50

      override_action {
        dynamic "count" {
          for_each = var.managed_rules_count_mode ? [1] : []
          content {}
        }
        dynamic "none" {
          for_each = var.managed_rules_count_mode ? [] : [1]
          content {}
        }
      }

      statement {
        managed_rule_group_statement {
          name        = "AWSManagedRulesBotControlRuleSet"
          vendor_name = "AWS"

          # nível explícito, para não contratar por engano a inspeção mais cara
          managed_rule_group_configs {
            aws_managed_rules_bot_control_rule_set {
              inspection_level = "COMMON"
            }
          }

          scope_down_statement {
            byte_match_statement {
              positional_constraint = "STARTS_WITH"
              search_string         = var.pix_lookup_path_prefix

              field_to_match {
                uri_path {}
              }

              dynamic "text_transformation" {
                for_each = local.path_transformations
                content {
                  type     = text_transformation.key
                  priority = text_transformation.value
                }
              }
            }
          }
        }
      }

      visibility_config {
        cloudwatch_metrics_enabled = true
        metric_name                = "bot-control-pix"
        sampled_requests_enabled   = false
      }
    }
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = var.name
    sampled_requests_enabled   = false
  }
}

resource "aws_wafv2_web_acl_association" "this" {
  for_each = var.resource_arns

  resource_arn = each.value
  web_acl_arn  = aws_wafv2_web_acl.this.arn
}
