# Runbook: enumeração de chaves Pix

## Quando usar
- `EnumeracaoPix`: mais de 50% de consultas `not_found`, com volume mínimo de 0,1 consulta/s, por 5 minutos.
- `TaxaBloqueioElevada`: mais de 10% de consultas `blocked`, com volume mínimo de 0,1 consulta/s, por 5 minutos.
- `VarreduraPixBloqueada`: a API recusou ao menos uma consulta nos últimos 5 minutos porque um cliente esgotou o
  balde. Dispara em segundos e se apaga sozinho 5 minutos depois da última recusa.
- Também use quando os logs indicarem baldes esgotados ou consultas distribuídas entre contas.
- As regras estão em `observability/prometheus/rules/security.yaml`. O Alertmanager entrega os três ao destino
  `seguranca`, e o painel Segurança Pix do Grafana mostra as consultas por resultado.

## Impacto
A enumeração tenta descobrir quais chaves existem. A contenção pode restringir consultas e afetar pagamentos.
Os pagamentos deste projeto são simulados: nenhum dinheiro é movimentado.

O balde antivarredura é por **cliente autenticado**, identificado pelo `sub` do token, e por família de chave:
`EMAIL_PHONE` e `DOCUMENT_EVP`. Não há identificação de dispositivo nem fingerprint.
- PF: capacidade de 100 fichas, reposição de 2 por minuto e crédito de 1 por pagamento.
- PJ: capacidade de 1.000 fichas, reposição de 20 por minuto e crédito de 2 por pagamento.
- Chave encontrada custa 1 ficha; inexistente custa 20. Cinco inexistentes consomem as 100 fichas iniciais de uma PF.
- O pagamento devolve crédito uma única vez por consulta encontrada, até 15 minutos depois dela.
- Sem consulta recente, criar um pagamento consulta a chave e consome o mesmo balde.
- Chamadas paralelas do mesmo cliente para a mesma família de chave são serializadas no banco, inclusive entre réplicas.

