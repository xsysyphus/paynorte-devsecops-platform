# Runbook: latência e erros

## Quando usar

Quando a API apresenta lentidão, respostas 5xx ou os alertas abaixo, definidos em
`observability/prometheus/rules/payments-api.yaml`:
- `Erro5xxElevado`: mais de 1% de respostas 5xx na janela de 5 minutos, sustentado por 5 minutos.
- `LatenciaP95Alta`: p95 acima de 500 ms por rota na janela de 5 minutos, sustentado por 5 minutos.
  O p95 é o tempo abaixo do qual ficam aproximadamente 95% das requisições.
- `SLOBurnRateCritico`: erro acima de 1,44% nas janelas de 5 minutos e 1 hora, sustentado por 5 minutos.
- `SLOBurnRateAviso`: erro acima de 0,6% nas janelas de 30 minutos e 6 horas, sustentado por 5 minutos.

O SLO das regras é 99,9%: a parcela tolerada de erros é 0,1%. Burn rate de 14,4 ou 6 significa consumir essa parcela
a 14,4 ou 6 vezes a taxa de referência. Não é uma medida de latência.
Todos esses alertas exigem volume mínimo de 0,1 requisição/s; o aviso de SLO usa 30 minutos, os demais usam 5 minutos.
Como sinal complementar, `CPUThrottlingAlto` indica mais de 25% dos períodos de CPU com restrição, por 5 minutos.
Ele aponta para `docs/runbooks/oomkilled.md`, não para este arquivo. Não significa uso de 25% da CPU.

## Impacto

Lentidão e erros podem prejudicar consultas e pagamentos. Separe os resultados por ambiente e rota antes de concluir a extensão.
As rotas são `POST /api/v1/payments`, `GET /api/v1/payments`, `GET /api/v1/payments/{id}` e
`POST /api/v1/pix/keys/lookup`, com a chave no corpo. Falha de coleta de métricas não comprova falha dessas rotas.

## Primeiros 5 minutos

1. Comece a contenção antes da investigação completa; preserve as trilhas existentes sem atrasá-la.
2. Registre ambiente, início percebido, alertas, rotas afetadas e digest em uso.
3. Acione o responsável pelo serviço; envolva plataforma ou banco conforme os sinais abaixo.
4. Confira réplicas, reinícios, eventos e métricas com acesso de leitura.
5. Não aumente limites, silencie alertas, crie exceções ou desligue controles para deixar o painel ou o pipeline verde.

O Alertmanager entrega os alertas ao destino `plantao-pagamentos`, e o painel API de Pagamentos do Grafana mostra erro e
latência por endpoint.
Nota: A aplicação, as políticas e o Argo CD já rodaram no laboratório local (Kind). Este procedimento ainda não foi ensaiado, e nenhum workflow foi executado no GitHub.

## Diagnóstico

Os exemplos usam `paynorte-dev`, o ambiente do laboratório. Em outro ambiente, troque o namespace.
Desenvolvedores só observam. Toda mudança passa por PR; não há execução dentro dos containers nem depuração efêmera.

```bash
kubectl get pods,deployments,replicasets,services --namespace paynorte-dev
kubectl describe deployment payments-api --namespace paynorte-dev
kubectl get events --namespace paynorte-dev
kubectl logs --namespace paynorte-dev --selector app.kubernetes.io/name=payments-api \
  --container payments-api --prefix=false --tail=200
```

Para logs de um container reiniciado, use o nome observado do pod:

```bash
kubectl logs --namespace paynorte-dev POD_OBSERVADO --container payments-api --previous --tail=200
```

O Actuator fica apenas na porta 8081: `/actuator/health/liveness`, `/actuator/health/readiness` e `/actuator/prometheus`.
Só o Prometheus chega a essa porta pela rede. Não teste o Actuator na porta 8080; consulte métricas por PromQL.
A readiness inclui banco; a liveness não. Readiness indisponível com liveness funcionando é um indício, não prova da causa.

Consulte no Prometheus a taxa de erros agregada do ambiente. Essa recording rule agrega por namespace, não por rota:

```promql
job:error_rate:ratio5m{namespace="paynorte-dev"}
```

Para identificar a taxa de 5xx por rota, calcule a razão por `uri`. Preencha séries de 5xx ausentes com zero,
usando o volume total da mesma rota:

