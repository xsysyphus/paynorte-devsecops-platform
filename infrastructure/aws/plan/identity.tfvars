# Contas e grupos fictícios, só para o plan do CI. O provider exige o formato de ID do Identity Store nos grupos.
account_id   = "111111111111"
instance_arn = "arn:aws:sso:::instance/ssoins-0000000000000000"
assignments = {
  desenvolvimento-dev = { permission_set = "Developer", group_id = "00000000-0000-4000-8000-000000000001", account_id = "222222222222" }
  desenvolvimento-prd = { permission_set = "Developer", group_id = "00000000-0000-4000-8000-000000000001", account_id = "444444444444" }
  operacao-prd        = { permission_set = "Operations", group_id = "00000000-0000-4000-8000-000000000002", account_id = "444444444444" }
  auditoria-prd       = { permission_set = "SecurityAudit", group_id = "00000000-0000-4000-8000-000000000003", account_id = "444444444444" }
  emergencia-prd      = { permission_set = "BreakGlass", group_id = "00000000-0000-4000-8000-000000000004", account_id = "444444444444" }
}
