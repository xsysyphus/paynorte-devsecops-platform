module "platform" {
  source = "../../modules/platform"

  environment        = "hml"
  vpc_cidr           = "10.30.0.0/16"
  azs                = ["sa-east-1a", "sa-east-1b", "sa-east-1c"]
  single_nat_gateway = false
  node_scaling       = { min = 3, desired = 3, max = 5 }
  access_entries     = var.access_entries
  alb_arns           = var.alb_arns
  github_repository  = var.github_repository
  audit_bucket_name  = "paynorte-hml-audit-${var.account_id}"

  # continua contando até a análise dos falsos positivos deste ambiente
  waf_managed_rules_count_mode = true

  tags = {
    Terraform   = "true"
    Project     = "paynorte"
    Environment = "hml"
    Owner       = "plataforma"
  }
}
