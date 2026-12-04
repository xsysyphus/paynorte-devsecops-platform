# Só para o plan do CI, sem conta. O script copia este arquivo para o ambiente: o state fica local e a identidade da conta
# vem do STS simulado. Os outros serviços continuam apontando para a AWS, então uma chamada a eles falharia, e não seria
# inventada.
terraform {
  backend "local" {}
}

provider "aws" {
  skip_metadata_api_check = true

  endpoints {
    sts = "http://127.0.0.1:4599"
  }
}
