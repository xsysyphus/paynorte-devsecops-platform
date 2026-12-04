variable "name" {
  type        = string
  description = "Nome da chave KMS. O alias será alias/<name>."
}

variable "description" {
  type        = string
  description = "Descrição da chave KMS."
}

variable "service_principals" {
  type = map(object({
    actions = list(string)
    conditions = optional(list(object({
      test     = string
      variable = string
      values   = list(string)
    })), [])
  }))
  description = "Principals de serviço autorizados a usar a chave. Chave do mapa é o principal (ex.: logs.amazonaws.com)."
  default     = {}
}

variable "deletion_window_in_days" {
  type        = number
  description = "Janela de deleção da chave em dias. Entre 7 e 30."
  default     = 30

  validation {
    condition     = var.deletion_window_in_days >= 7 && var.deletion_window_in_days <= 30
    error_message = "deletion_window_in_days precisa estar entre 7 e 30."
  }
}

variable "grant_role_arns" {
  type        = list(string)
  description = "ARNs de roles IAM que podem usar a chave em discos (Encrypt, Decrypt, ReEncrypt*, GenerateDataKey*, DescribeKey) e criar grants com a condição kms:GrantIsForAWSResource=true. Ex.: AWSServiceRoleForAutoScaling."
  default     = []

  validation {
    condition = alltrue([
      for arn in var.grant_role_arns :
      can(regex("^arn:aws:iam::[0-9]{12}:role/", arn))
      && !strcontains(arn, "*")
    ])
    error_message = "Cada ARN em grant_role_arns precisa ser um ARN de role IAM válido, sem curinga."
  }
}

variable "tags" {
  type        = map(string)
  description = "Tags aplicadas a todos os recursos que suportam."
  default     = {}
}
