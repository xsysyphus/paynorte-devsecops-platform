mock_provider "aws" {}

# Valores válidos para data sources que o mock gera dados aleatórios
override_data {
  target          = data.aws_partition.current
  override_during = plan
  values = {
    partition = "aws"
  }
}

override_data {
  target          = data.aws_caller_identity.current
  override_during = plan
  values = {
    account_id = "123456789012"
  }
}

override_data {
  target          = data.aws_region.current
  override_during = plan
  values = {
    region = "us-east-1"
  }
}

override_resource {
  target          = aws_launch_template.this
  override_during = plan
  values = {
    latest_version = 1
  }
}

variables {
  cluster_name            = "test-eks"
  kubernetes_version      = "1.36"
  private_subnet_ids      = ["subnet-aaa", "subnet-bbb", "subnet-ccc"]
  kms_key_arn             = "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
  node_volume_kms_key_arn = "arn:aws:kms:us-east-1:123456789012:key/fe123456-7890-abcd-ef12-34567890abcd"
  log_retention_days      = 365
  node_instance_types     = ["m7i.large"]
  node_ami_type           = "BOTTLEROCKET_x86_64"
  node_data_volume_size   = 50
  node_scaling = {
    min     = 2
    desired = 2
    max     = 5
  }
  tags = {
    Environment = "test"
  }
}

run "security_endpoint_private_only" {
  command = plan

  assert {
    condition     = aws_eks_cluster.this.vpc_config[0].endpoint_private_access == true && aws_eks_cluster.this.vpc_config[0].endpoint_public_access == false
    error_message = "Cluster EKS deve ter apenas endpoint privado (sem acesso público)."
  }
}

run "security_api_auth_mode" {
  command = plan

  assert {
    condition     = aws_eks_cluster.this.access_config[0].authentication_mode == "API"
    error_message = "Cluster EKS deve usar authentication_mode API."
  }
}

run "security_no_bootstrap_admin" {
  command = plan

  assert {
    condition     = aws_eks_cluster.this.access_config[0].bootstrap_cluster_creator_admin_permissions == false
    error_message = "bootstrap_cluster_creator_admin_permissions deve ser false."
  }
}

run "security_secrets_encrypted" {
  command = plan

  assert {
    condition     = length(aws_eks_cluster.this.encryption_config) >= 1
    error_message = "Cluster EKS deve ter encryption_config para secrets."
  }
}

run "security_deletion_protection" {
  command = plan

  assert {
    condition     = aws_eks_cluster.this.deletion_protection == true
    error_message = "deletion_protection deve estar ativado no cluster EKS."
  }
}

run "security_launch_template_imdsv2" {
  command = plan

  assert {
    condition     = aws_launch_template.this.metadata_options[0].http_tokens == "required"
    error_message = "Launch template deve exigir IMDSv2 (http_tokens = required)."
  }
}

run "security_launch_template_hop_limit" {
  command = plan

  assert {
    condition     = aws_launch_template.this.metadata_options[0].http_put_response_hop_limit == 1
    error_message = "Launch template deve ter http_put_response_hop_limit = 1."
  }
}

run "security_launch_template_ebs_encrypted" {
  command = plan

  assert {
    condition = alltrue([
      for bdm in aws_launch_template.this.block_device_mappings : bdm.ebs[0].encrypted == "true"
    ])
    error_message = "EBS nos nós deve ser criptografado."
  }
}

# [T] 1. node_ami_type começa com BOTTLEROCKET_ e não é ARM
run "security_node_ami_type_bottlerocket_x86" {
  command = plan

  assert {
    condition     = startswith(aws_eks_node_group.this.ami_type, "BOTTLEROCKET_") && !strcontains(aws_eks_node_group.this.ami_type, "ARM")
    error_message = "AMI type deve ser Bottlerocket x86_64 (começa com BOTTLEROCKET_, sem ARM)."
  }
}

