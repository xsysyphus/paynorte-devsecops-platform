# Runbook: falhas de autenticação

## Quando usar

Os alertas `FalhasAutenticacaoMissing`, `FalhasAutenticacaoInvalid` ou `FalhasAutenticacaoForbidden` estão ativos,
ou há aumento de respostas 401 e 403 na API.

As regras estão em `observability/prometheus/rules/security.yaml`. Todas exigem a condição por 5 minutos:
- `FalhasAutenticacaoMissing`: mais de 0,2 falhas/s por ausência de credenciais.
- `FalhasAutenticacaoInvalid`: mais de 0,5 falhas/s por credenciais inválidas.
- `FalhasAutenticacaoForbidden`: mais de 0,1 falhas/s por acesso negado.

O Alertmanager entrega os três alertas ao destino `seguranca`. A contenção abaixo ainda não foi ensaiada no laboratório.

## Impacto

Clientes legítimos podem ficar sem acesso a pagamentos ou consultas Pix. O aumento também pode indicar tentativas indevidas.
O alerta, sozinho, não comprova ataque nem comprometimento de credencial.

- `missing`: falha classificada como ausência de credenciais, com resposta 401.
- `invalid`: credencial recusada, com resposta 401.
- `forbidden`: acesso negado, com resposta 403; confira a autorização exigida pela rota.

O corpo da resposta 401 é genérico e não explica a recusa. O log distingue `missing` de `invalid`,
mas **não informa qual validação do token falhou**.

## Primeiros 5 minutos

1. Identifique o namespace, o alerta e o início observado. No laboratório, o namespace é `paynorte-dev`.
2. Se houver sinais de abuso ou credencial comprometida, comece a contenção antes da investigação completa.
3. Preserve as trilhas existentes sem atrasar a contenção. Não copie tokens nem outros valores sensíveis.
4. Compare as três categorias nas métricas e verifique se clientes legítimos estão sendo afetados.
5. Não retire autenticação, amplie permissões ou silencie alertas só para normalizar o painel.

## Diagnóstico

### Métricas e logs

Consulte no Prometheus. O exemplo usa o laboratório; em outro ambiente, troque o namespace.

```promql
sum by (namespace, reason) (
  rate(security_auth_failures_total{application="payments-api",namespace="paynorte-dev",reason="missing"}[5m])
)
sum by (namespace, reason) (
  rate(security_auth_failures_total{application="payments-api",namespace="paynorte-dev",reason="invalid"}[5m])
)
sum by (namespace, reason) (
  rate(security_auth_failures_total{application="payments-api",namespace="paynorte-dev",reason="forbidden"}[5m])
)
```

Leia os eventos ECS aninhados, sem procurar valores de credenciais:

```bash
kubectl logs --namespace paynorte-dev --selector app.kubernetes.io/name=payments-api \
  --container payments-api --prefix=false --tail=500 |
  jq -R -c 'fromjson? | select(.event.action == "authentication")'
```

O evento tem `event.action=authentication`, `event.outcome=failure` e `event.reason`.
Ele não traz o cliente. Não atribua essas falhas a um `customer.id`.
Os logs não contêm token nem chave Pix. Não procure por `secret`, `token` ou `password` nos logs.
Se salvar logs, use local restrito, nunca `/tmp`: outros eventos podem conter `customer.id`.

### Configuração e autorização

Confira `application/src/main/resources/application.yaml` e os dois arquivos:
- `application/src/main/java/br/com/paynorte/payments/security/AccessTokenValidator.java`
- `application/src/main/java/br/com/paynorte/payments/security/SecurityConfig.java`

Para `missing`, confira se o cliente envia a credencial, sem registrar seu valor.
Para `invalid`, confira assinatura RS256, emissor, validade e audiência configurada.
Confira também `iat`, `exp`, duração máxima de uma hora, formato do `sub` e tipo de cliente reconhecido.
Esses são pontos de verificação, não conclusões extraídas do log.

Para `forbidden`, compare a chamada com a regra da rota:
- `POST /api/v1/payments`: `payments:write`.
- `GET /api/v1/payments` e `GET /api/v1/payments/{id}`: `payments:read`.
- `POST /api/v1/pix/keys/lookup`: `pix:lookup`; a chave vai no corpo.
Rotas sem regra são negadas por padrão. Não conceda escopos além dos necessários.

## Contenção

Com abuso em andamento, restrinja a exposição pelo fluxo aprovado, com responsável e forma de desfazer.
Com credencial exposta, siga `docs/runbooks/segredo-exposto.md`: revogue sem esperar a investigação completa.
Se a chave de assinatura foi exposta, retire-a do JWKS e considere inválidos os tokens assinados por ela.
Se a revogação puder parar pagamentos, acione o responsável pelo serviço e o coordenador do incidente imediatamente.
Toda mudança no cluster passa por PR. Desenvolvedores têm apenas acesso de observação.

## Recuperação

1. Corrija o envio da credencial, a emissão do token, a configuração ou a autorização conforme a evidência.
2. Mudanças no repositório seguem por PR, revisão e controles normais; não enfraqueça a validação.
3. Na AWS, os segredos vêm do Secrets Manager pelo External Secrets Operator. Nunca coloque valores secretos no PR.
5. Teste o acesso autorizado sem expor credenciais e confirme que acessos indevidos continuam recusados.

## Como confirmar que resolveu

- Clientes legítimos voltam a acessar as rotas com os escopos necessários.
- As taxas deixam de atender às condições dos alertas, sem silenciamento nem alteração dos limiares.
- Chamadas sem credencial ou com credencial inválida continuam recebendo 401; acesso negado continua recebendo 403.
- Se houve exposição, confirme também os critérios de `docs/runbooks/segredo-exposto.md`.

## Evidências a guardar

Guarde início observado, namespace, categoria, consultas PromQL, logs restritos, configuração e commit avaliados.
Inclua decisões de contenção, responsáveis, PRs, aprovações e resultados dos testes, sem valores sensíveis.

## Quem acionar (papéis)

- Responsável pelo serviço e plantão de segurança.
- Dono da credencial, quando houver problema de emissão ou exposição.
- Plataforma, para contenção de rede ou mudança no cluster.
- Coordenador do incidente, jurídico, privacidade e compliance, se houver sinal de acesso indevido.

## Depois do incidente

Corrija a causa com responsável, prazo e teste. Revise envio de credenciais, emissão, escopos e configuração.
Registre as limitações dos logs e configure o envio dos alertas ao plantão, sem retirar controles.
