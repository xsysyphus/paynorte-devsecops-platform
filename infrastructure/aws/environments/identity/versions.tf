terraform {
  required_version = ">= 1.11.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.74"
    }
  }

  # O bucket do state é criado antes, em conta separada, e informado com -backend-config.
  backend "s3" {
    key          = "paynorte/identity/terraform.tfstate"
    region       = "sa-east-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = "sa-east-1"
  # trava: com a credencial de outra conta, o Terraform para antes de ler ou alterar recursos
  allowed_account_ids = [var.account_id]
}
