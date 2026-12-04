locals {
  # cada padrão já sai em JSON porque os formatos são diferentes entre si
  alerts = {
    guardduty-high = {
      description = "Achado alto ou critico do GuardDuty."
      all_events  = false
      pattern = jsonencode({
        source        = ["aws.guardduty"]
        "detail-type" = ["GuardDuty Finding"]
        detail        = { severity = [{ numeric = [">=", 7] }] }
      })
    }
    root-sign-in = {
      description = "Login no console com o usuario root."
      all_events  = true
      pattern = jsonencode({
        # a documentação usa uma grafia diferente da vista nos eventos: a regra aceita as duas
        "detail-type" = ["AWS Console Sign In via CloudTrail", "AWS Console Signin via CloudTrail"]
        detail        = { userIdentity = { type = ["Root"] } }
      })
    }
    breakglass-session = {
      description = "Inicio de sessao do permission set BreakGlass."
      # pode ser registrado como evento de leitura, que uma regra comum não recebe
      all_events = true
      pattern = jsonencode({
        "detail-type" = ["AWS API Call via CloudTrail"]
        detail = {
          eventSource       = ["sts.amazonaws.com"]
          eventName         = ["AssumeRoleWithSAML"]
          requestParameters = { roleArn = [{ wildcard = "*/AWSReservedSSO_BreakGlass_*" }] }
        }
      })
    }
    breakglass-change = {
      description = "Mudanca feita com o BreakGlass, mesmo sem o evento de inicio de sessao."
      all_events  = false
      pattern = jsonencode({
        "detail-type" = ["AWS API Call via CloudTrail"]
        detail = {
          userIdentity = { sessionContext = { sessionIssuer = { userName = [{ prefix = "AWSReservedSSO_BreakGlass_" }] } } }
        }
      })
    }
    audit-tampering = {
      description = "Tentativa de desligar ou enfraquecer trilhas e deteccao."
      all_events  = false
      pattern = jsonencode({
        "detail-type" = ["AWS API Call via CloudTrail"]
        detail = {
          eventSource = ["cloudtrail.amazonaws.com", "config.amazonaws.com", "guardduty.amazonaws.com", "securityhub.amazonaws.com"]
          eventName = [
            "DeleteConfigurationRecorder", "DeleteDeliveryChannel", "DeleteDetector", "DeleteTrail", "DisableSecurityHub",
            "PutEventSelectors", "StopConfigurationRecorder", "StopLogging", "UpdateDetector", "UpdateTrail",
          ]
        }
      })
    }
  }
}

# As regras são regionais e só recebem os eventos entregues nesta região. Veja infrastructure/aws/README.md
# antes de considerar a cobertura completa.
resource "aws_cloudwatch_event_rule" "this" {
  for_each = local.alerts

  name          = "${var.name}-${each.key}"
  description   = each.value.description
  event_pattern = each.value.pattern
  state         = each.value.all_events ? "ENABLED_WITH_ALL_CLOUDTRAIL_MANAGEMENT_EVENTS" : "ENABLED"
  tags          = var.tags
}

resource "aws_cloudwatch_event_target" "this" {
  for_each = local.alerts

  rule      = aws_cloudwatch_event_rule.this[each.key].name
  target_id = "on-call"
  arn       = var.alarm_topic_arn
}
