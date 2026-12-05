# PayNorte: case técnico DevSecOps

Solução para a **PayNorte, uma instituição de pagamento fictícia**. Todos os dados são sintéticos.

![Pipeline: do pull request ao cluster](docs/diagrams/pipeline.png)

## O que está provado

- **Falha crítica barrada no PR.** O [PR #1](https://github.com/xsysyphus/paynorte-devsecops-platform/pull/1) fixa um driver do
  PostgreSQL com injeção de SQL (CVE-2024-1597, crítica). As dependências e a imagem reprovam, e a main não aceita o PR, nem de
  administrador.
- **Imagem assinada na main.** O [release](https://github.com/xsysyphus/paynorte-devsecops-platform/actions/workflows/release.yml)
  passa a imagem pelo gate, publica no GHCR pelo digest, assina sem chave guardada e anexa o SBOM. A última etapa confere a
  assinatura.
- **Laboratório numa máquina da AWS sem internet**, criada com Terraform e acessada só pelo Session Manager:
  [133 de 133](docs/auditoria/amostra/laboratorio-aws/admissao.json) verificações de admissão, com 34 violações recusadas
  inclusive com o Kyverno desligado; [9 de 9](docs/auditoria/amostra/laboratorio-aws/assinatura.json) testes de assinatura;
  [14 de 14](docs/auditoria/amostra/laboratorio-aws/rede.json) testes de rede; quem desenvolve lê, mas não altera, não abre
  shell e não lê segredos; o Argo CD desfaz mudança direta em 19 segundos; e uma varredura de chaves Pix vira alerta em menos
  de 30 segundos.
- **Correção sem parar a API e JVM dentro do limite**, no laboratório local:
  [1.077 consultas respondidas e nenhuma perdida](docs/auditoria/amostra/laboratorio-local/gitops.json) durante atualização e
  rollbacks, e a [JVM sem ajuste reproduzindo o OOMKilled](docs/auditoria/amostra/laboratorio-local/memoria.json), enquanto a da
  API aguenta 4.000 consultas com pico de 244 MiB em 512.

Cada prova, com hash e com o estado de cada controle, está em [Evidências para a auditoria](docs/auditoria/README.md).

## Onde está cada item

**Parte 1: demonstração prática**

- **Aplicação Java e Dockerfile:** [application](application)
- **Pipeline:** [CI](.github/workflows/ci.yml), [gate](security/gate/gate.py) com as [regras](security/policies/gate.toml) e
  [release assinado](.github/workflows/release.yml)
- **Ataque simulado:** em cada PR, o [OWASP ZAP](security/scripts/dast.sh) ataca a API em execução, com PostgreSQL e token reais
- **Kubernetes:** [API](kubernetes/base/payments-api), [RBAC, limites e rede fechada](kubernetes/base/guardrails) e
  [ambiente local](kubernetes/overlays/dev)
- **Diferenciais:** [Argo CD](argocd), [Kyverno](kyverno) e segredos fora do Git
- **Observabilidade:** [Prometheus, Alertmanager e Grafana](observability), com um [roteiro de resposta](docs/runbooks) para
  cada alerta

**Parte 2: apresentação**

![Ambiente AWS proposto](docs/diagrams/aws.png)

- **Plano de 90 dias:** fases, riscos, dependências e correções Java sem parar as entregas, no
  [plano](docs/executive/PLANO-90-DIAS.md). Os slides vão por e-mail.
- **Proposta AWS em Terraform,** com `terraform test` em todo PR e plan real dos quatro ambientes nos PRs que mudam a
  infraestrutura ([explicação](docs/architecture/AWS.md)):
  - **Identidade e acesso:** [perfis por função e BreakGlass](infrastructure/aws/environments/identity/main.tf),
    [regras dos perfis](infrastructure/aws/modules/identity-center) e [GitHub sem chave](infrastructure/aws/modules/github-oidc)
  - **API Pix:** [WAF, logs e alarme](infrastructure/aws/modules/waf) e o
    [limite por cliente na aplicação](application/src/main/java/br/com/paynorte/payments/service/PixLookupService.java)
  - **Evidências para a auditoria:** [a amostra e o mapa dos controles](docs/auditoria/README.md),
    [CloudTrail, Object Lock e detecção](infrastructure/aws/modules/security-baseline) e
    [imagens imutáveis com varredura](infrastructure/aws/modules/ecr)
- **Bitbucket:** o gate é um script e um arquivo de regras. O [`bitbucket-pipelines.yml`](bitbucket-pipelines.yml) é o modelo do
  mesmo gate no Bitbucket Pipelines da PayNorte; aqui, ele roda no GitHub Actions.

## Como executar

Requisitos: Linux x86_64, Docker com buildx, Git, curl, OpenSSL, jq e Python 3.11 ou mais recente. O laboratório foi testado com 8 GiB de
RAM. As outras ferramentas ficam em `.tools/`, com o hash conferido. Rode os comandos na raiz do repositório.

```bash
scripts/install-tools.sh
scripts/lab/cluster.sh up
scripts/lab/kyverno.sh
scripts/lab/argocd.sh install

scripts/demo/gate-bloqueia.sh       # 1. bloqueia uma falha crítica
scripts/demo/container-sem-root.sh  # 2. mostra a imagem sem root
scripts/demo/kubernetes.sh          # 3. mostra a API no Kubernetes
scripts/demo/argocd.sh              # 4. desfaz uma mudança direta
scripts/demo/alertas.sh             # 5. transforma uma varredura de chaves Pix em alerta
```

Depois de reiniciar o computador, use `scripts/lab/cluster.sh start`. Para executar os testes do código, use `scripts/verify.sh`.

O mesmo laboratório também roda numa máquina da AWS sem internet e sem porta aberta, criada com Terraform e acessada só pelo
Session Manager. As demonstrações 2 a 5 rodam lá; a 1 precisa de internet. Veja o
[laboratório na AWS](infrastructure/aws/environments/lab/README.md).

O Maven Central pode recusar o acesso de algumas máquinas do GitHub (erro `429`). Nesse caso, **o CI reprova** em vez de usar um relatório
incompleto, e os jobs com falha podem ser executados de novo. Em uma empresa, use um repositório interno de bibliotecas.

## Extra: agentes de IA

Quatro agentes recomendam correções, mas **nunca ignoram uma vulnerabilidade para liberar o deploy**. O pipeline não depende deles. Em
cada PR, eles comentam o que o gate bloqueou e sugerem a correção. Veja [como funcionam](docs/AGENTES-IA.md).

## Limites

- O laboratório é um cluster Kind de um nó, no computador ou na máquina da AWS, e usa poucos dados.
- `security/fixtures` e o PR #1 são **inseguros de propósito**. Não use esses exemplos nem integre o PR.
- Este trabalho não declara conformidade. A parte regulatória precisa ser validada pelo jurídico e pelo compliance.
- Agentes de IA ajudaram no desenvolvimento. O resultado foi revisado e testado.

Licença: [MIT](LICENSE)
