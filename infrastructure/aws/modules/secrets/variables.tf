variable "secrets" {
  description = "Segredos por nome, sem valor. Só as roles informadas podem ler o valor."
  type = map(object({
    description      = string
    reader_role_arns = list(string)
    rotation = optional(object({
      lambda_arn = string
      # role de execução da Lambda: é ela que lê e grava o segredo durante a rotação
      role_arn = string
      days     = optional(number, 30)
    }))
  }))

  validation {
    condition = alltrue([
      for item in var.secrets : length(item.reader_role_arns) > 0 && alltrue([
        for arn in concat(item.reader_role_arns, item.rotation == null ? [] : [item.rotation.role_arn]) :
        can(regex("^arn:[a-z-]+:iam::[0-9]{12}:role/[A-Za-z0-9+=,.@_/-]+$", arn))
      ])
    ])
    error_message = "Informe ao menos um leitor. Leitor e rotação precisam ser roles IAM exatas, sem curinga."
  }

  validation {
    condition     = alltrue([for item in var.secrets : item.rotation == null ? true : item.rotation.days >= 1 && item.rotation.days <= 90])
    error_message = "A rotação precisa acontecer a cada 1 a 90 dias."
  }
}

variable "kms_key_arn" {
  description = "Chave KMS dos segredos."
  type        = string
}

variable "recovery_window_in_days" {
  description = "Prazo para recuperar um segredo excluído."
  type        = number
  default     = 30

  validation {
    condition     = var.recovery_window_in_days >= 7 && var.recovery_window_in_days <= 30
    error_message = "O prazo precisa ser de 7 a 30 dias."
  }
}

variable "tags" {
  description = "Tags aplicadas a todos os recursos."
  type        = map(string)
  default     = {}
}
