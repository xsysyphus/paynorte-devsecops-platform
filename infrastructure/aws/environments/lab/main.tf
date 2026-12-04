# Laboratório na AWS: uma máquina numa rede sem saída para a internet, que roda o mesmo cluster Kind do laboratório local.
# Entrada só pelo Session Manager. Pacotes do sistema vêm do repositório do Amazon Linux no S3; imagens de container,
# ferramentas e o código vêm do bucket de artefatos, enviados por scripts/lab/aws.sh. Tudo passa por endpoints privados.

locals {
  name = "paynorte-lab"
  cidr = "10.42.0.0/24"
  zone = "us-east-2a"
  # Amazon Linux 2023 (al2023-ami-2023.12.20261204.0-kernel-6.18-x86_64). Fixada: trocar a imagem recria a máquina.
  ami = "ami-081aabab07ca5f9f3"
  # 2 vCPUs e 8 GiB, o maior tipo que o plano gratuito da AWS aceita. A flex não cobra crédito de CPU, ao contrário da t3.
  instance_type = "m7i-flex.large"
  # o repositório de pacotes do Amazon Linux 2023 nesta região
  os_repository_bucket = "al2023-repos-us-east-2-de612dc2"
  interface_endpoints  = toset(["ssm", "ssmmessages", "ec2messages"])
  monthly_budget_usd   = 50
}

data "aws_region" "current" {}

module "kms" {
  source = "../../modules/kms"

  name                    = local.name
  description             = "Disco da máquina e bucket de artefatos do laboratório"
  deletion_window_in_days = 7
  grant_role_arns         = [aws_iam_role.instance.arn]
  service_principals = {
    # o registro de tráfego da VPC grava no bucket de artefatos, que usa esta chave
    "delivery.logs.amazonaws.com" = {
      actions = ["kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:DescribeKey"]
      conditions = [{
        test     = "StringEquals"
        variable = "aws:SourceAccount"
        values   = [data.aws_caller_identity.current.account_id]
      }]
    }
  }
}