```promql
(
  sum by (uri) (
    rate(http_server_requests_seconds_count{
      application="payments-api",namespace="paynorte-dev",status=~"5.."
    }[5m])
  )
  or on (uri)
  (
    0 * sum by (uri) (
      rate(http_server_requests_seconds_count{
        application="payments-api",namespace="paynorte-dev"
      }[5m])
    )
  )
)
/
sum by (uri) (
  rate(http_server_requests_seconds_count{
    application="payments-api",namespace="paynorte-dev"
  }[5m])
)
```

Com volume total positivo, uma rota sem série de 5xx retorna taxa zero. Sem tráfego, a razão não comprova ausência de erros:
volume zero produz divisão por zero, e ausência da série de volume deixa a rota sem resultado.
Confira o volume junto da taxa; não interprete ausência de resultado como taxa zero ou recuperação.

Consulte também o volume e o p95 por rota:

```promql
sum by (uri) (job:http_server_requests_count:rate5m{namespace="paynorte-dev"})
histogram_quantile(
  0.95,
  sum by (le, uri) (job:http_server_requests_seconds_bucket:rate5m{namespace="paynorte-dev"})
)
```

Confira também as janelas do SLO, sem tratar uma queda momentânea como recuperação:

```promql
job:error_rate:ratio30m{namespace="paynorte-dev"}
job:error_rate:ratio1h{namespace="paynorte-dev"}
job:error_rate:ratio6h{namespace="paynorte-dev"}
```

Separe as hipóteses com métricas por pod e com os logs, sem concluir causalidade apenas pela coincidência:

```promql
hikaricp_connections_active{application="payments-api",namespace="paynorte-dev"}
/
hikaricp_connections_max{application="payments-api",namespace="paynorte-dev"}
sum by (pod) (
  rate(container_cpu_usage_seconds_total{namespace="paynorte-dev",container="payments-api"}[5m])
)
rate(container_cpu_cfs_throttled_periods_total{namespace="paynorte-dev",container="payments-api"}[5m])
/
rate(container_cpu_cfs_periods_total{namespace="paynorte-dev",container="payments-api"}[5m])
```

- **Banco/pool:** utilização acima de 90% por 5 minutos dispara `HikariPoolSaturado`. O pool padrão tem 10 conexões;
  a espera por conexão é de até 2.000 ms e a validação usa 1.000 ms. Saturação não prova que o banco está lento.
- **CPU:** uso é medido em núcleos. O deployment base pede 250m e limita a 1 núcleo.
  Throttling junto de aumento de latência sustenta investigar restrição de CPU; não aumente o limite sem medição.
- **Aplicação:** compare rotas, pods, logs e início dos sintomas com a mudança de digest.
  Sem sinais de pool ou CPU, investigue a aplicação; isso não elimina outras causas.

As configurações estão em `application/src/main/resources/application.yaml` e `kubernetes/base/payments-api/deployment.yaml`.

## Contenção

Escolha uma mudança aprovada que reduza a exposição: restringir a rota afetada ou reduzir o tráfego, com responsável e reversão.
Não faça alterações diretas no cluster. Se houver `OOMKilled`, siga `docs/runbooks/oomkilled.md`:
os pods já reiniciam sozinhos; reiniciar não corrige a causa. Ajuste de memória exige PR e medição.

## Recuperação

Corrija a causa por PR, com testes e revisão. Não aumente pool ou recursos apenas para eliminar o alerta.
Para voltar à versão anterior, siga `docs/runbooks/rollback.md`. Se o esquema do banco não for compatível
com a versão anterior, não volte: corrija para frente.

## Como confirmar que resolveu

Confira digest, réplicas disponíveis, logs e comportamento das rotas afetadas.
Confirme erros e p95 abaixo dos limites com tráfego representativo, além das janelas longas do SLO.
Verifique se pool e throttling deixaram de acompanhar os sintomas. Ausência de tráfego não comprova recuperação.

## Evidências a guardar

Guarde linha do tempo, consultas e resultados por ambiente/rota/pod, digest, eventos, logs, PRs, aprovações e testes.
Salve logs em local restrito, nunca em `/tmp`: `customer.id` é vinculado a uma pessoa. Nunca copie valores sensíveis.

## Quem acionar (papéis)

Responsável pelo serviço; plataforma para recursos, réplicas e sync; responsável pelo banco para sinais de banco/pool.
Coordenador do incidente para conduzir contenção e decisões; engenharia de segurança se houver sinais de exploração.

## Depois do incidente

Registre causa confirmada e hipóteses descartadas. Defina ações com responsável, prazo e teste.
Revise regressões, consultas, dimensionamento e detecção conforme as evidências; inclua a configuração do envio ao plantão.
