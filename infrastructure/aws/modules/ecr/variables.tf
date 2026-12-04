variable "repository_names" {
  type        = set(string)
  description = "Nomes dos repositórios ECR a serem criados."
}

variable "kms_key_arn" {
  type        = string
  description = "ARN da chave KMS para criptografia das imagens."
}

variable "untagged_expiration_days" {
  type        = number
  description = "Dias após o push para expirar imagens sem tag."
  default     = 14
}

variable "tags" {
  type        = map(string)
  description = "Tags aplicadas a todos os recursos que suportam."
  default     = {}
}
