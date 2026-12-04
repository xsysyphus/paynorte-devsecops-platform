output "audit_bucket_arn" {
  description = "Bucket das trilhas."
  value       = aws_s3_bucket.audit.arn
}

output "trail_arn" {
  description = "ARN da trilha do CloudTrail."
  value       = aws_cloudtrail.this.arn
}

output "guardduty_detector_id" {
  description = "Detector do GuardDuty."
  value       = aws_guardduty_detector.this.id
}
