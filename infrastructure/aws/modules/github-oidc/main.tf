locals {
  issuer       = "token.actions.githubusercontent.com"
  provider_arn = var.create_provider ? aws_iam_openid_connect_provider.github[0].arn : var.provider_arn

  # Formato com IDs, padrão nos repositórios criados depois de 15/07/2026. Um repositório mais antigo precisa ativar
  # "immutable subject claims" antes de usar este módulo.
  subject = join("", [
    "repo:${var.repository.owner}@${var.repository.owner_id}",
    "/${var.repository.name}@${var.repository.id}",
    ":environment:${var.environment}",
  ])
}

resource "aws_iam_openid_connect_provider" "github" {
  count = var.create_provider ? 1 : 0

  url            = "https://${local.issuer}"
  client_id_list = ["sts.amazonaws.com"]
  tags           = var.tags
}

resource "aws_iam_role" "publish" {
  name                 = var.role_name
  description          = "Publica imagens no ECR pelo GitHub Actions. Sem acesso ao EKS."
  max_session_duration = 3600
  tags                 = var.tags

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = local.provider_arn }
      # a chave da condição usa o nome do emissor, e não o ARN do provedor
      Condition = {
        StringEquals = {
          "${local.issuer}:aud" = "sts.amazonaws.com"
          "${local.issuer}:sub" = local.subject
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "publish" {
  name = "publish-images"
  role = aws_iam_role.publish.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "Login"
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*" # esta ação não aceita ARN de repositório
      },
      {
        Sid    = "PushAndVerify"
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability",
          "ecr:BatchGetImage",
          "ecr:CompleteLayerUpload",
          "ecr:GetDownloadUrlForLayer",
          "ecr:InitiateLayerUpload",
          "ecr:PutImage",
          "ecr:UploadLayerPart",
        ]
        Resource = var.ecr_repository_arns
      },
    ]
  })
}
