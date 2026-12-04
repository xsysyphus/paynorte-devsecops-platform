data "aws_iam_policy_document" "instance_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

# Só o Session Manager. A leitura do bucket de artefatos é liberada pela política do próprio bucket.
resource "aws_iam_role" "instance" {
  name               = "${local.name}-instancia"
  description        = "Maquina do laboratorio: Session Manager e leitura dos artefatos"
  assume_role_policy = data.aws_iam_policy_document.instance_trust.json
}

resource "aws_iam_role_policy_attachment" "instance_ssm" {
  role       = aws_iam_role.instance.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "instance" {
  name = "${local.name}-instancia"
  role = aws_iam_role.instance.name
}

resource "aws_instance" "lab" {
  ami                         = local.ami
  instance_type               = local.instance_type
  subnet_id                   = aws_subnet.private.id
  vpc_security_group_ids      = [aws_security_group.instance.id]
  iam_instance_profile        = aws_iam_instance_profile.instance.name
  associate_public_ip_address = false
  user_data                   = file("${path.module}/user-data.sh")

  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
    # os containers não alcançam as credenciais da máquina: a resposta não passa de um salto de rede
    http_put_response_hop_limit = 1
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = 50
    encrypted             = true
    kms_key_id            = module.kms.key_arn
    delete_on_termination = true
  }

  tags = { Name = local.name }

  depends_on = [aws_vpc_endpoint.s3, aws_vpc_endpoint.interface]
}
