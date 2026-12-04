module "identity_center" {
  source = "../../modules/identity-center"

  instance_arn = var.instance_arn
  assignments  = var.assignments

  # As políticas da AWS são um ponto de partida. Reduza pelo uso real, com o IAM Access Analyzer.
  permission_sets = {
    Developer = {
      description         = "Leitura para desenvolvedores. Nao altera producao."
      session_duration    = "PT4H"
      managed_policy_arns = ["arn:aws:iam::aws:policy/job-function/ViewOnlyAccess"]
    }
    Operations = {
      description         = "Diagnostico da operacao. Mudancas passam pelo Git."
      session_duration    = "PT2H"
      managed_policy_arns = ["arn:aws:iam::aws:policy/CloudWatchReadOnlyAccess", "arn:aws:iam::aws:policy/job-function/ViewOnlyAccess"]
    }
    SecurityAudit = {
      description         = "Auditoria de seguranca, sem acesso aos dados."
      session_duration    = "PT4H"
      managed_policy_arns = ["arn:aws:iam::aws:policy/SecurityAudit"]
    }
    BreakGlass = {
      description         = "Emergencia aprovada, com alarme e revisao."
      session_duration    = "PT1H"
      managed_policy_arns = ["arn:aws:iam::aws:policy/AdministratorAccess"]
    }
  }

  tags = {
    Terraform   = "true"
    Project     = "paynorte"
    Environment = "identity"
    Owner       = "seguranca"
  }
}
