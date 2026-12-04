locals {
  config_role_arn = join("", [
    "arn:${local.partition}:iam::${local.account_id}:role/",
    "aws-service-role/config.amazonaws.com/AWSServiceRoleForConfig",
  ])
}

# Com a service-linked role, quem grava no bucket é o próprio serviço do Config, pela política do bucket.
resource "aws_iam_service_linked_role" "config" {
  count = var.enable_config && var.create_config_service_role ? 1 : 0

  aws_service_name = "config.amazonaws.com"
}

resource "aws_config_configuration_recorder" "this" {
  count = var.enable_config ? 1 : 0

  name     = var.name
  role_arn = local.config_role_arn

  recording_group {
    all_supported                 = true
    include_global_resource_types = true
  }

  depends_on = [aws_iam_service_linked_role.config]
}

resource "aws_config_delivery_channel" "this" {
  count = var.enable_config ? 1 : 0

  name           = var.name
  s3_bucket_name = aws_s3_bucket.audit.id
  s3_kms_key_arn = var.kms_key_arn

  depends_on = [aws_config_configuration_recorder.this, aws_s3_bucket_policy.audit]
}

resource "aws_config_configuration_recorder_status" "this" {
  count = var.enable_config ? 1 : 0

  name       = aws_config_configuration_recorder.this[0].name
  is_enabled = true

  depends_on = [aws_config_delivery_channel.this]
}
