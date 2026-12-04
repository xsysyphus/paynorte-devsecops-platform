# Observabilidade

Prometheus, Alertmanager e Grafana no namespace `observability`, instalados pelo Argo CD (aplicação `observability`, projeto
`paynorte-observability`). As imagens são fixadas por digest, e todos os pods rodam sem root, com disco somente leitura e com
regras de rede que só liberam o necessário.

## O que cada parte faz

- **Prometheus 3.16:** lê as métricas das duas réplicas da API na porta de gerenciamento (8081), as do kube-state-metrics e as do
  kubelet. Avalia as regras de alerta a cada 15 segundos.
- **Alertmanager 0.35:** agrupa os alertas e entrega cada um ao time dono. Com a API fora do ar, cala os alertas de erro, latência
  e pool de conexões, que são consequência da queda.
- **Grafana 13.3:** quatro painéis e a lista de alertas ativos, lida do Alertmanager. A senha do administrador é criada pelo
  `scripts/lab/argocd.sh install`, fica em `lab-secrets/grafana-admin-password` e nunca passa pelo Git.
- **kube-state-metrics 2.20:** réplicas, reinícios e motivo do último encerramento de cada container.

## Painéis

- **Visão Executiva:** a plataforma está saudável? Volume, erro, latência p95, réplicas, pagamentos e consultas Pix.
- **API de Pagamentos:** a API está respondendo bem? Requisições por endpoint, erros 5xx, latência, pool de conexões e JVM.
- **Segurança Pix:** há varredura de chaves? Consultas por resultado, chaves não encontradas, bloqueios e falhas de autenticação.
- **Plataforma Kubernetes:** os containers têm recursos suficientes? CPU, memória, throttling, reinícios e réplicas.

## Alertas, destinos e roteiros

Cada alerta tem um roteiro de resposta em `docs/runbooks`, com o link no próprio alerta.

- **Time de segurança (destino `seguranca`):** `VarreduraPixBloqueada`, `EnumeracaoPix` e `TaxaBloqueioElevada`
  ([enumeração Pix](../docs/runbooks/enumeracao-pix.md)); `FalhasAutenticacaoInvalid`, `FalhasAutenticacaoForbidden` e
  `FalhasAutenticacaoMissing` ([falhas de autenticação](../docs/runbooks/falhas-autenticacao.md)).
- **Time de pagamentos (destino `plantao-pagamentos`):** `APIForaDoAr` e `HikariPoolSaturado`
  ([API indisponível](../docs/runbooks/api-indisponivel.md)); `Erro5xxElevado`, `LatenciaP95Alta`, `SLOBurnRateCritico` e
  `SLOBurnRateAviso` ([latência e erros](../docs/runbooks/latencia-erros.md)).
- **Time de plataforma (destino `plantao-plataforma`):** `ReplicasAbaixoEsperado`
  ([API indisponível](../docs/runbooks/api-indisponivel.md)); `OOMKilled`, `MemoriaContainerAlta` e `CPUThrottlingAlto`
  ([falta de memória](../docs/runbooks/oomkilled.md)).

`VarreduraPixBloqueada` é o alerta mais rápido: dispara na primeira avaliação depois que a API recusa uma consulta porque o
cliente esgotou o balde antivarredura, e se apaga sozinho 5 minutos depois da última recusa. `EnumeracaoPix` soma todos os
clientes: pega a varredura espalhada por muitas contas, em que nenhuma esgota o próprio balde, pela proporção de chaves
inexistentes.

## Como testar

```bash
scripts/verify.sh observability   # sintaxe, testes das regras, rotas do Alertmanager e painéis
scripts/demo/alertas.sh           # varredura real na API do laboratório, até o alerta chegar ao Alertmanager
```

Os testes das regras usam o `promtool` e conferem cada alerta com os mesmos rótulos do cluster: cada um tem um cenário em que
dispara e outro em que fica quieto.

## Como abrir as telas

```bash
export KUBECONFIG=lab-secrets/kubeconfig
kubectl --namespace observability port-forward service/grafana 3000          # usuário admin
kubectl --namespace observability port-forward service/alertmanager 9093
kubectl --namespace observability port-forward service/prometheus 9090
```

## Limites do laboratório

- Os destinos não têm integração. Em produção, cada um ganha o PagerDuty ou o Slack, com a chave lida de um Secret montado, e a
  regra de rede do Alertmanager passa a liberar a saída para eles.
- Métricas, silêncios e histórico ficam em disco temporário: somem quando o pod é recriado. O Prometheus guarda no máximo 2 dias.
- Uma réplica de cada componente. Em produção, o Alertmanager deve rodar com três réplicas em cluster.
