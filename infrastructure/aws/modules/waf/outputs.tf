output "web_acl_arn" {
  description = "ARN da Web ACL."
  value       = aws_wafv2_web_acl.this.arn
}

output "log_group_name" {
  description = "Grupo de logs do WAF."
  value       = aws_cloudwatch_log_group.waf.name
}
