# Runbook: OOMKilled

## Quando usar

O container `payments-api` foi terminado por falta de memória, a JVM encerrou com `OutOfMemoryError` ou estes alertas dispararam:

- `OOMKilled`: última terminação por OOMKilled e aumento de reinícios nos últimos 10 minutos, sem espera adicional.
- `MemoriaContainerAlta`: memória do container acima de 85% do limite por 5 minutos.
- `CPUThrottlingAlto`: mais de 25% dos períodos de CPU com throttling por 5 minutos.

As regras estão em `observability/prometheus/rules/platform.yaml`. O Alertmanager entrega os alertas ao destino
`plantao-plataforma`, e o painel Plataforma Kubernetes do Grafana mostra memória, CPU e reinícios.

Nota: o `scripts/lab/memory.sh` reproduziu as duas situações no laboratório, com limite de 512 MiB:

- **Código 137, com `OOMKilled`:** o kernel encerrou uma JVM que podia usar até 1 GiB de heap. O container passou do limite de memória.
- **Código 3, com `OutOfMemoryError`:** com as opções da API e o mesmo excesso, a JVM encerrou sozinha e registrou o motivo. Isso evita o
  `OOMKilled`, mas **não corrige um vazamento nem uma carga maior que o previsto**.

Este procedimento ainda não foi ensaiado com a equipe.

## Impacto

O encerramento reduz as réplicas disponíveis e pode afetar os pagamentos. Reiniciar não corrige a causa: os pods já reiniciam sozinhos.
A readiness consulta o banco; a liveness não. Uma falha no banco não deve provocar reinícios pela liveness.

## Primeiros 5 minutos

1. **Contenha o dano antes da investigação completa.** Acione plataforma e o responsável pelo serviço para a mudança aprovada.
2. Preserve eventos, estado de terminação e logs existentes, inclusive da execução anterior, sem atrasar a contenção.
3. Anote namespace, pod, container, horários, reinícios e digest em uso. Não copie valores sensíveis.
4. Não aumente limites, silencie alertas ou desligue controles apenas para deixar o painel verde.
5. Use somente leitura no cluster. Desenvolvedores não fazem alterações; toda mudança passa por PR.

## Diagnóstico

Os comandos abaixo usam `paynorte-dev`, o ambiente do laboratório. Em outro ambiente, troque o namespace.

```bash
kubectl get pods --namespace paynorte-dev --selector app.kubernetes.io/name=payments-api -o wide
kubectl describe pods --namespace paynorte-dev --selector app.kubernetes.io/name=payments-api
kubectl get deployments,replicasets --namespace paynorte-dev --selector app.kubernetes.io/name=payments-api
kubectl get events --namespace paynorte-dev --sort-by=.metadata.creationTimestamp
kubectl logs --namespace paynorte-dev --selector app.kubernetes.io/name=payments-api \
  --container payments-api --prefix=false --tail=200
```

Para a execução anterior, escolha um pod retornado acima e substitua `NOME_DO_POD`:

```bash
kubectl logs --namespace paynorte-dev NOME_DO_POD --container payments-api --previous --prefix=false --tail=200
```

Diferencie os dois casos pelo estado de terminação e pelos logs:

- **OOMKilled:** o container foi terminado por falta de memória. Confira o motivo, o aumento de reinícios e as medições antes de
  atribuir a causa ao limite de memória do container.
- **OutOfMemoryError:** a JVM encontra falta de memória e encerra por `ExitOnOutOfMemoryError`.
  Esse encerramento não é, por si só, evidência de OOMKilled.
- Ausência de `OutOfMemoryError` nos logs não descarta uma terminação por OOMKilled.

Consulte no Prometheus a condição usada pelo alerta, restrita ao container:

```promql
(kube_pod_container_status_last_terminated_reason{
  namespace="paynorte-dev",container="payments-api",reason="OOMKilled"
} == 1)
and on(namespace,pod,container)
increase(kube_pod_container_status_restarts_total{
  namespace="paynorte-dev",container="payments-api"
}[10m]) > 0
```

Compare memória com o limite e verifique throttling de CPU:

```promql
container_memory_working_set_bytes{namespace="paynorte-dev",container="payments-api"}
/ on(namespace,pod,container)
kube_pod_container_resource_limits{
  namespace="paynorte-dev",container="payments-api",resource="memory",unit="bytes"
}
```

```promql
rate(container_cpu_cfs_throttled_periods_total{namespace="paynorte-dev",container="payments-api"}[5m])
/
rate(container_cpu_cfs_periods_total{namespace="paynorte-dev",container="payments-api"}[5m])
```

Em `kubernetes/base/payments-api/deployment.yaml`, pedido e limite são `512Mi`; CPU pedida é `250m` e o limite é `1`.
Em `application/Dockerfile`, `MaxRAMPercentage` é 60% e `InitialRAMPercentage` é 30%.
Para o limite-base de 512 MiB, **307,2 MiB é a estimativa nominal do heap máximo**, não uma medição do heap efetivo.
Confira o limite aplicado e o heap efetivo antes de concluir.
Os 40% restantes, nominalmente 204,8 MiB, não são uma reserva garantida nem uma medição de uso:
também precisam acomodar memória fora do heap.
Metaspace, código compilado, pilhas e memória direta contam no limite do container. Os tetos configurados são
128 MiB de metaspace, 48 MiB de cache de código e 32 MiB de memória direta; não representam consumo medido.
Não some esses tetos como se fossem uso real. O limite do container inclui mais que o heap.
A imagem usa SerialGC e não gera heap dump, pois ele teria dados de clientes.

As imagens são distroless, sem shell ou utilitários de diagnóstico. Não há acesso por exec nem containers de depuração.
O Actuator existe somente na porta 8081 e só o Prometheus chega a ele; não tente consultá-lo diretamente.

## Contenção

Peça à plataforma uma mudança aprovada que reduza o impacto, com responsável, registro e forma de desfazer.
Não apague pods nem force reinícios. Se houver pods presos em uma zona com falha, Kubernetes e node group recriam a carga;
a ação humana segue o procedimento da plataforma e fica registrada.
Não aumente heap ou limite sem medição. Um heap maior pode reduzir o espaço disponível para memória nativa.

## Recuperação

Corrija a causa por PR, apoiado nas medições. Revise a configuração da JVM e os recursos juntos, não apenas o heap.
Para voltar à versão anterior, siga `docs/runbooks/rollback.md`. Se o esquema do banco não for compatível
com a versão anterior, não volte: corrija para frente.
Não trate uma reinicialização sem novos erros imediatos como correção comprovada.

## Como confirmar que resolveu

Confirme réplicas disponíveis, ausência de novos OOMKilled ou OutOfMemoryError e evolução da memória sob a carga observada.
Reavalie memória e throttling pelas consultas acima. Confira o digest aplicado e registre as condições da medição.
Não considere resolvido apenas porque o alerta deixou de disparar.

## Evidências a guardar

Estado de terminação, eventos, logs atuais e anteriores, consultas e resultados, horários, digests, PR e aprovações.
Salve logs em local restrito, nunca em `/tmp`: `customer.id` é dado vinculado a uma pessoa. Não copie valores sensíveis.

## Quem acionar (papéis)

Responsável pelo serviço e plataforma; coordenador do incidente quando houver impacto nos pagamentos.

## Depois do incidente

Registre a causa, as medições e a correção. Acrescente testes para a regressão identificada e revise recursos e configuração da JVM.
Registre a configuração pendente de envio dos alertas ao plantão, sem presumir que as regras já notificam alguém.
