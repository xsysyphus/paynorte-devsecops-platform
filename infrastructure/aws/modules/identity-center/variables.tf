variable "instance_arn" {
  description = "Instância do IAM Identity Center."
  type        = string
}

variable "permission_sets" {
  description = "Permission sets por nome. O acesso administrativo só existe em BreakGlass, com sessão de 1 hora."
  type = map(object({
    description                 = string
    session_duration            = string
    managed_policy_arns         = optional(list(string), [])
    inline_policy               = optional(string)
    boundary_managed_policy_arn = optional(string)
  }))

  validation {
    condition     = alltrue([for item in var.permission_sets : contains(["PT1H", "PT2H", "PT3H", "PT4H"], item.session_duration)])
    error_message = "A sessão precisa durar de 1 a 4 horas (PT1H a PT4H)."
  }

  validation {
    condition     = alltrue([for name, item in var.permission_sets : item.session_duration == "PT1H" if name == "BreakGlass"])
    error_message = "A sessão do BreakGlass precisa ser de exatamente 1 hora."
  }

  validation {
    condition = alltrue(flatten([
      for name, item in var.permission_sets : [
        for arn in item.managed_policy_arns :
        !contains(["AdministratorAccess", "IAMFullAccess", "PowerUserAccess"], reverse(split("/", arn))[0])
      ] if name != "BreakGlass"
    ]))
    error_message = "Só o BreakGlass pode usar AdministratorAccess, IAMFullAccess ou PowerUserAccess."
  }

  validation {
    condition = alltrue(flatten([
      for name, item in var.permission_sets : [
        for statement in flatten([jsondecode(item.inline_policy).Statement]) :
        !(statement.Effect == "Allow" && (contains(flatten([try(statement.Action, [])]), "*") || can(statement.NotAction)))
      ] if name != "BreakGlass" && item.inline_policy != null
    ]))
    error_message = "Uma política própria não pode permitir todas as ações nem usar Allow com NotAction."
  }
}

variable "assignments" {
  description = "Acessos por grupo. Não existe atribuição direta a pessoas."
  type = map(object({
    permission_set = string
    group_id       = string
    account_id     = string
  }))
  default = {}

  validation {
    condition = alltrue([
      for item in var.assignments :
      contains(keys(var.permission_sets), item.permission_set) && can(regex("^[0-9]{12}$", item.account_id))
    ])
    error_message = "Use um permission set existente e uma conta com 12 dígitos."
  }
}

variable "tags" {
  description = "Tags aplicadas a todos os recursos."
  type        = map(string)
  default     = {}
}
