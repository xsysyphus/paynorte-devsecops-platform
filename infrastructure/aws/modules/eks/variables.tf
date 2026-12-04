variable "cluster_name" {
  type        = string
  description = "Nome do cluster EKS."
}

variable "kubernetes_version" {
  type        = string
  description = "Versão do Kubernetes."
  default     = "1.36"
}

variable "private_subnet_ids" {
  type        = list(string)
  description = "IDs das subnets privadas para o cluster e node groups. Mínimo 2."

  validation {
    condition     = length(var.private_subnet_ids) >= 2
    error_message = "São necessárias ao menos 2 subnets privadas para o EKS."
  }
}

variable "kms_key_arn" {
  type        = string
  description = "ARN da chave KMS para criptografia de secrets e logs."
}

variable "node_volume_kms_key_arn" {
  type        = string
  description = "ARN da chave KMS para criptografia dos volumes EBS dos nós (deve ser acessível pela role de Auto Scaling)."
}

variable "log_retention_days" {
  type        = number
  description = "Dias de retenção dos logs do cluster no CloudWatch. Mínimo 365."
  default     = 365

  validation {
    condition     = var.log_retention_days >= 365
    error_message = "Retenção de logs precisa ser de ao menos 365 dias."
  }
}

variable "node_instance_types" {
  type        = list(string)
  description = "Tipos de instância para o node group gerenciado."
  default     = ["m7i.large"]
}

variable "node_ami_type" {
  type        = string
  description = "Tipo de AMI para o node group. Precisa começar com BOTTLEROCKET_ e não pode ser ARM."
  default     = "BOTTLEROCKET_x86_64"

  validation {
    condition     = startswith(var.node_ami_type, "BOTTLEROCKET_") && !strcontains(var.node_ami_type, "ARM")
    error_message = "node_ami_type precisa começar com BOTTLEROCKET_ e não pode ser variante ARM."
  }
}

variable "node_data_volume_size" {
  type        = number
  description = "Tamanho do disco /dev/xvdb (dados e containers) em GiB. Mínimo 30."
  default     = 50

  validation {
    condition     = var.node_data_volume_size >= 30
    error_message = "node_data_volume_size precisa ser de ao menos 30 GiB."
  }
}

variable "node_scaling" {
  type = object({
    min     = number
    desired = number
    max     = number
  })
  description = "Configuração de scaling do node group (min, desired, max)."
}

variable "access_entries" {
  type = map(object({
    principal_arn = string
    policy_arn    = string
    namespaces    = optional(list(string), [])
  }))
  description = "Entradas de acesso ao cluster. Chave é identificador único. namespaces vazio = escopo cluster."
  default     = {}

  validation {
    # Escopo cluster (namespaces vazio): só AmazonEKSViewPolicy (fim exato do ARN)
    # Escopo namespace: recusa AmazonEKSClusterAdminPolicy, AmazonEKSAdminPolicy e AmazonEKSAdminViewPolicy
    condition = alltrue([
      for key, entry in var.access_entries :
      length(entry.namespaces) == 0
      ? endswith(entry.policy_arn, "/AmazonEKSViewPolicy")
      : !(
        endswith(entry.policy_arn, "/AmazonEKSClusterAdminPolicy") ||
        endswith(entry.policy_arn, "/AmazonEKSAdminPolicy") ||
        endswith(entry.policy_arn, "/AmazonEKSAdminViewPolicy")
      )
    ])
    error_message = "Escopo cluster só aceita AmazonEKSViewPolicy. Escopo namespace recusa AmazonEKSClusterAdminPolicy, AmazonEKSAdminPolicy e AmazonEKSAdminViewPolicy."
  }
}

variable "workload_identities" {
  type = map(object({
    namespace       = string
    service_account = string
    policy_json     = string
  }))
  description = "Identidades de workload para Pod Identity. Chave é identificador único."
  default     = {}
}

variable "tags" {
  type        = map(string)
  description = "Tags aplicadas a todos os recursos que suportam."
  default     = {}
}
