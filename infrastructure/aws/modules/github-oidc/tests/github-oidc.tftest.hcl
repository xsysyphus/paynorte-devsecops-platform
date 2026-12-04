mock_provider "aws" {}

variables {
  create_provider     = false
  provider_arn        = "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com"
  ecr_repository_arns = ["arn:aws:ecr:sa-east-1:111122223333:repository/app"]
  repository          = { owner = "dono", owner_id = "123", name = "repo", id = "456" }
}

run "trust_is_exact_and_uses_the_issuer_name" {
  command = plan

  assert {
    condition = jsondecode(aws_iam_role.publish.assume_role_policy).Statement[0].Condition == {
      StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = "repo:dono@123/repo@456:environment:release"
      }
    }
    error_message = "A confiança precisa usar o emissor, com aud e sub exatos."
  }

  assert {
    condition     = aws_iam_role.publish.max_session_duration == 3600
    error_message = "A sessão precisa durar no máximo 1 hora."
  }
}

run "only_login_uses_wildcard_and_nothing_reaches_eks" {
  command = plan

  assert {
    condition     = join(",", [for item in jsondecode(aws_iam_role_policy.publish.policy).Statement : item.Action if item.Resource == "*"]) == "ecr:GetAuthorizationToken"
    error_message = "Só o login no ECR pode usar recurso genérico."
  }

  assert {
    condition     = !strcontains(aws_iam_role_policy.publish.policy, "eks:") && !strcontains(aws_iam_role_policy.publish.policy, "ecr:*")
    error_message = "A publicação não pode acessar o EKS nem administrar o ECR."
  }
}

run "creates_the_provider_with_the_right_audience" {
  command = plan

  variables {
    create_provider = true
    provider_arn    = null
  }

  assert {
    condition     = aws_iam_openid_connect_provider.github[0].url == "https://token.actions.githubusercontent.com" && contains(aws_iam_openid_connect_provider.github[0].client_id_list, "sts.amazonaws.com")
    error_message = "O provedor precisa usar o emissor do GitHub e a audiência da AWS."
  }
}

run "rejects_wildcard_in_repository" {
  command = plan

  variables {
    repository = { owner = "dono", owner_id = "123", name = "*", id = "456" }
  }

  expect_failures = [var.repository]
}

run "rejects_missing_ids" {
  command = plan

  variables {
    repository = { owner = "dono", owner_id = "", name = "repo", id = "456" }
  }

  expect_failures = [var.repository]
}

run "rejects_wildcard_in_environment_and_ecr" {
  command = plan

  variables {
    environment         = "*"
    ecr_repository_arns = ["arn:aws:ecr:sa-east-1:111122223333:repository/*"]
  }

  expect_failures = [var.environment, var.ecr_repository_arns]
}
