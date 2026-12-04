output "instance_id" {
  description = "Máquina do laboratório. Acesso: aws ssm start-session --target <id>"
  value       = aws_instance.lab.id
}

output "artifacts_bucket" {
  description = "Bucket com as imagens, as ferramentas e o código que a máquina usa"
  value       = aws_s3_bucket.artifacts.id
}
