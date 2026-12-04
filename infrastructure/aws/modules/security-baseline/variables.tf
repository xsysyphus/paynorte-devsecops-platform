variable "name" {
  description = "Prefixo dos recursos e nome da trilha do CloudTrail."
  type        = string
}

variable "log_bucket_name" {
  description = "Nome global do bucket de auditoria."
  type        = string
}

variable "kms_key_arn" {
  description = "Chave KMS das trilhas. A política da chave precisa liberar CloudTrail e Config."
  type        = string
}

variable "object_lock_days" {
  description = "Dias em que os registros não podem ser apagados sem permissão especial."
  type        = number
  default     = 365

  validation {
    condition     = var.object_lock_days >= 365
    error_message = "A retenção precisa ser de pelo menos 365 dias."
  }
}

variable "alarm_topic_arn" {
  description = "Tópico SNS do plantão. A política dele precisa permitir a publicação pelo EventBridge."
  type        = string
}

variable "enable_inspector" {
  description = "Ativa o Inspector para ECR e EC2. Tem custo por uso."
  type        = bool
  default     = true
}

variable "enable_config" {
  description = "Ativa o AWS Config. Tem custo por item de configuração."
  type        = bool
  default     = true
}

variable "create_config_service_role" {
  description = "Cria a service-linked role do Config. Use false se ela já existir na conta."
  type        = bool
  default     = true
}

variable "tags" {
  description = "Tags aplicadas a todos os recursos."
  type        = map(string)
  default     = {}
}
