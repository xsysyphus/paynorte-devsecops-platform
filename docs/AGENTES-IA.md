# Agentes de IA (extra)

Estes agentes ajudam a analisar informações de segurança, mas **não decidem nem executam nada**. O pipeline, a API e o
deploy não dependem deles.

## O que cada agente faz

- **Vulnerabilidades:** sugere prioridades e correções a partir do relatório do Trivy.
- **Arquitetura:** aponta riscos em Dockerfile, Kubernetes e Terraform.
- **Incidentes:** procura sinais de ataque nos eventos.
- **Auditoria:** compara controles com evidências e mostra o que falta.

## Limites de segurança

- **Nunca ignoram uma vulnerabilidade para liberar o deploy.** O efeito no gate é sempre `none`, e o gate não lê as respostas.
  Testes em `ai-security-intelligence/tests/test_never_waives_vulnerability.py` conferem essa regra.
- **Não têm ferramentas.** Eles não acessam o cluster, o Git, a AWS nem a internet.
- **Precisam citar evidências reais.** O serviço numera as informações recebidas. Se o agente citar uma que não existe, a resposta
  inteira é recusada. Dados como a CVE e a severidade vêm do relatório original.
- **Não reduzem a prioridade abaixo do mínimo.** Uma falha crítica fica, no mínimo, em P1, e uma alta, em P2.
- **Uma pessoa revisa.** Quem pede uma análise não pode revisá-la, e uma conta de serviço não pode ser revisora.
- **Tudo fica registrado.** A trilha usa hashes encadeados e permite detectar alterações.

Uma citação válida não garante uma conclusão correta, por isso a revisão humana continua necessária. Dados reais só podem ser usados
depois de uma avaliação de privacidade, segurança e contrato.

## Como funciona

O serviço em `ai-security-intelligence` usa Python e FastAPI. Os quatro agentes ficam no Microsoft Foundry. O acesso usa o Entra ID, sem
chave de API, e cada chamada usa uma versão fixa do agente. Se a definição no código mudar sem ser publicada, o serviço não inicia.

## Comentário nos PRs

Em cada PR, o CI chama `.github/workflows/agentes-ia.yml` depois das varreduras. O workflow:

1. Lê os relatórios do CI e separa, sem repetição, o que o gate bloqueou e as falhas críticas. O resto continua como aviso nos checks.
2. Manda esses achados ao agente de vulnerabilidades. Se o PR mudar Docker, Kubernetes, Argo CD, Kyverno, workflow ou Terraform, manda
   também os arquivos alterados ao agente de arquitetura.
3. Publica no PR um comentário com as recomendações, a decisão do gate e o consumo de tokens.

O comentário **não muda a decisão**. O job fica fora do "Resultado final", e uma falha dos agentes vira aviso. Em PR de fork, ele não roda.
Relatórios e arquivos do PR são tratados como dados não confiáveis, e o texto do modelo não cria link, HTML nem menção.

O GitHub entra no Azure **sem senha** (OIDC). Uma identidade gerenciada só aceita tokens deste repositório, vindos de PRs e da `main`.
Ela tem um papel próprio, válido só no projeto dos agentes, com quatro permissões: ler e alterar agentes e ler e criar respostas. O
Foundry exige a permissão de alterar agentes para executar um agente publicado (`agents/write`, confirmado por um erro 403 no CI). O papel
não permite apagar, publicar, ligar ou desligar agentes. Os segredos `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` e `FOUNDRY_ENDPOINT` guardam só
identificadores. Sem eles, o comentário avisa que os agentes não foram chamados.

Cada tela mostra o resultado: o nome de cada etapa do job, os avisos da execução, o check neutro "Agentes de IA: recomendação (não
decide)" e o comentário. Se um agente falhar, todas mostram o motivo, como o código HTTP e a permissão que faltou.

Para comentar num PR que já passou pelo CI, sem executar o CI de novo:

```bash
gh workflow run agentes-ia.yml -f pr=1
```

No CI, cada agente tem no máximo duas tentativas e 8 mil tokens de resposta. O comentário mostra o consumo de tokens de cada análise.

## Como executar

É preciso ter acesso ao projeto do Foundry em que os agentes estão publicados. **As chamadas consomem tokens e podem gerar custo.**

```bash
az login
export FOUNDRY_ENDPOINT=https://<recurso>.services.ai.azure.com/api/projects/<projeto>
scripts/demo/agentes.sh
```

O script usa dados sintéticos e grava as respostas reais em `evidence/ai`, fora do Git. **Não existe resposta simulada:** se o Foundry
falhar, a execução termina com erro.

Os agentes deste projeto estão na versão 3. Para usar outro projeto do Foundry, apague
`ai-security-intelligence/paynorte_ai/agents/agents.lock.json` e publique as definições:

```bash
cd ai-security-intelligence
uv run --frozen python -m paynorte_ai.provision --endpoint "$FOUNDRY_ENDPOINT"
```
