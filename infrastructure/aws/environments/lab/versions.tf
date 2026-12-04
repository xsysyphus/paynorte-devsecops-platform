terraform {
  required_version = ">= 1.11.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.74"
    }
  }

  # O bucket é criado por scripts/lab/aws.sh bootstrap e informado com -backend-config, fora do Git.
  # Sem trava: a guarda da conta proíbe apagar objetos, e soltar a trava é apagar o arquivo dela. Um operador só.
  backend "s3" {
    key          = "paynorte/lab/terraform.tfstate"
    region       = "us-east-2"
    encrypt      = true
    use_lockfile = false
  }
}

provider "aws" {
  region = "us-east-2"
  # trava: com a credencial de outra conta, o Terraform para antes de ler ou alterar recursos
  allowed_account_ids = [var.account_id]

  default_tags {
    tags = {
      Terraform   = "true"
      Project     = "paynorte"
      Environment = "lab"
      Service     = "laboratorio"
    }
  }
}
