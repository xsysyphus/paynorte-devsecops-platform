# Runbook: Kyverno fora do ar

## Quando usar

O alerta `KyvernoForaDoAr` disparou: o deployment `kyverno-admission-controller` está sem réplica disponível há 2 minutos, ou
sumiu das métricas. A regra está em `observability/prometheus/rules/security.yaml`, e o Alertmanager entrega ao destino
`seguranca`.

## Impacto

- **Continua valendo:** as regras nativas do Kubernetes recusam pod privilegiado, como root, sem limites ou com imagem fora do
  registro aprovado. O `scripts/lab/admission.sh` comprovou isso no laboratório, com o Kyverno desligado.
- **Deixa de valer:** a conferência da assinatura das imagens. Enquanto o Kyverno estiver parado, uma imagem sem assinatura
  do registro aprovado pode entrar.

## Primeiros 5 minutos

1. Descubra o início da janela sem conferência de assinatura: o último momento em que o Kyverno estava pronto, que é até 2
   minutos antes do alerta.
2. Veja se a parada foi uma mudança aprovada: um PR no repositório de deploy ou um teste anunciado.
3. Se não foi, trate como suspeita: alguém com permissão no cluster pode ter desligado a proteção de propósito.

## Diagnóstico

```bash
kubectl --namespace kyverno get deployment kyverno-admission-controller
kubectl --namespace kyverno get events --sort-by=.lastTimestamp | tail -20
kubectl get validatingwebhookconfigurations | grep kyverno
```

- Réplicas especificadas em 0: alguém reduziu. O registro de auditoria do Kubernetes (no EKS, nos logs do control plane) mostra
  quem fez.
- Réplicas especificadas acima de 0 e nenhuma pronta: falha do Kyverno, do agendamento, do nó ou do download da imagem. As
  condições do deployment, os eventos e os logs dos pods mostram o motivo.
- Métrica ausente: o deployment foi apagado ou o kube-state-metrics parou de informar. Confira primeiro o kube-state-metrics.

## Recuperação

- Volte ao que está no Git: o Argo CD restaura o deployment, ou `kubectl --namespace kyverno scale deployment
  kyverno-admission-controller --replicas=<valor do Git>` como medida imediata.
- Confirme que os webhooks voltaram e que um pod de teste sem assinatura é recusado (`scripts/lab/signature.sh` no laboratório).

## Como confirmar que resolveu

- O alerta se apagou e `kubectl --namespace kyverno get deployment kyverno-admission-controller` mostra as réplicas prontas.
- Liste os pods criados durante a janela, inclusive os que já foram apagados (registro de auditoria), e confira a assinatura de
  cada imagem pelo digest com o `cosign verify`, usando a mesma confiança da política: a chave pública do laboratório ou, com a
  assinatura sem chave, a identidade do workflow de release e o emissor do GitHub. Imagem sem assinatura válida é removida e
  investigada.

## Evidências a guardar

Horário de início e fim da janela, quem alterou o deployment, a lista de pods criados na janela e o resultado da conferência de
cada imagem.
