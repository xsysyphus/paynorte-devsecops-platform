resource "aws_vpc" "lab" {
  cidr_block           = local.cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = { Name = local.name }
}

# Registra o tráfego aceito e o recusado, para mostrar o que a máquina tentou alcançar fora dos endpoints.
resource "aws_flow_log" "lab" {
  vpc_id               = aws_vpc.lab.id
  traffic_type         = "ALL"
  log_destination_type = "s3"
  log_destination      = "${aws_s3_bucket.artifacts.arn}/flow-logs/"

  tags = { Name = local.name }

  depends_on = [aws_s3_bucket_policy.artifacts]
}

# A rede não tem internet gateway nem NAT: a única saída são os endpoints abaixo.
resource "aws_subnet" "private" {
  vpc_id            = aws_vpc.lab.id
  cidr_block        = local.cidr
  availability_zone = local.zone

  tags = { Name = "${local.name}-privada" }
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.lab.id

  tags = { Name = "${local.name}-privada" }
}

resource "aws_route_table_association" "private" {
  subnet_id      = aws_subnet.private.id
  route_table_id = aws_route_table.private.id
}

# O grupo padrão da VPC fica sem nenhuma regra, para nada usá-lo por engano.
resource "aws_default_security_group" "lab" {
  vpc_id = aws_vpc.lab.id
}

resource "aws_security_group" "instance" {
  name        = "${local.name}-instancia"
  description = "Maquina do laboratorio: sem entrada, saida so para os endpoints da AWS"
  vpc_id      = aws_vpc.lab.id
}

resource "aws_vpc_security_group_egress_rule" "instance_endpoints" {
  security_group_id            = aws_security_group.instance.id
  description                  = "Session Manager pelos endpoints privados"
  referenced_security_group_id = aws_security_group.endpoints.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_security_group_egress_rule" "instance_s3" {
  security_group_id = aws_security_group.instance.id
  description       = "S3 pelo endpoint de gateway: pacotes do sistema e artefatos"
  prefix_list_id    = aws_vpc_endpoint.s3.prefix_list_id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_security_group" "endpoints" {
  name        = "${local.name}-endpoints"
  description = "Endpoints privados: so a maquina do laboratorio entra"
  vpc_id      = aws_vpc.lab.id
}

resource "aws_vpc_security_group_ingress_rule" "endpoints_instance" {
  security_group_id            = aws_security_group.endpoints.id
  description                  = "HTTPS vindo da maquina do laboratorio"
  referenced_security_group_id = aws_security_group.instance.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_endpoint" "interface" {
  for_each = local.interface_endpoints

  vpc_id              = aws_vpc.lab.id
  service_name        = "com.amazonaws.${data.aws_region.current.region}.${each.key}"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = [aws_subnet.private.id]
  security_group_ids  = [aws_security_group.endpoints.id]
  private_dns_enabled = true

  tags = { Name = "${local.name}-${each.key}" }
}

# Pelo gateway do S3, a máquina só alcança o repositório do sistema e o bucket de artefatos, e só para ler.
data "aws_iam_policy_document" "s3_endpoint" {
  statement {
    sid = "SoLeituraDoQueOLaboratorioUsa"
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    actions = ["s3:GetObject", "s3:ListBucket"]
    resources = [
      aws_s3_bucket.artifacts.arn,
      "${aws_s3_bucket.artifacts.arn}/*",
      "arn:aws:s3:::${local.os_repository_bucket}",
      "arn:aws:s3:::${local.os_repository_bucket}/*",
    ]
  }
}

resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.lab.id
  service_name      = "com.amazonaws.${data.aws_region.current.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
  policy            = data.aws_iam_policy_document.s3_endpoint.json

  tags = { Name = "${local.name}-s3" }
}
