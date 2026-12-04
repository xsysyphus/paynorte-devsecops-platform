variable "role_name" {
  description = "Nome da role de publicação."
  type        = string
  default     = "paynorte-github-publish"
}

variable "repository" {
  description = "Identidade do repositório no GitHub. Os IDs impedem que outro repositório com o mesmo nome assuma a role."
  type = object({
    owner    = string
    owner_id = string
    name     = string
    id       = string
  })

  validation {
    condition = (
      can(regex("^[A-Za-z0-9-]+$", var.repository.owner)) && can(regex("^[A-Za-z0-9._-]+$", var.repository.name)) &&
      can(regex("^[0-9]+$", var.repository.owner_id)) && can(regex("^[0-9]+$", var.repository.id))
    )
    error_message = "Informe nomes sem curinga e IDs numéricos."
  }
}

variable "environment" {
  description = "Environment protegido do GitHub que pode assumir a role."
  type        = string
  default     = "release"

  validation {
    condition     = can(regex("^[A-Za-z0-9_-]+$", var.environment))
    error_message = "O environment não aceita curinga nem dois-pontos."
  }
}

variable "ecr_repository_arns" {
  description = "Repositórios que podem receber imagens."
  type        = list(string)

  validation {
    condition     = length(var.ecr_repository_arns) > 0 && alltrue([for arn in var.ecr_repository_arns : !strcontains(arn, "*")])
    error_message = "Informe pelo menos um repositório, sem curinga."
  }
}

variable "create_provider" {
  description = "Cria o provedor OIDC. Use false se ele já existir na conta e informe provider_arn."
  type        = bool
  default     = true
}

variable "provider_arn" {
  description = "ARN do provedor OIDC existente. Só é usado quando create_provider é false."
  type        = string
  default     = null

  validation {
    condition     = var.create_provider || var.provider_arn != null
    error_message = "Informe provider_arn quando create_provider for false."
  }
}

variable "tags" {
  description = "Tags aplicadas a todos os recursos."
  type        = map(string)
  default     = {}
}
