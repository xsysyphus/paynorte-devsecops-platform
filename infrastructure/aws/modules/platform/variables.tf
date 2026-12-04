variable "environment" {
  description = "Ambiente: dev, hml ou prd."
  type        = string

  validation {
    condition     = contains(["dev", "hml", "prd"], var.environment)
    error_message = "Use dev, hml ou prd."
  }
}

variable "vpc_cidr" {
  description = "Faixa /16 da VPC. As NetworkPolicies do overlay usam as subnets desta faixa."
  type        = string
}

variable "azs" {
  description = "Zonas de disponibilidade."
  type        = list(string)
}

variable "single_nat_gateway" {
  description = "Usa um só NAT. Reduz custo e disponibilidade. Não é aceito em prd."
  type        = bool
  default     = false

  validation {
    condition     = !(var.single_nat_gateway && var.environment == "prd")
    error_message = "Produção precisa de um NAT por zona."
  }
}

variable "node_scaling" {
  description = "Quantidade de nós."
  type = object({
    min     = number
    desired = number
    max     = number
  })

  validation {
    condition     = var.environment != "prd" || var.node_scaling.min >= 3
    error_message = "Produção precisa de pelo menos três nós, um por zona."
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
  description = "ALBs protegidos pelo WAF. O controlador do Kubernetes os cria depois do cluster."
  type        = map(string)
  default     = {}
}

variable "waf_managed_rules_count_mode" {
  description = "Mantém os grupos gerenciados do WAF só contando."
  type        = bool
  default     = true
}

variable "github_repository" {
  description = "Repositório que pode publicar no ECR desta conta. Nulo desativa a publicação."
  type = object({
    owner    = string
    owner_id = string
    name     = string
    id       = string
  })
  default = null
}

variable "audit_bucket_name" {
  description = "Nome global do bucket de auditoria."
  type        = string
}

variable "tags" {
  description = "Tags aplicadas a todos os recursos."
  type        = map(string)
  default     = {}
}
