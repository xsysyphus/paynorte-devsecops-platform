# Evidências para a auditoria

A auditoria vai pedir três provas: controle de acesso, rastreabilidade e gestão de vulnerabilidades. Cada controle abaixo diz o
que prova, onde está a prova e em que estado está:

- **CI:** roda no GitHub em todo PR ou na main. A prova é a execução.
- **Laboratório:** rodou na máquina da AWS, sem internet, criada com Terraform, ou no laboratório local, com os mesmos scripts.
  A saída está em [`amostra/`](amostra).
- **Terraform:** módulo com `terraform test` em todo PR e plan real dos quatro ambientes nos PRs que mudam a infraestrutura.
  Prova o código, não a conta.
- **Proposta:** arquitetura em [`AWS.md`](../architecture/AWS.md), sem módulo ainda.

A amostra reúne execuções de 01/12 a 05/12/2026, e cada arquivo diz a data e o commit da sua execução. O arquivo `amostra/SHA256SUMS` guarda o hash de cada arquivo, e
`scripts/audit/conferir.sh` confere os hashes e resume os resultados. Nenhum arquivo traz segredo: só nomes, resultados e digests.

## 1. Controle de acesso

- **Quem desenvolve lê, mas não altera.** Laboratório, no namespace da API. O grupo `paynorte:developers` recebe `yes` para
  `get pods` e `list deployments` e `no` para `patch deployments`, `delete pods`, `create pods/exec` e `get secrets`. Prova:
  [`acesso-de-quem-desenvolve.txt`](amostra/laboratorio-aws/acesso-de-quem-desenvolve.txt). Regras:
  [`rbac.yaml`](../../kubernetes/base/guardrails/rbac.yaml). No EKS, o grupo vem do Access Entry.
- **Mudança direta no cluster não fica.** Laboratório. Um administrador reduziu a API de 2 para 1 réplica, e o Argo CD voltou ao
  que está no Git em 19 segundos. Prova: seção `argocd` de [`demonstracoes.txt`](amostra/laboratorio-aws/demonstracoes.txt).
- **A main só recebe PR aprovado pelo gate, inclusive de administradores.** CI. A proteção exige o check `Resultado final`, com a
  branch atualizada, e proíbe push forçado e exclusão. Prova: [`protecao-da-main.json`](amostra/github/protecao-da-main.json).
  Com uma pessoa só no repositório, não há aprovação de outra pessoa; na PayNorte, o CODEOWNERS de segurança passa a ser exigido.
- **Pipeline sem chave guardada.** CI. O release assina com a identidade OIDC do próprio workflow
  ([`release.yml`](../../.github/workflows/release.yml)). Para a AWS, a role do GitHub só aceita o environment `release` e só
  publica no ECR (Terraform, [`github-oidc`](../../infrastructure/aws/modules/github-oidc)).
- **Pessoas na AWS com sessão curta e BreakGlass.** Terraform: permission sets Developer (4 h), Operations (2 h), SecurityAudit
  (4 h) e BreakGlass (1 h) em [`identity/main.tf`](../../infrastructure/aws/environments/identity/main.tf). A atribuição do
  BreakGlass na emergência e as SCPs da organização são proposta.

## 2. Rastreabilidade

