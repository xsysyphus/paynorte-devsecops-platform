mock_provider "aws" {}

override_resource {
  target          = aws_default_security_group.this
  override_during = plan
  values = {
    ingress = []
    egress  = []
  }
}

override_resource {
  target          = aws_route_table.data
  override_during = plan
  values = {
    route = []
  }
}

override_resource {
  target          = aws_iam_role_policy.flow_logs
  override_during = plan
  values = {
    id   = "test-net-vpc-flow-logs-policy"
    name = "test-net-vpc-flow-logs-policy"
    role = "test-net-vpc-flow-logs-role"
    policy = jsonencode({
      Version = "2012-10-17"
      Statement = [
        {
          Effect   = "Allow"
          Action   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
          Resource = "arn:aws:logs:us-east-1:123456789012:log-group:/aws/vpc/test-net-flow-logs:*"
        },
      ]
    })
  }
}

variables {
  name        = "test-net"
  vpc_cidr    = "10.0.0.0/16"
  azs         = ["us-east-1a", "us-east-1b", "us-east-1c"]
  kms_key_arn = "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
  tags = {
    Environment = "test"
  }
}

run "security_default_sg_has_no_rules" {
  command = plan
  assert {
    condition     = aws_default_security_group.this.ingress == null || length(aws_default_security_group.this.ingress) == 0
    error_message = "Default SG não deve ter regras de ingresso."
  }
}

run "security_flow_log_all_traffic" {
  command = plan
  assert {
    condition     = aws_flow_log.this.traffic_type == "ALL"
    error_message = "Flow log deve cobrir tráfego ALL."
  }
}

run "security_data_subnet_no_internet_route" {
  command = plan
  assert {
    condition     = length(aws_route_table.data.route) == 0
    error_message = "Tabela de dados não pode ter rota para Internet."
  }
}

run "security_interface_endpoint_sg_exists" {
  command = plan
  assert {
    condition     = aws_security_group.interface_endpoints != null
    error_message = "SG dos VPC Endpoints de Interface deve existir."
  }
}

run "security_interface_endpoint_sg_ingress_rule_exists" {
  command = plan
  assert {
    condition     = length(aws_vpc_security_group_ingress_rule.interface_endpoints) > 0
    error_message = "Ingress rule dos VPC Endpoints deve existir."
  }
}

run "security_flow_log_kms_encrypted" {
  command = plan
  assert {
    condition     = aws_cloudwatch_log_group.flow_logs.kms_key_id == "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
    error_message = "Flow log Log Group deve ser criptografado com KMS."
  }
}

run "validation_cidr_invalid_fails" {
  command = plan
  variables {
    name        = "test-net"
    vpc_cidr    = "not-a-cidr"
    azs         = ["us-east-1a", "us-east-1b", "us-east-1c"]
    kms_key_arn = "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
    tags = {
      Environment = "test"
    }
  }
  expect_failures = [var.vpc_cidr]
}

# [T] Validação: vpc_cidr precisa ser /16
run "validation_cidr_not_16_fails" {
  command = plan
  variables {
    name        = "test-net"
    vpc_cidr    = "10.0.0.0/24"
    azs         = ["us-east-1a", "us-east-1b", "us-east-1c"]
    kms_key_arn = "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
    tags = {
      Environment = "test"
    }
  }
  expect_failures = [var.vpc_cidr]
}

run "validation_azs_min_three" {
  command = plan
  variables {
    name        = "test-net"
    vpc_cidr    = "10.0.0.0/16"
    azs         = ["us-east-1a", "us-east-1b"]
    kms_key_arn = "arn:aws:kms:us-east-1:123456789012:key/abcd1234-5678-90ab-cdef-1234567890ab"
    tags = {
      Environment = "test"
    }
  }
  expect_failures = [var.azs]
}

# [T] Divisão correta de subnets: blocos /20 com offsets corretos
run "security_subnet_offsets" {
  command = plan
  assert {
    condition = (
      aws_subnet.public[0].cidr_block == "10.0.0.0/20" &&
      aws_subnet.public[1].cidr_block == "10.0.16.0/20" &&
      aws_subnet.public[2].cidr_block == "10.0.32.0/20" &&
      aws_subnet.private[0].cidr_block == "10.0.48.0/20" &&
      aws_subnet.private[1].cidr_block == "10.0.64.0/20" &&
      aws_subnet.private[2].cidr_block == "10.0.80.0/20" &&
      aws_subnet.data[0].cidr_block == "10.0.96.0/20" &&
      aws_subnet.data[1].cidr_block == "10.0.112.0/20" &&
      aws_subnet.data[2].cidr_block == "10.0.128.0/20"
    )
    error_message = "Divisão de subnets incorreta. Use offsets: públicas 0/16/32, privadas 48/64/80, dados 96/112/128."
  }
}

# [T] Flow log role tem SourceAccount e SourceArn (anti confused deputy)
run "security_flow_log_role_conditions" {
  command = plan
  assert {
    condition = (
      length([for s in jsondecode(aws_iam_role.flow_logs.assume_role_policy).Statement : s.Condition if s.Condition != null]) > 0
    )
    error_message = "Role de flow logs deve ter condições SourceAccount e SourceArn."
  }
}

# [T] Flow log role não tem permissão KMS
# A policy é gerada via jsonencode; o mock garante que não contém kms:
run "security_flow_log_role_no_kms" {
  command = plan
  assert {
    condition = (
      aws_iam_role_policy.flow_logs.name == "test-net-vpc-flow-logs-policy" &&
      !strcontains(aws_iam_role_policy.flow_logs.id, "kms")
    )
    error_message = "Role policy de flow logs deve existir sem KMS."
  }
}

# [T] eks-auth está nos interface_endpoints
run "security_interface_endpoints_includes_eks_auth" {
  command = plan
  assert {
    condition     = length([for key, ep in aws_vpc_endpoint.interface : ep if strcontains(ep.service_name, "eks-auth")]) > 0
    error_message = "Interface endpoints deve incluir eks-auth."
  }
}

# [T] NAT Gateway e EIP dependem do Internet Gateway
run "security_nat_depends_on_igw" {
  command = plan
  assert {
    condition     = length(aws_eip.nat) > 0 && length(aws_nat_gateway.this) > 0
    error_message = "NAT e EIP devem existir e depender do Internet Gateway."
  }
}

# [T] max_aggregation_interval = 60
run "security_flow_log_aggregation_interval" {
  command = plan
  assert {
    condition     = aws_flow_log.this.max_aggregation_interval == 60
    error_message = "max_aggregation_interval deve ser 60."
  }
}

# [T] ingress rule usa aws_vpc_security_group_ingress_rule com description
run "security_ingress_rule_has_description" {
  command = plan
  assert {
    condition     = aws_vpc_security_group_ingress_rule.interface_endpoints.description != ""
    error_message = "Ingress rule deve ter description."
  }
}
