# Runbook: API indisponível

## Quando usar

Os alertas `APIForaDoAr`, `ReplicasAbaixoEsperado` e `HikariPoolSaturado` apontam para este runbook.
Use também quando houver suspeita de indisponibilidade ou falha na coleta de métricas da API de pagamentos.

**Nota:** nenhum procedimento foi executado ou testado em cluster.

## Impacto

- **API fora do ar:** pode impedir pagamentos e consultas. Nenhum alvo respondendo ao Prometheus não prova, sozinho, falha da API.
- **Réplicas abaixo do esperado:** há menos réplicas disponíveis que o especificado, mas a API pode continuar atendendo.
- **Pool saturado:** conexões ativas acima de 90% do máximo por 5 minutos podem acompanhar falhas ou lentidão no acesso ao banco.
- **Falha de métricas:** reduz a visibilidade. Diferencie falha de coleta de indisponibilidade antes de decidir a recuperação.

## Primeiros 5 minutos

1. Identifique ambiente, alerta, horário e impacto observado. No laboratório, o namespace é `paynorte-dev`.
2. **Contenha o dano antes da investigação completa**, pelo fluxo aprovado. Preserve as trilhas existentes sem atrasar a contenção.
3. Acione o responsável pelo serviço e a plataforma se houver indisponibilidade ou necessidade de mudança.
4. Confira pods, deployment e eventos com os comandos abaixo. Registre o digest e mudanças recentes.
5. Não aumente limites, crie exceções, silencie alertas ou desligue controles para deixar o painel verde.

O Alertmanager entrega os alertas de pagamentos ao destino `plantao-pagamentos`. Enquanto `APIForaDoAr` estiver ativo, ele
cala os alertas de erro, latência e pool do mesmo namespace, que são consequência da queda.

## Diagnóstico

Nos comandos, ajuste `NAMESPACE` para o ambiente afetado. Desenvolvedores só observam; mudanças passam por PR.

```bash
NAMESPACE=paynorte-dev
kubectl get pods --namespace "$NAMESPACE" --selector app.kubernetes.io/name=payments-api -o wide
kubectl get deployments payments-api --namespace "$NAMESPACE"
kubectl get replicasets --namespace "$NAMESPACE" --selector app.kubernetes.io/name=payments-api
kubectl get services --namespace "$NAMESPACE"
kubectl get events --namespace "$NAMESPACE" --sort-by=.metadata.creationTimestamp
kubectl describe deployment payments-api --namespace "$NAMESPACE"
kubectl describe pods --namespace "$NAMESPACE" --selector app.kubernetes.io/name=payments-api
```

Procure falhas de probes, término por falta de memória, reinícios e eventos que expliquem réplicas indisponíveis.
A base pede duas réplicas; compare o estado disponível com o especificado no ambiente.

Consulte no Prometheus, trocando o namespace quando necessário:

```promql
up{job="payments-api",namespace="paynorte-dev"}
```

`up=0` indica falha de coleta daquele alvo; ausência de série exige investigar a descoberta dos alvos.
`APIForaDoAr` dispara após 2 minutos sem alvo saudável no job, sem separar ambientes na expressão.
Confira pods e eventos: não conclua que pagamentos estão parados apenas pela coleta.

```promql
kube_deployment_status_replicas_available{namespace="paynorte-dev",deployment="payments-api"}
<
kube_deployment_spec_replicas{namespace="paynorte-dev",deployment="payments-api"}
```

`ReplicasAbaixoEsperado` exige essa condição por 5 minutos. Verifique quais pods não estão disponíveis e por quê.

```promql
hikaricp_connections_active{application="payments-api",namespace="paynorte-dev"}
/
hikaricp_connections_max{application="payments-api",namespace="paynorte-dev"}
```

