variable "account_id" {
  description = "Conta AWS deste ambiente."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Informe os 12 dígitos da conta."
  }
}

variable "access_entries" {
  description = "Acesso de pessoas ao EKS, pelas roles do Identity Center."
  type = map(object({
    principal_arn = string
    policy_arn    = string
    namespaces    = optional(list(string), [])
  }))
  default = {}
}

variable "alb_arns" {
  description = "ALBs protegidos pelo WAF."
  type        = map(string)
  default     = {}
}

variable "github_repository" {
  description = "Repositório que pode publicar imagens. Consulte os IDs com gh api repos/DONO/REPO."
  type = object({
    owner    = string
    owner_id = string
    name     = string
    id       = string
  })
  default = null
}
