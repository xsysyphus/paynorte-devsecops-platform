# Workload Identities (Pod Identity)
resource "aws_iam_role" "workload" {
  for_each = var.workload_identities
  name     = "${var.cluster_name}-wl-${each.key}"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "pods.eks.amazonaws.com"
      }
      Action = [
        "sts:AssumeRole",
        "sts:TagSession",
      ]
      Condition = {
        StringEquals = {
          "aws:SourceAccount" = data.aws_caller_identity.current.account_id
        }
        ArnEquals = {
          "aws:SourceArn" = "arn:${data.aws_partition.current.partition}:eks:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:cluster/${var.cluster_name}"
        }
      }
    }]
  })

  tags = var.tags
}

resource "aws_iam_role_policy" "workload" {
  for_each = var.workload_identities
  name     = "workload-policy-${each.key}"
  role     = aws_iam_role.workload[each.key].name
  policy   = each.value.policy_json
}

resource "aws_eks_pod_identity_association" "workload" {
  for_each        = var.workload_identities
  cluster_name    = aws_eks_cluster.this.name
  namespace       = each.value.namespace
  service_account = each.value.service_account
  role_arn        = aws_iam_role.workload[each.key].arn

  depends_on = [aws_eks_addon.pod_identity_agent]

  tags = var.tags
}