# [T] 2. Dois discos no launch template: xvda e xvdb
run "security_launch_template_two_disks" {
  command = plan

  assert {
    condition = (
      length([for bdm in aws_launch_template.this.block_device_mappings : bdm.device_name]) == 2 &&
      contains([for bdm in aws_launch_template.this.block_device_mappings : bdm.device_name], "/dev/xvda") &&
      contains([for bdm in aws_launch_template.this.block_device_mappings : bdm.device_name], "/dev/xvdb")
    )
    error_message = "Launch template deve ter dois discos: /dev/xvda e /dev/xvdb."
  }
}

# [T] 2. xvda tem 10 GiB
run "security_launch_template_xvda_10gib" {
  command = plan

  assert {
    condition = one([
      for bdm in aws_launch_template.this.block_device_mappings :
      bdm.ebs[0].volume_size
      if bdm.device_name == "/dev/xvda"
    ]) == 10
    error_message = "/dev/xvda deve ter 10 GiB."
  }
}

# [T] 3. Discos usam node_volume_kms_key_arn, não kms_key_arn
run "security_launch_template_disks_use_volume_kms_key" {
  command = plan

  assert {
    condition = alltrue([
      for bdm in aws_launch_template.this.block_device_mappings :
      bdm.ebs[0].kms_key_id == "arn:aws:kms:us-east-1:123456789012:key/fe123456-7890-abcd-ef12-34567890abcd"
    ])
    error_message = "Discos devem usar node_volume_kms_key_arn."
  }
}

# [T] 4. Access entries: cluster scope só AmazonEKSViewPolicy
run "security_access_entry_cluster_view_only" {
  command = plan

  variables {
    cluster_name            = "test-eks"
    kubernetes_version      = "1.36"
    private_subnet_ids      = ["subnet-aaa", "subnet-bbb"]
    kms_key_arn             = "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
    node_volume_kms_key_arn = "arn:aws:kms:us-east-1:123456789012:key/fe123456-7890-abcd-ef12-34567890abcd"
    node_scaling = {
      min     = 1
      desired = 1
      max     = 3
    }
    access_entries = {
      view = {
        principal_arn = "arn:aws:iam::123456789012:role/viewer"
        policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSViewPolicy"
        namespaces    = []
      }
    }
  }

  assert {
    condition     = length(var.access_entries) == 1
    error_message = "AmazonEKSViewPolicy em cluster scope deve ser aceita."
  }
}

# [T] 4. Access entries: cluster scope recusa AmazonEKSAdminViewPolicy
run "security_access_entry_cluster_rejects_admin_view" {
  command = plan

  variables {
    cluster_name            = "test-eks"
    kubernetes_version      = "1.36"
    private_subnet_ids      = ["subnet-aaa", "subnet-bbb"]
    kms_key_arn             = "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
    node_volume_kms_key_arn = "arn:aws:kms:us-east-1:123456789012:key/fe123456-7890-abcd-ef12-34567890abcd"
    node_scaling = {
      min     = 1
      desired = 1
      max     = 3
    }
    access_entries = {
      admin_view = {
        principal_arn = "arn:aws:iam::123456789012:role/admin-viewer"
        policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSAdminViewPolicy"
        namespaces    = []
      }
    }
  }

  expect_failures = [var.access_entries]
}

# [T] 4. Access entries: namespace scope recusa AmazonEKSAdminPolicy
run "security_access_entry_namespace_rejects_admin" {
  command = plan

  variables {
    cluster_name            = "test-eks"
    kubernetes_version      = "1.36"
    private_subnet_ids      = ["subnet-aaa", "subnet-bbb"]
    kms_key_arn             = "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
    node_volume_kms_key_arn = "arn:aws:kms:us-east-1:123456789012:key/fe123456-7890-abcd-ef12-34567890abcd"
    node_scaling = {
      min     = 1
      desired = 1
      max     = 3
    }
    access_entries = {
      ns_admin = {
        principal_arn = "arn:aws:iam::123456789012:role/ns-admin"
        policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSAdminPolicy"
        namespaces    = ["paynorte"]
      }
    }
  }

  expect_failures = [var.access_entries]
}

