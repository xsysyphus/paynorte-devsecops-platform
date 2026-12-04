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
}

variables {
  name            = "paynorte"
  log_bucket_name = "paynorte-auditoria"
  kms_key_arn     = "arn:aws:kms:sa-east-1:111122223333:key/11111111-2222-3333-4444-555555555555"
  alarm_topic_arn = "arn:aws:sns:sa-east-1:111122223333:plantao"
}

run "bucket_gives_cloudtrail_what_it_requires_for_this_trail_only" {
  command = plan

  assert {
    condition     = join(",", [for item in jsondecode(aws_s3_bucket_policy.audit.policy).Statement : item.Action if startswith(item.Sid, "CloudTrail")]) == "s3:GetBucketAcl,s3:PutObject"
    error_message = "O CloudTrail precisa conferir a ACL e gravar no bucket."
  }

  assert {
    condition = alltrue([
      for item in jsondecode(aws_s3_bucket_policy.audit.policy).Statement :
      item.Condition.StringEquals["aws:SourceArn"] == "arn:aws:cloudtrail:sa-east-1:111122223333:trail/paynorte"
      if startswith(item.Sid, "CloudTrail")
    ])
    error_message = "Só esta trilha pode usar o bucket."
  }
}

run "bucket_gives_config_what_it_requires_for_this_account_only" {
  command = plan

  assert {
    condition = join(",", sort(flatten([
      for item in jsondecode(aws_s3_bucket_policy.audit.policy).Statement : item.Action if startswith(item.Sid, "Config")
    ]))) == "s3:GetBucketAcl,s3:ListBucket,s3:PutObject"
    error_message = "O Config precisa conferir o bucket e gravar nele."
  }

  assert {
    condition = alltrue([
      for item in jsondecode(aws_s3_bucket_policy.audit.policy).Statement :
      item.Condition.StringEquals["aws:SourceAccount"] == "111122223333" if startswith(item.Sid, "Config")
    ])
    error_message = "Só o Config desta conta pode usar o bucket."
  }
}

run "trail_covers_all_regions_with_validation" {
  command = plan

  assert {
    condition = (
      aws_cloudtrail.this.is_multi_region_trail && aws_cloudtrail.this.enable_log_file_validation &&
      aws_cloudtrail.this.include_global_service_events && aws_cloudtrail.this.kms_key_id == var.kms_key_arn
    )
    error_message = "A trilha precisa cobrir todas as regiões, com validação e KMS."
  }
}

run "bucket_protects_the_evidence" {
  command = plan

  assert {
    condition = (
      aws_s3_bucket.audit.object_lock_enabled &&
      aws_s3_bucket_object_lock_configuration.audit.rule[0].default_retention[0].days >= 365 &&
      aws_s3_bucket_public_access_block.audit.restrict_public_buckets &&
      aws_s3_bucket_ownership_controls.audit.rule[0].object_ownership == "BucketOwnerEnforced"
    )
    error_message = "O bucket precisa de Object Lock, bloqueio público e dono único."
  }
}

run "every_rule_uses_the_real_field_name_and_notifies_on_call" {
  command = plan

  assert {
    condition = alltrue([
      for rule in aws_cloudwatch_event_rule.this :
      length(jsondecode(rule.event_pattern)["detail-type"]) > 0 && !strcontains(rule.event_pattern, "detail_type")
    ])
    error_message = "O EventBridge usa detail-type. Com detail_type, a regra nunca dispara."
  }

  assert {
    condition     = length(aws_cloudwatch_event_target.this) == 5 && alltrue([for item in aws_cloudwatch_event_target.this : item.arn == var.alarm_topic_arn])
    error_message = "As cinco regras precisam avisar o plantão."
  }
}

run "sign_in_rules_also_receive_read_events" {
  command = plan

  assert {
    condition = alltrue([
      for name in ["breakglass-session", "root-sign-in"] :
      aws_cloudwatch_event_rule.this[name].state == "ENABLED_WITH_ALL_CLOUDTRAIL_MANAGEMENT_EVENTS"
    ])
    error_message = "Uma regra no estado ENABLED não recebe eventos de leitura."
  }

  assert {
    condition     = jsondecode(aws_cloudwatch_event_rule.this["breakglass-session"].event_pattern).detail.requestParameters.roleArn[0].wildcard == "*/AWSReservedSSO_BreakGlass_*"
    error_message = "O alerta precisa observar a role do BreakGlass."
  }
}

run "config_uses_the_service_linked_role_even_if_it_already_exists" {
  command = plan

  variables {
    create_config_service_role = false
  }

  assert {
    condition = (
      length(aws_iam_service_linked_role.config) == 0 &&
      endswith(aws_config_configuration_recorder.this[0].role_arn, ":role/aws-service-role/config.amazonaws.com/AWSServiceRoleForConfig")
    )
    error_message = "O Config precisa usar a service-linked role."
  }
}

run "rejects_short_retention" {
  command = plan

  variables {
    object_lock_days = 30
  }

  expect_failures = [var.object_lock_days]
}
