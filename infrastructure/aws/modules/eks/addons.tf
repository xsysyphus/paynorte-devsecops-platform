# Addons EKS
# Ordem: identidade e CNI antes do node group; CoreDNS depois.
# A dependência implícita no cluster garante a ordem relativa ao cluster.

resource "aws_eks_addon" "pod_identity_agent" {
  cluster_name = aws_eks_cluster.this.name
  addon_name   = "eks-pod-identity-agent"

  depends_on = [aws_eks_cluster.this]

  tags = var.tags
}

resource "aws_eks_addon" "vpc_cni" {
  cluster_name = aws_eks_cluster.this.name
  addon_name   = "vpc-cni"

  # enableNetworkPolicy via JSON de configuração
  configuration_values = jsonencode({
    enableNetworkPolicy = "true"
    enableIpv6          = "false"
  })

  depends_on = [aws_eks_cluster.this, aws_iam_role_policy_attachment.cni]

  tags = var.tags
}

resource "aws_eks_addon" "kube_proxy" {
  cluster_name = aws_eks_cluster.this.name
  addon_name   = "kube-proxy"

  depends_on = [aws_eks_cluster.this]

  tags = var.tags
}

resource "aws_eks_addon" "coredns" {
  cluster_name = aws_eks_cluster.this.name
  addon_name   = "coredns"

  # o CoreDNS roda como Deployment: sem nós, o addon não fica ativo e a criação termina em erro
  depends_on = [aws_eks_node_group.this]

  tags = var.tags
}