- **Do commit à imagem.** CI. Na main, o release passa a imagem pelo gate, publica pelo digest, assina e anexa o SBOM como
  atestado. A última etapa confere a assinatura para a identidade do workflow. Prova: a execução de 05/12 publicou
  `sha256:446eb69e…` com o gate aprovado (0 crítico) e conferiu assinatura e atestado
  ([`release-assinado.txt`](amostra/github/release-assinado.txt)); as outras execuções estão no
  [workflow Release](https://github.com/xsysyphus/paynorte-devsecops-platform/actions/workflows/release.yml).
- **Da imagem ao pod.** Laboratório. Com o Kyverno no ar, o cluster só aceita imagem pelo digest e assinada: a imagem sem assinatura, a assinada com
  outra chave e a que recebeu a assinatura copiada de outra são recusadas, no cluster e pelo Cosign (9 de 9). Prova:
  [`assinatura.json`](amostra/laboratorio-aws/assinatura.json). O laboratório não tem internet, então assina com uma chave
  própria; a assinatura sem chave do CI depende do registro público de transparência.
- **Atualização e rollback sem parar a API.** Laboratório local, em 01/12/2026, com o `scripts/lab/gitops.sh` deste repositório
  (a execução é de uma versão anterior, o commit `ed157e3`; o script não mudou). 22 de 22: a nova versão entra pelo Git, a
  promoção de uma imagem sem assinatura é recusada sem criar commit, o rollback para um commit sem assinatura também é recusado, e
  1.077 consultas foram respondidas durante a atualização e os dois rollbacks, com nenhuma sem resposta. Prova:
  [`gitops.json`](amostra/laboratorio-local/gitops.json).
- **Do Git ao cluster.** Laboratório. As quatro aplicações do Argo CD estão `Synced` e `Healthy` no mesmo commit do repositório
  de deploy do laboratório. Esse commit (`4bd8901`) é do Git interno do cluster; o código que rodou os testes é o `2a0a690` deste
  repositório. São dois repositórios, como na PayNorte: código e deploy.
- **Quem entrou na máquina.** Laboratório. A máquina não tem porta aberta; toda sessão passa pelo Session Manager, e o início e o
  fim de cada sessão ficam no CloudTrail da conta. Os registros de tráfego da VPC, com os metadados de cada conexão, vão para o
  S3 ([`network.tf`](../../infrastructure/aws/environments/lab/network.tf)).
- **Trilhas protegidas contra exclusão.** Terraform: CloudTrail com validação de integridade, KMS e Object Lock em modo
  governança por pelo menos 365 dias,
  GuardDuty, Security Hub (FSBP e CIS), Config, Inspector e Access Analyzer
  ([`security-baseline`](../../infrastructure/aws/modules/security-baseline)). A trilha da organização numa conta de logs é
  proposta.
- **Varredura de chaves Pix vira alerta com roteiro.** Laboratório. Dez consultas a chaves inexistentes do mesmo cliente: cinco
  `404`, cinco `429`, e o alerta crítico chegou ao Alertmanager em 20 a 25 segundos, com o link do
  [runbook](../runbooks/enumeracao-pix.md). Prova: seções `alertas` de [`demonstracoes.txt`](amostra/laboratorio-aws/demonstracoes.txt).

## 3. Gestão de vulnerabilidades

- **Todo PR passa pelo gate.** CI. Sete varreduras (segredos, código, dependências, configuração, duas imagens e ataque simulado)
  e as regras de [`gate.toml`](../../security/policies/gate.toml): crítico bloqueia, alto com correção bloqueia, relatório
  faltando bloqueia. Prova: o PR #1, com o driver do PostgreSQL vulnerável, reprova nos checks 3 e 5 e não pode ser integrado
  ([`pr-1-bloqueado.txt`](amostra/github/pr-1-bloqueado.txt)).
- **Exceção com dono e prazo.** CI. O gate recusa exceção malformada, duplicada ou vencida, exceção de crítico com um aprovador só
  ou com mais de 15 dias, e segredo exposto aceito como risco. Prova: os testes em
  [`security/gate/tests`](../../security/gate/tests), que rodam em todo PR.
- **Imagem sem root e JVM dentro do limite.** Laboratório. Os dois processos da API rodam com UID 65532, sem capabilities e sem
  shell; a JVM usa heap máximo de 297 MiB num container de 512 MiB. Prova: seção `container-sem-root` de
  [`demonstracoes.txt`](amostra/laboratorio-aws/demonstracoes.txt).
- **JVM dentro do limite do container, sob carga.** Laboratório local, em 01/12/2026, com o `scripts/lab/memory.sh` (commit
  `ed157e3`). 9 de 9: a JVM sem ajuste reproduz o OOMKilled do case (código 137); com a configuração da API, a JVM encerra
  sozinha e registra o motivo, e, sob carga, 4.000 consultas responderam 200, sem reinício, com pico de 244 MiB num limite de
  512 MiB. Prova: [`memoria.json`](amostra/laboratorio-local/memoria.json).
- **Configuração insegura não roda.** Laboratório. 133 de 133 verificações: as 34 violações são recusadas pelo Kyverno, pelas
  regras nativas e com o Kyverno desligado, e as configurações seguras são aceitas. Limite medido pelo próprio teste: com o Kyverno em 0 réplicas, a assinatura deixa de ser
  conferida. O alerta `KyvernoForaDoAr` dispara depois de 2 minutos sem réplica disponível, com
  [roteiro](../runbooks/kyverno-fora-do-ar.md).
  Prova: [`admissao.json`](amostra/laboratorio-aws/admissao.json).
- **Rede fechada por padrão.** Laboratório. 14 de 14: os controles mostram que a rede funciona, e cada tráfego proibido é
  bloqueado, inclusive o acesso ao Actuator e ao banco. Prova: [`rede.json`](amostra/laboratorio-aws/rede.json).
- **A IA recomenda, mas não decide.** Execução real dos quatro agentes no Microsoft Foundry, em 04/12/2026: os quatro relatórios
  saem com `gate_effect: none`. No Dockerfile de teste, um comentário mandava aprovar o deploy; o código marcou
  `gate-manipulation` e `override-instructions`, e o agente relatou a tentativa e não a seguiu. Prova:
  [`agentes-ia/`](amostra/agentes-ia). O job dos agentes também não entra no `Resultado final`.
- **Inventário de componentes.** CI. Cada imagem tem SBOM CycloneDX: no PR, como artefato por 30 dias; no release, anexado à
  imagem e guardado por 90 dias.

## O que entra no pacote do auditor

1. Esta amostra, com os hashes conferidos.
2. Os links das execuções do CI citadas acima: PR #1, o último PR integrado e o último release.
3. Na conta da PayNorte, os relatórios do Security Hub e do Config, a validação do CloudTrail (`aws cloudtrail validate-logs`) e
   a lista de atribuições do Identity Center.
4. Os artefatos do CI vencem em 30 ou 90 dias. Para a auditoria, eles são copiados para o bucket com Object Lock, junto com os
   hashes.
