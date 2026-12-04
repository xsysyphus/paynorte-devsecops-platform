output "vpc_id" {
  value       = aws_vpc.this.id
  description = "ID da VPC."
}

output "vpc_cidr" {
  value       = aws_vpc.this.cidr_block
  description = "Bloco CIDR da VPC (/16)."
}

output "public_subnet_ids" {
  value       = aws_subnet.public[*].id
  description = "IDs das subnets públicas."
}

output "private_subnet_ids" {
  value       = aws_subnet.private[*].id
  description = "IDs das subnets privadas."
}

output "data_subnet_ids" {
  value       = aws_subnet.data[*].id
  description = "IDs das subnets de dados (sem rota para Internet)."
}

output "public_subnet_cidrs" {
  value       = aws_subnet.public[*].cidr_block
  description = "Blocos CIDR das subnets públicas."
}

output "private_subnet_cidrs" {
  value       = aws_subnet.private[*].cidr_block
  description = "Blocos CIDR das subnets privadas."
}

output "data_subnet_cidrs" {
  value       = aws_subnet.data[*].cidr_block
  description = "Blocos CIDR das subnets de dados."
}
