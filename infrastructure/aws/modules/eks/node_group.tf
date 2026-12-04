# Launch Template
resource "aws_launch_template" "this" {
  name = "${var.cluster_name}-node-lt"

  # Bottlerocket: sem user_data customizado; metadados via tags no lt
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  # /dev/xvda: sistema (10 GiB)
  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      volume_size           = 10
      volume_type           = "gp3"
      encrypted             = true
      kms_key_id            = var.node_volume_kms_key_arn
      delete_on_termination = true
    }
  }

  # /dev/xvdb: dados e containers (variável node_data_volume_size)
  block_device_mappings {
    device_name = "/dev/xvdb"
    ebs {
      volume_size           = var.node_data_volume_size
      volume_type           = "gp3"
      encrypted             = true
      kms_key_id            = var.node_volume_kms_key_arn
      delete_on_termination = true
    }
  }

  monitoring {
    enabled = true
  }

  # Propaga tags para instâncias, volumes e interfaces
  tag_specifications {
    resource_type = "instance"
    tags          = var.tags
  }

  tag_specifications {
    resource_type = "volume"
    tags          = var.tags
  }

  tag_specifications {
    resource_type = "network-interface"
    tags          = var.tags
  }

  tags = var.tags
}

# Node Group Gerenciado
resource "aws_eks_node_group" "this" {
  cluster_name    = aws_eks_cluster.this.name
  node_group_name = "${var.cluster_name}-ng"
  node_role_arn   = aws_iam_role.node.arn
  subnet_ids      = var.private_subnet_ids

  scaling_config {
    min_size     = var.node_scaling.min
    desired_size = var.node_scaling.desired
    max_size     = var.node_scaling.max
  }

  instance_types = var.node_instance_types
  ami_type       = var.node_ami_type

  # Capacity type ON_DEMAND para produção
  capacity_type = "ON_DEMAND"

  launch_template {
    name    = aws_launch_template.this.name
    version = aws_launch_template.this.latest_version
  }

  # Depende das policies da role do nó e dos addons essenciais
  depends_on = [
    aws_iam_role_policy_attachment.node_worker,
    aws_iam_role_policy_attachment.node_ecr_pull,
    aws_eks_addon.vpc_cni,
    aws_eks_addon.kube_proxy,
    aws_eks_addon.pod_identity_agent,
  ]

  tags = var.tags
}
