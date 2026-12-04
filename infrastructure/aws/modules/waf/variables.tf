variable "name" {
  description = "Nome da Web ACL."
  type        = string
}

variable "resource_arns" {
  description = "ALBs protegidos, por nome."
  type        = map(string)
  default     = {}
}

variable "ip_rate_limit" {
  description = "Máximo de requisições por IP na janela. Calibre com o tráfego real."
  type        = number
  default     = 1000

  validation {
    condition     = var.ip_rate_limit >= 10
    error_message = "O AWS WAF aceita limite a partir de 10."
  }
}

variable "pix_lookup_rate_limit" {
  description = "Máximo de consultas de chave Pix por IP na janela. O limite por cliente fica na aplicação."
  type        = number
  default     = 100

  validation {
    condition     = var.pix_lookup_rate_limit >= 10 && var.pix_lookup_rate_limit <= var.ip_rate_limit
    error_message = "O limite do Pix precisa ser de no mínimo 10 e não pode passar do limite geral."
  }
}

variable "pix_lookup_path_prefix" {
  description = "Início do caminho da consulta de chaves Pix, em minúsculas."
  type        = string
  default     = "/api/v1/pix/keys/"

  validation {
    condition     = startswith(var.pix_lookup_path_prefix, "/") && var.pix_lookup_path_prefix == lower(var.pix_lookup_path_prefix)
    error_message = "O caminho precisa começar com barra e estar em minúsculas."
  }
}

variable "evaluation_window_sec" {
  description = "Janela dos limites, em segundos."
  type        = number
  default     = 300

  validation {
    condition     = contains([60, 120, 300, 600], var.evaluation_window_sec)
    error_message = "Use 60, 120, 300 ou 600."
  }
}

variable "managed_rules_count_mode" {
  description = "Se verdadeiro, os grupos gerenciados só contam. Desligue depois de analisar os falsos positivos."
  type        = bool
  default     = true
}

variable "enable_bot_control" {
  description = "Ativa o Bot Control no caminho do Pix. Tem custo adicional."
  type        = bool
  default     = false
}

variable "kms_key_arn" {
  description = "Chave KMS dos logs."
  type        = string
}

variable "log_retention_days" {
  description = "Retenção dos logs."
  type        = number
  default     = 365

  validation {
    condition     = var.log_retention_days >= 365
    error_message = "A retenção precisa ser de pelo menos 365 dias."
  }
}

variable "alarm_actions" {
  description = "Destinos do alarme de bloqueios na consulta de chaves Pix."
  type        = list(string)
  default     = []
}

variable "tags" {
  description = "Tags aplicadas a todos os recursos."
  type        = map(string)
  default     = {}
}