# [T] 5. bootstrap_self_managed_addons = false
run "security_bootstrap_self_managed_addons_false" {
  command = plan

  assert {
    condition     = aws_eks_cluster.this.bootstrap_self_managed_addons == false
    error_message = "bootstrap_self_managed_addons deve ser false."
  }
}

# [T] 8. vpc_id removido (não aceita mais a variável)
# [T] 9. Tags propagadas para launch template (tag_specifications)
run "security_launch_template_tag_specifications" {
  command = plan

  assert {
    condition = (
      length([for ts in aws_launch_template.this.tag_specifications : ts if ts.resource_type == "instance"]) > 0 &&
      length([for ts in aws_launch_template.this.tag_specifications : ts if ts.resource_type == "volume"]) > 0 &&
      length([for ts in aws_launch_template.this.tag_specifications : ts if ts.resource_type == "network-interface"]) > 0
    )
    error_message = "Launch template deve ter tag_specifications para instance, volume e network-interface."
  }
}

run "validation_private_subnet_min_two" {
  command = plan

  variables {
    cluster_name            = "test-eks"
    kubernetes_version      = "1.36"
    private_subnet_ids      = ["subnet-aaa"]
    kms_key_arn             = "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
    node_volume_kms_key_arn = "arn:aws:kms:us-east-1:123456789012:key/fe123456-7890-abcd-ef12-34567890abcd"
    node_scaling = {
      min     = 1
      desired = 1
      max     = 3
    }
  }

  expect_failures = [var.private_subnet_ids]
}

run "validation_admin_policy_rejected" {
  command = plan

  variables {
    cluster_name            = "test-eks"
    kubernetes_version      = "1.36"
    private_subnet_ids      = ["subnet-aaa", "subnet-bbb"]
    kms_key_arn             = "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
    node_volume_kms_key_arn = "arn:aws:kms:us-east-1:123456789012:key/fe123456-7890-abcd-ef12-34567890abcd"
    node_scaling = {
      min     = 1
      desired = 1
      max     = 3
    }
    access_entries = {
      admin = {
        principal_arn = "arn:aws:iam::123456789012:role/admin-role"
        policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"
        namespaces    = []
      }
    }
  }

  expect_failures = [var.access_entries]
}

# [T] 2. node_data_volume_size default 50, mínimo 30
run "validation_node_data_volume_size_min" {
  command = plan

  variables {
    cluster_name            = "test-eks"
    kubernetes_version      = "1.36"
    private_subnet_ids      = ["subnet-aaa", "subnet-bbb"]
    kms_key_arn             = "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
    node_volume_kms_key_arn = "arn:aws:kms:us-east-1:123456789012:key/fe123456-7890-abcd-ef12-34567890abcd"
    node_data_volume_size   = 20
    node_scaling = {
      min     = 1
      desired = 1
      max     = 3
    }
  }

  expect_failures = [var.node_data_volume_size]
}

# [T] 1. node_ami_type validation rejeita ARM
run "validation_node_ami_type_rejects_arm" {
  command = plan

  variables {
    cluster_name            = "test-eks"
    kubernetes_version      = "1.36"
    private_subnet_ids      = ["subnet-aaa", "subnet-bbb"]
    kms_key_arn             = "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
    node_volume_kms_key_arn = "arn:aws:kms:us-east-1:123456789012:key/fe123456-7890-abcd-ef12-34567890abcd"
    node_ami_type           = "BOTTLEROCKET_ARM_64"
    node_scaling = {
      min     = 1
      desired = 1
      max     = 3
    }
  }

  expect_failures = [var.node_ami_type]
}
