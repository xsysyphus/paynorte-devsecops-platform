# Infraestrutura AWS

A proposta para a PayNorte (`identity`, `dev`, `hml` e `prd`) está em Terraform, **sem implantação**. Cada módulo tem testes
com provider simulado, o que não substitui um `terraform plan` em uma conta real.

O ambiente `lab` é outra coisa: ele está aplicado numa conta própria e roda o laboratório numa máquina sem internet. Veja
[environments/lab](environments/lab/README.md).

## Onde está cada parte da proposta

- **Identidade e acesso:** `modules/identity-center` cria os permission sets e dá acesso só a grupos. A sessão dura de 1 a 4 horas, e
  só o `BreakGlass` pode ter acesso de administrador, com sessão de exatamente 1 hora. Os quatro perfis estão em
  `environments/identity`. Com `modules/github-oidc`, o GitHub publica no ECR sem chave guardada, numa sessão de até 1 hora.
- **Proteção da API Pix:** `modules/waf` tem um limite por IP e outro na consulta de chaves Pix, que respondem 429 desde o início. As
  regras gerenciadas começam contando. Os logs ocultam autorização, cookie, caminho e parâmetros, e um alarme avisa quando há muitos
  bloqueios na consulta de chaves.
- **Evidências para a auditoria:** `modules/security-baseline` cria CloudTrail com validação de integridade, S3 com Object Lock,
  GuardDuty, Security Hub, Access Analyzer, Config e Inspector. Ele também cria cinco alertas: achado grave do GuardDuty, login do root,
  início de sessão do `BreakGlass`, mudança feita com ele e tentativa de desligar as trilhas. `modules/ecr` usa tags imutáveis e varre
  cada imagem no envio.
- **Plataforma:** `modules/network`, `kms`, `eks` e `secrets`, reunidos em `modules/platform`. Os ambientes `dev`, `hml` e `prd` usam
  esse módulo, cada um em uma conta.

## Validar

```bash
scripts/verify.sh terraform
```

O workflow `Terraform plan` roda um `terraform plan` real de cada ambiente, com o provider da AWS, em contas fictícias
(`plan/*.tfvars`). Sem conta, só a identidade da conta vem de um STS simulado (`plan/sts_simulado.py`), e qualquer outra chamada à
AWS falharia. O resumo da execução mostra o que seria criado, por parte da proposta. Não existe apply. Para rodar localmente:

```bash
scripts/terraform-plan.sh dev /tmp/plan-dev
```

## Planejar em uma conta real

Faça isso só com autorização, primeiro em dev. O bucket do state precisa existir antes, em conta separada, com criptografia e
versionamento.

```bash
cd infrastructure/aws/environments/dev
cp terraform.tfvars.example terraform.tfvars
terraform init -reconfigure -backend-config="bucket=NOME-DO-BUCKET-DE-STATE"
terraform plan -out=tfplan
terraform show tfplan
```

1. Preencha o `terraform.tfvars` antes do plan. Ele fica fora do Git.
2. A trava `allowed_account_ids` interrompe o Terraform se a credencial for de outra conta. O acesso ao bucket do state usa uma
   configuração própria e precisa ter permissões separadas por ambiente.
3. Outra pessoa revisa o plano salvo. **Qualquer exclusão exige aprovação por recurso.**
4. O `apply` só usa o plano aprovado. Nunca use `-auto-approve`.

## Confirmar antes de produção

O provider simulado não comprova estes pontos:

1. **Acesso:** o MFA é exigido no Identity Center, fora do Terraform. As validações barram os erros mais comuns, mas não toda
   combinação perigosa, como `iam:PassRole` amplo. Revise as políticas com o IAM Access Analyzer.
2. **GitHub:** o `sub` do OIDC inclui os IDs do dono e do repositório. Consulte com
   `gh api repos/DONO/REPO --jq '{owner_id: .owner.id, id: .id}'` e compare a saída `subject` com um token real.
3. **WAF:** os limites são um ponto de partida. Clientes que dividem o mesmo IP podem ser afetados. As regras gerenciadas passam a
   bloquear com `managed_rules_count_mode = false`, depois da análise dos falsos positivos.
4. **Alertas:** as regras só recebem eventos da região em que foram criadas, e logins podem chegar por outra. Faça um login controlado,
   confira a região e o formato do evento do `BreakGlass` e confirme a entrega dos cinco alertas ao plantão.
5. **Auditoria:** o Object Lock usa GOVERNANCE. Bloqueie `s3:BypassGovernanceRetention` com SCP. Se GuardDuty, Security Hub ou Config já
   existirem na conta, importe-os. A trilha da organização, em conta separada, ainda não tem código.
6. **Primeiro plan da plataforma:** a role `AWSServiceRoleForAutoScaling` precisa existir. Deixe `alb_arns` vazio até o controlador do
   Kubernetes criar os ALBs. **Até lá, eles ficam sem WAF e não podem receber tráfego público.** A API do EKS é privada e exige VPN.
7. **Segredos:** nascem sem valor. O valor entra por um processo controlado, e a primeira rotação é iniciada depois.

RDS, MongoDB, SQS e SNS da aplicação ainda não têm módulos. Os custos estão em
[docs/architecture/AWS.md](../../docs/architecture/AWS.md#custos).