`HikariPoolSaturado` exige valor acima de `0.9` por 5 minutos. Correlacione com logs e falhas de readiness.
Em `application/src/main/resources/application.yaml`, o pool padrão é 10 e o timeout de conexão é 2.000 ms.
A readiness inclui o banco; a liveness não. Uma queda do banco não deve provocar reinícios por liveness.

```bash
kubectl logs --namespace "$NAMESPACE" --selector app.kubernetes.io/name=payments-api \
  --container payments-api --prefix=false --tail=200
```

Para um container reiniciado, substitua `POD` pelo nome obtido na listagem e consulte a execução anterior:

```bash
POD=nome-do-pod
kubectl logs --namespace "$NAMESPACE" "$POD" --container payments-api --previous --tail=200
```

Salve logs somente em local restrito, nunca em `/tmp`: `customer.id` é vinculado a uma pessoa.
Não copie valores sensíveis. Os logs não contêm chave Pix nem token.

O Actuator está somente na porta 8081: `/actuator/health/liveness`, `/actuator/health/readiness` e `/actuator/prometheus`.
Só o Prometheus chega a essa porta. Não tente acessar esses endpoints na porta 8080.
Confira a configuração em `observability/prometheus/prometheus.yaml` e `kubernetes/base/payments-api/network.yaml`.
As imagens são distroless; acesso por execução no container e containers de depuração não fazem parte do procedimento.

## Contenção

- Use mudança aprovada para reduzir a exposição ou conter a carga afetada. Desenvolvedores não alteram o cluster diretamente.
- Se a imagem estiver comprometida, bloqueie novas promoções e contenha os pods afetados por mudança aprovada.
  Trate como expostas todas as credenciais acessíveis ao pod; investigue também o workflow e a cadeia de build.
- Não reinicie para tratar `OOMKilled`: os pods já reiniciam sozinhos. Siga `docs/runbooks/oomkilled.md`.
- Em falha de zona, Kubernetes e node group recriam a carga. A ação humana segue o procedimento registrado da plataforma.
- Não apague pods manualmente nem aumente o pool ou limites sem medição e revisão.

## Recuperação

Corrija a causa por PR. Falha de coleta requer corrigir a coleta; não exige, por si só, trocar a aplicação.
Ajustes de memória, limites ou pool precisam de medição. Reiniciar não corrige a causa de falta de memória.

Para voltar à versão anterior, siga `docs/runbooks/rollback.md`. Se o esquema do banco não for compatível
com a versão anterior, não volte: corrija para frente.

Reconstrução de cluster também exige plan do Terraform salvo e revisado por outra pessoa, com aprovação por recurso excluído.

## Como confirmar que resolveu

- As rotas afetadas voltaram a atender: pagamentos e consultas, conforme o impacto observado.
- As réplicas disponíveis correspondem ao especificado; os pods não apresentam novas falhas de probes.
- Cada alvo esperado voltou a ter `up=1`; resolver somente a coleta não comprova recuperação dos pagamentos.
- A utilização do pool deixou de permanecer acima de 90%, quando essa era a causa.
- O digest aprovado corresponde ao ambiente, e não há novos sinais da falha nos logs e eventos.

## Evidências a guardar

Linha do tempo, impacto, consultas PromQL, estado dos pods, eventos, logs restritos, digests, PRs e aprovações.
Guarde também a decisão de contenção, relatórios da varredura, verificação de assinatura e confirmação da recuperação.

## Quem acionar (papéis)

- Responsável pelo serviço e plataforma para diagnóstico, contenção e recuperação.
- Engenharia de segurança se houver suspeita de exploração, imagem comprometida ou exposição de credenciais.
- Coordenador do incidente quando houver incidente; jurídico e compliance se houver sinal de exploração.

## Depois do incidente

Registre a causa, diferencie falha da aplicação de falha de observabilidade e revise probes, capacidade e mudanças recentes.
Defina ações com responsável, prazo e teste. Revise também a configuração ainda pendente do envio de alertas ao plantão.
