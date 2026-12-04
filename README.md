# PayNorte: case técnico DevSecOps

Solução para a **PayNorte, uma instituição de pagamento fictícia**. Todos os dados são sintéticos.

![Arquitetura proposta: pipeline e ambiente AWS](docs/diagrams/arquitetura-proposta.png)

## Onde está cada item

**Parte 1: demonstração prática**

- **Aplicação Java e Dockerfile:** [application](application)
- **Pipeline:** [CI](.github/workflows/ci.yml) e [gate de segurança](security/gate/gate.py)
- **Ataque simulado:** em cada PR, o [OWASP ZAP](security/scripts/dast.sh) ataca a API em execução, com PostgreSQL e token
  reais, e o gate decide pelo relatório
- **Falha crítica bloqueada:** [PR com o driver do PostgreSQL vulnerável](https://github.com/xsysyphus/paynorte-devsecops-platform/pull/1)
  (CVE-2024-1597, injeção de SQL)
- **Kubernetes:** [API](kubernetes/base/payments-api) e [ambiente local](kubernetes/overlays/dev)
- **Diferenciais:** [Argo CD](argocd), [Kyverno](kyverno) e segredos fora do Git
- **Observabilidade:** [Prometheus, Alertmanager e Grafana](observability), com um
  [roteiro de resposta](docs/runbooks) para cada alerta

**Parte 2: apresentação**

- [Plano de 90 dias](docs/executive/PLANO-90-DIAS.md) e [diagrama](docs/diagrams/arquitetura-proposta.png). Os slides vão por
  e-mail.
- **Proposta AWS em Terraform,** testada com AWS simulada e **nunca aplicada** ([explicação](docs/architecture/AWS.md)):
  - **Identidade e acesso:** [perfis por função e BreakGlass](infrastructure/aws/environments/identity/main.tf),
    [regras dos perfis](infrastructure/aws/modules/identity-center) e [GitHub sem chave](infrastructure/aws/modules/github-oidc)
  - **API Pix:** [WAF, logs e alarme](infrastructure/aws/modules/waf) e o
    [limite por cliente na aplicação](application/src/main/java/br/com/paynorte/payments/service/PixLookupService.java)
  - **Evidências para a auditoria:** [CloudTrail, Object Lock, detecção e alertas](infrastructure/aws/modules/security-baseline) e
    [imagens imutáveis com varredura](infrastructure/aws/modules/ecr)
  - **Plano de 90 dias:** fases, riscos, dependências e correções Java sem parar as entregas, no [plano](docs/executive/PLANO-90-DIAS.md)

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

- O laboratório é um cluster Kind de um nó, no computador ou na máquina da AWS, e usa poucos dados. Ele não garante o mesmo
  resultado em produção. A arquitetura AWS de produção é uma proposta e não foi aplicada.
- `security/fixtures` e o PR #1 são **inseguros de propósito**. Não use esses exemplos em produção nem integre o PR.
- Este trabalho não declara conformidade. A parte regulatória precisa ser validada pelo jurídico e pelo compliance.
- Agentes de IA ajudaram no desenvolvimento. O resultado foi revisado e testado.

Licença: [MIT](LICENSE)
