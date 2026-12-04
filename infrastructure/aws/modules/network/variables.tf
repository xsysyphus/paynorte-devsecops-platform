variable "name" {
  type        = string
  description = "Nome base para os recursos da VPC."
}

variable "vpc_cidr" {
  type        = string
  description = "Bloco CIDR da VPC (ex.: 10.0.0.0/16). Precisa ser /16 para garantir divisão correta em blocos /20."

  validation {
    condition     = can(cidrhost(var.vpc_cidr, 0)) && endswith(var.vpc_cidr, "/16")
    error_message = "vpc_cidr precisa ser um bloco CIDR IPv4 /16 válido."
  }
}

variable "azs" {
  type        = list(string)
  description = "Lista de zonas de disponibilidade. Mínimo 3 para resiliência."

  validation {
    condition     = length(var.azs) >= 3
    error_message = "São necessárias ao menos 3 AZs para alta disponibilidade."
  }
}

variable "single_nat_gateway" {
  type        = bool
  description = "Se true, provisiona apenas um NAT Gateway (reduz custo, perde resiliência de AZ)."
  default     = false
}

variable "flow_log_retention_days" {
  type        = number
  description = "Dias de retenção dos flow logs no CloudWatch. Mínimo 365."
  default     = 365

  validation {
    condition     = var.flow_log_retention_days >= 365
    error_message = "Retenção de flow logs precisa ser de ao menos 365 dias."
  }
}

variable "kms_key_arn" {
  type        = string
  description = "ARN da chave KMS para criptografia dos flow logs no CloudWatch."
}

variable "interface_endpoints" {
  type        = set(string)
  description = "Serviços para criar VPC endpoints de interface. eks-auth é sempre adicionado automaticamente."
  default = [
    "ecr.api",
    "ecr.dkr",
    "sts",
    "logs",
    "secretsmanager",
    "kms",
    "sqs",
    "sns",
  ]
}

variable "private_subnet_ids_for_endpoints" {
  type        = list(string)
  description = "IDs de subnets privadas específicas para os VPC endpoints de interface. Se null, usa todas as subnets privadas."
  default     = null
}

variable "tags" {
  type        = map(string)
  description = "Tags aplicadas a todos os recursos que suportam."
  default     = {}
}
