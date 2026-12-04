variable "account_id" {
  description = "Conta que administra o IAM Identity Center."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Informe os 12 dígitos da conta."
  }
}

variable "instance_arn" {
  description = "Instância do IAM Identity Center."
  type        = string
}

variable "assignments" {
  description = "Acesso de cada grupo, por conta."
  type = map(object({
    permission_set = string
    group_id       = string
    account_id     = string
  }))
  default = {}
}
