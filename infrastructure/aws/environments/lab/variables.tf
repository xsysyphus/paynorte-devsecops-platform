variable "account_id" {
  description = "Conta da AWS do laboratório. Fica em lab-secrets, fora do Git."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "A conta tem 12 dígitos."
  }
}

variable "budget_email" {
  description = "E-mail que recebe o aviso de orçamento. Fica em lab-secrets, fora do Git."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+$", var.budget_email))
    error_message = "Informe um e-mail válido."
  }
}
