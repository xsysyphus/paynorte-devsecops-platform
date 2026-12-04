output "repository_urls" {
  value = {
    for name, repo in aws_ecr_repository.this : name => repo.repository_url
  }
  description = "Mapa nome -> URL do repositório."
}

output "repository_arns" {
  value = {
    for name, repo in aws_ecr_repository.this : name => repo.arn
  }
  description = "Mapa nome -> ARN do repositório."
}
