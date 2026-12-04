#!/usr/bin/env bash
# Demonstração 4: o Argo CD desfaz uma mudança feita por fora do Git.
# Uso: scripts/demo/argocd.sh   (antes: scripts/lab/argocd.sh install). Não precisa do Docker.
# Reduz a API do laboratório para 1 réplica, como em um deploy direto, e mede quanto tempo ela leva para voltar a 2.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/scripts/env.sh"
cd "$ROOT"
export KUBECONFIG="$ROOT/lab-secrets/kubeconfig"
DEV=(kubectl --namespace paynorte-dev)

fail() { echo "ERRO: $1" >&2; exit 1; }
application() { kubectl --namespace argocd get application payments-api-dev --output jsonpath="$1"; }
replicas() { "${DEV[@]}" get deployment payments-api --output jsonpath='{.spec.replicas}/{.status.readyReplicas}'; }

echo "### 1. Tudo segue o Git"
scripts/lab/argocd.sh status
[[ "$(application '{.status.sync.status} {.status.health.status}')" == "Synced Healthy" && "$(replicas)" == 2/2 ]] \
  || fail "o ambiente precisa estar sincronizado e com 2 réplicas antes da demonstração"

echo
echo "### 2. Mudança direta no cluster, com acesso de administrador: 2 réplicas para 1"
start=$SECONDS
before="$("${DEV[@]}" get deployment payments-api --output jsonpath='{.metadata.generation}')"
"${DEV[@]}" scale deployment/payments-api --replicas=1

echo
echo "### 3. O Argo CD compara com o Git e desfaz a mudança"
for _ in $(seq 1 90); do
  # a geração precisa subir duas vezes: uma pela mudança direta e outra pela correção do Argo CD
  generation="$("${DEV[@]}" get deployment payments-api --output jsonpath='{.metadata.generation}')"
  if ((generation >= before + 2)) && [[ "$(replicas)" == 2/2 ]]; then
    echo "voltou a 2 réplicas prontas em $((SECONDS - start)) segundos"
    echo
    echo "### Comprovado: a mudança direta foi desfeita, e o ambiente voltou ao que está no Git"
    exit 0
  fi
  sleep 1
done
fail "a mudança não foi desfeita em 90 segundos"
