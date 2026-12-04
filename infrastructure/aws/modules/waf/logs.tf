resource "aws_cloudwatch_log_group" "waf" {
  # o AWS WAF só aceita nomes com este início
  name              = "aws-waf-logs-${var.name}"
  retention_in_days = var.log_retention_days
  kms_key_id        = var.kms_key_arn
  tags              = var.tags
}

resource "aws_wafv2_web_acl_logging_configuration" "this" {
  resource_arn            = aws_wafv2_web_acl.this.arn
  log_destination_configs = [aws_cloudwatch_log_group.waf.arn]

  redacted_fields {
    single_header {
      name = "authorization"
    }
  }

  redacted_fields {
    single_header {
      name = "cookie"
    }
  }

  # se um cliente enviar por engano uma chave Pix na URL, ela não fica no log
  redacted_fields {
    uri_path {}
  }

  redacted_fields {
    query_string {}
  }
}

resource "aws_cloudwatch_metric_alarm" "pix_blocks" {
  alarm_name          = "${var.name}-pix-lookup-blocked"
  alarm_description   = "Bloqueios na consulta de chaves Pix. Siga o plano de resposta a incidentes."
  namespace           = "AWS/WAFV2"
  metric_name         = "BlockedRequests"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 100
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = var.alarm_actions
  tags                = var.tags

  dimensions = {
    WebACL = var.name
    Rule   = local.pix_rule_name
    Region = data.aws_region.current.region
  }
}
