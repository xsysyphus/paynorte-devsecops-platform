mock_provider "aws" {}

variables {
  repository_names = ["paynorte/api", "paynorte/worker"]
  kms_key_arn      = "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
  tags = {
    Environment = "test"
  }
}

run "security_tag_immutability" {
  command = plan

  assert {
    condition = alltrue([
      for repo in aws_ecr_repository.this : repo.image_tag_mutability == "IMMUTABLE"
    ])
    error_message = "Todos os repositórios ECR devem ter tags imutáveis."
  }
}

run "security_scan_on_push" {
  command = plan

  assert {
    condition = alltrue([
      for repo in aws_ecr_repository.this : repo.image_scanning_configuration[0].scan_on_push == true
    ])
    error_message = "Scan on push precisa estar habilitado em todos os repositórios."
  }
}

run "security_kms_encryption" {
  command = plan

  assert {
    condition = alltrue([
      for repo in aws_ecr_repository.this : repo.encryption_configuration[0].encryption_type == "KMS"
    ])
    error_message = "Todos os repositórios ECR devem usar criptografia KMS."
  }
}

run "security_lifecycle_exists" {
  command = plan

  assert {
    condition     = length(aws_ecr_lifecycle_policy.this) == length(aws_ecr_repository.this)
    error_message = "Cada repositório ECR deve ter uma lifecycle policy associada."
  }
}

run "security_lifecycle_only_untagged" {
  command = plan

  # A política usa tagStatus "untagged"; validamos que contém untagged
  assert {
    condition = alltrue([
      for policy in aws_ecr_lifecycle_policy.this : strcontains(policy.policy, "\"tagStatus\":\"untagged\"")
    ])
    error_message = "Lifecycle policy deve usar tagStatus untagged (só expirar imagens sem tag)."
  }
}
