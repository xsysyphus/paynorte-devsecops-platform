module "platform" {
  source = "../../modules/platform"

  environment        = "dev"
  vpc_cidr           = "10.20.0.0/16"
  azs                = ["sa-east-1a", "sa-east-1b", "sa-east-1c"]
  single_nat_gateway = true
  node_scaling       = { min = 2, desired = 2, max = 4 }
  access_entries     = var.access_entries
  alb_arns           = var.alb_arns
  github_repository  = var.github_repository
  audit_bucket_name  = "paynorte-dev-audit-${var.account_id}"

  # continua contando até a análise dos falsos positivos deste ambiente
  waf_managed_rules_count_mode = true

  tags = {
    Terraform   = "true"
    Project     = "paynorte"
    Environment = "dev"
    Owner       = "plataforma"
  }
}