Um ataque distribuído entre contas usa baldes distintos. O controle por cliente não elimina esse risco.
A referência é a [API DICT 2.12.1 do Banco Central](https://www.bcb.gov.br/content/estabilidadefinanceira/pix/API-DICT.html).
Os valores precisam ser revalidados antes da produção.

## Primeiros 5 minutos
1. **Contenha o dano antes da investigação completa.** Preserve as trilhas existentes sem atrasar a contenção.
2. Acione segurança e o responsável pelo serviço; envolva plataforma se precisar restringir tráfego ou rede.
3. Registre alerta, namespace, horário, impacto e digest do ambiente.
4. Confira se os bloqueios estão ocorrendo e se a API continua disponível para consultas e pagamentos.
5. Não aumente fichas ou limites, crie exceções, silencie alertas ou desligue controles para deixar o painel verde.
6. Toda mudança passa por PR e pelo fluxo aprovado. Desenvolvedores têm apenas leitura no cluster.

No laboratório, a API bloqueia a sexta consulta a uma chave inexistente, e o alerta `VarreduraPixBloqueada` chega ao
Alertmanager em menos de 1 minuto (`scripts/demo/alertas.sh`). A contenção abaixo ainda não foi ensaiada.

## Diagnóstico
Os exemplos usam `paynorte-dev`, o ambiente do laboratório. Em outro ambiente, troque o namespace.
```bash
kubectl get pods --namespace paynorte-dev --selector app.kubernetes.io/name=payments-api
kubectl describe deployment payments-api --namespace paynorte-dev
kubectl get events --namespace paynorte-dev
kubectl logs --namespace paynorte-dev --selector app.kubernetes.io/name=payments-api \
  --container payments-api --prefix=false --tail=1000 |
  jq -R -c 'fromjson? | select(.event.action == "pix_enumeration_suspected")'
```
Para comparar resultados de consultas, selecione somente `pix_key_lookup`:
```bash
kubectl logs --namespace paynorte-dev --selector app.kubernetes.io/name=payments-api \
  --container payments-api --prefix=false --tail=1000 |
  jq -R -c 'fromjson? | select(.event.action == "pix_key_lookup")'
```
Os logs são JSON aninhado no formato ECS. Examine `event.action`, `event.outcome`, `customer.id`,
`customer.type`, `pix.key_type` e `correlation.id` quando presentes.
Para autenticação, use `event.action="authentication"`, `event.outcome` e `event.reason`; esse evento não traz cliente.
Cada bloqueio gera duas linhas: `pix_key_lookup/blocked` e `pix_enumeration_suspected/blocked`.
**Não some as duas.** Conte bloqueios usando apenas uma dessas ações.
Não há chave Pix nem token nos logs. Nunca copie valores sensíveis.
Salve logs somente em local restrito, nunca em `/tmp`: `customer.id` é dado vinculado a uma pessoa.
Se houve reinício, consulte o container anterior por pod, substituindo o nome abaixo:
```bash
kubectl logs payments-api-NOME-DO-POD --namespace paynorte-dev \
  --container payments-api --previous --prefix=false --tail=1000 |
  jq -R -c 'fromjson? | select(.event.action == "pix_enumeration_suspected")'
```
Consulte no Prometheus a proporção de inexistentes, a taxa de bloqueios e os eventos suspeitos:
```promql
sum(rate(pix_key_lookups_total{application="payments-api",namespace="paynorte-dev",outcome="not_found"}[5m]))
/
sum(rate(pix_key_lookups_total{application="payments-api",namespace="paynorte-dev"}[5m]))
```
```promql
sum(rate(pix_key_lookups_total{application="payments-api",namespace="paynorte-dev",outcome="blocked"}[5m]))
```
```promql
sum(rate(security_suspicious_events_total{application="payments-api",namespace="paynorte-dev",type="pix_enumeration"}[5m]))
```
As métricas não identificam clientes; use os logs para verificar concentração ou distribuição entre contas.
Confira impacto e disponibilidade com as regras de `observability/prometheus/rules/payments-api.yaml`.
O Actuator fica somente na porta 8081, acessível pelo Prometheus; não faça consultas diretas ao container.
Confira o commit publicado e o digest em execução como em `docs/runbooks/rollback.md`.

## Contenção
1. Com segurança, serviço e plataforma, escolha a menor restrição que reduza a exposição, por mudança aprovada.
2. Considere restringir a rota `POST /api/v1/pix/keys/lookup`, cuja chave fica no corpo, ou reduzir o tráfego.
3. Avalie também `POST /api/v1/payments`: sem consulta recente, ele consulta a chave e usa o mesmo balde.
4. Registre responsável, decisão, impacto e forma de desfazer. Não dependa apenas do bloqueio de uma conta.
5. Preserve o controle antivarredura. Não altere o cluster manualmente nem use execução ou depuração dentro de containers.

## Recuperação
1. Corrija por PR a causa identificada; confira os valores em `application/src/main/resources/application.yaml`.
2. Revise a lógica em `application/src/main/java/br/com/paynorte/payments/service/PixLookupService.java`.
3. Revise também `application/src/main/java/br/com/paynorte/payments/service/PaymentService.java`.
4. Siga revisão, assinatura e promoção do digest corrigido, sem dispensar o gate.
5. Retire restrições temporárias somente após verificar a correção.

## Como confirmar que resolveu
- Compare consultas inexistentes, bloqueios e eventos suspeitos com o período do incidente.
- Confirme que o ataque não apenas migrou para outras contas ou famílias de chave.
- Verifique que o balde continua debitando consultas e creditando pagamentos conforme a regra.
- Confira disponibilidade e erros da API; a queda de um alerta, sozinha, não comprova recuperação.
- Confirme o digest corrigido e registre a retirada segura das medidas temporárias.

## Evidências a guardar
- Linha do tempo, alertas, consultas PromQL, resultados e logs restritos, com hashes.
- Clientes envolvidos, sem chaves Pix ou tokens; não duplique a contagem das duas linhas de bloqueio.
- Digest, PRs, aprovações, decisões de contenção, impacto, testes e lacunas nas trilhas disponíveis.

## Quem acionar (papéis)
- Plantão de segurança e responsável pelo serviço para avaliar abuso, impacto e contenção.
- Plataforma para restrições de tráfego, rede ou mudanças na carga.
- Coordenador do incidente, jurídico, privacidade e compliance se houver sinal de acesso indevido.

## Depois do incidente
- Revise distribuição entre contas, eficácia dos baldes e possibilidade de uso da criação de pagamentos para consultar chaves.
- Corrija lacunas de detecção e confira se o alerta chegou ao plantão de segurança no tempo esperado.
- Registre ações com responsáveis, prazos definidos pela equipe e testes; revalide os valores antes da produção.
