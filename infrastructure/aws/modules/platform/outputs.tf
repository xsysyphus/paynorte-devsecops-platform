output "cluster_name" {
  description = "Nome do cluster EKS."
  value       = module.eks.cluster_name
}

output "ecr_repository_urls" {
  description = "Endereço de cada repositório."
  value       = module.ecr.repository_urls
}

output "publish_role_arn" {
  description = "Role do GitHub Actions. Nula quando a publicação está desativada."
  value       = one(module.github_oidc[*].publish_role_arn)
}

output "on_call_topic_arn" {
  description = "Tópico em que o plantão precisa ser inscrito."
  value       = aws_sns_topic.on_call.arn
}
