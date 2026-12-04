data "aws_caller_identity" "current" {}

data "aws_partition" "current" {}

data "aws_region" "current" {}

locals {
  name        = "paynorte-${var.environment}"
  account_id  = data.aws_caller_identity.current.account_id
  partition   = data.aws_partition.current.partition
  region      = data.aws_region.current.region
  trail_arn   = "arn:${local.partition}:cloudtrail:${local.region}:${local.account_id}:trail/${local.name}"
  secret_path = "paynorte/${var.environment}"

  # cargas do namespace paynorte-ai só existem em prd
  secrets = merge(
    { "${local.secret_path}/payments-api/db" = "Usuário e senha da API no RDS." },
    var.environment == "prd" ? {
      "${local.secret_path}/ai-security-intelligence/principals" = "Hashes dos tokens dos clientes do serviço de IA."
    } : {},
  )
}

# Chave dos logs, segredos, imagens, filas e trilhas. Cada serviço só a usa no contexto esperado.
module "data_key" {
  source = "../kms"

  name        = "${local.name}-data"
  description = "Dados, logs e trilhas de ${local.name}"
  tags        = var.tags

  service_principals = {
    "logs.${local.region}.amazonaws.com" = {
      actions = ["kms:Decrypt*", "kms:Describe*", "kms:Encrypt*", "kms:GenerateDataKey*", "kms:ReEncrypt*"]
      conditions = [{
        test     = "ArnLike"
        variable = "kms:EncryptionContext:aws:logs:arn"
        values   = ["arn:${local.partition}:logs:${local.region}:${local.account_id}:log-group:*"]
      }]
    }
    "cloudtrail.amazonaws.com" = {
      actions = ["kms:Decrypt", "kms:DescribeKey", "kms:GenerateDataKey*"]
      conditions = [{
        test     = "StringEquals"
        variable = "aws:SourceArn"
        values   = [local.trail_arn]
      }]
    }
    "config.amazonaws.com" = {
      actions = ["kms:Decrypt", "kms:GenerateDataKey"]
      conditions = [{
        test     = "StringEquals"
        variable = "aws:SourceAccount"
        values   = [local.account_id]
      }]
    }
    # o EventBridge e o CloudWatch publicam no tópico criptografado do plantão
    "events.amazonaws.com"     = { actions = ["kms:Decrypt", "kms:GenerateDataKey*"] }
    "cloudwatch.amazonaws.com" = { actions = ["kms:Decrypt", "kms:GenerateDataKey*"] }
  }
}

# Chave separada para os discos dos nós: só ela é usada pelo Auto Scaling.
module "volume_key" {
  source = "../kms"

  name        = "${local.name}-volumes"
  description = "Discos dos nos de ${local.name}"
  tags        = var.tags

  # A role vinculada precisa existir antes. A AWS a cria no primeiro uso do Auto Scaling.
  grant_role_arns = [join("", [
    "arn:${local.partition}:iam::${local.account_id}:role/",
    "aws-service-role/autoscaling.amazonaws.com/AWSServiceRoleForAutoScaling",
  ])]
}

module "network" {
  source = "../network"

  name               = local.name
  vpc_cidr           = var.vpc_cidr
  azs                = var.azs
  single_nat_gateway = var.single_nat_gateway
  kms_key_arn        = module.data_key.key_arn
  tags               = var.tags
}

module "ecr" {
  source = "../ecr"

  repository_names = ["paynorte-payments-api", "paynorte-ai-security-intelligence"]
  kms_key_arn      = module.data_key.key_arn
  tags             = var.tags
}

module "eks" {
  source = "../eks"

  cluster_name            = local.name
  private_subnet_ids      = module.network.private_subnet_ids
  kms_key_arn             = module.data_key.key_arn
  node_volume_kms_key_arn = module.volume_key.key_arn
  node_scaling            = var.node_scaling
  access_entries          = var.access_entries
  tags                    = var.tags

  workload_identities = {
    external-secrets = {
      namespace       = "external-secrets"
      service_account = "external-secrets"
      policy_json = jsonencode({
        Version = "2012-10-17"
        Statement = [
          {
            Effect = "Allow"
            Action = ["secretsmanager:DescribeSecret", "secretsmanager:GetSecretValue"]
            # os seis caracteres finais são gerados pela AWS
            Resource = [
              for name in keys(local.secrets) :
              "arn:${local.partition}:secretsmanager:${local.region}:${local.account_id}:secret:${name}-??????"
            ]
          },
          {
            Effect    = "Allow"
            Action    = "kms:Decrypt"
            Resource  = module.data_key.key_arn
            Condition = { StringEquals = { "kms:ViaService" = "secretsmanager.${local.region}.amazonaws.com" } }
          },
        ]
      })
    }
  }
}

module "secrets" {
  source = "../secrets"

  kms_key_arn = module.data_key.key_arn
  tags        = var.tags

  secrets = {
    for name, description in local.secrets : name => {
      description      = description
      reader_role_arns = [module.eks.workload_role_arns["external-secrets"]]
    }
  }
}

module "waf" {
  source = "../waf"

  name                     = local.name
  resource_arns            = var.alb_arns
  managed_rules_count_mode = var.waf_managed_rules_count_mode
  kms_key_arn              = module.data_key.key_arn
  alarm_actions            = [aws_sns_topic.on_call.arn]
  tags                     = var.tags
}

module "github_oidc" {
  source = "../github-oidc"
  count  = var.github_repository == null ? 0 : 1

  role_name           = "${local.name}-github-publish"
  repository          = var.github_repository
  ecr_repository_arns = values(module.ecr.repository_arns)
  tags                = var.tags
}

module "security_baseline" {
  source = "../security-baseline"

  name            = local.name
  log_bucket_name = var.audit_bucket_name
  kms_key_arn     = module.data_key.key_arn
  alarm_topic_arn = aws_sns_topic.on_call.arn
  tags            = var.tags

  depends_on = [aws_sns_topic_policy.on_call]
}
