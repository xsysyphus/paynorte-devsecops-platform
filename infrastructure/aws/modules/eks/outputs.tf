output "cluster_name" {
  value       = aws_eks_cluster.this.name
  description = "Nome do cluster EKS."
}

output "cluster_arn" {
  value       = aws_eks_cluster.this.arn
  description = "ARN do cluster EKS."
}

output "cluster_security_group_id" {
  value       = aws_eks_cluster.this.vpc_config[0].cluster_security_group_id
  description = "ID do security group do cluster."
}

output "node_role_arn" {
  value       = aws_iam_role.node.arn
  description = "ARN da role IAM dos nós."
}

output "workload_role_arns" {
  value = {
    for key, role in aws_iam_role.workload : key => role.arn
  }
  description = "Mapa identificador -> ARN das roles de workload identity."
}
