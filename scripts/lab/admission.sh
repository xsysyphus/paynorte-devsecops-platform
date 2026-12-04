#!/usr/bin/env bash
# Testa no cluster real se o que é seguro passa e se cada violação é recusada: pelo Kyverno, pelas regras nativas e com
# o Kyverno travado ou desligado.
# Uso: scripts/lab/admission.sh   (antes: scripts/lab/cluster.sh up e scripts/lab/kyverno.sh)
#
# Nos últimos testes, o Kyverno do laboratório é derrubado e depois religado.
# Os namespaces criados aqui são removidos no fim.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
cd "$ROOT"
export KUBECONFIG="$ROOT/lab-secrets/kubeconfig" PYTHONDONTWRITEBYTECODE=1

RUN="paynorte-admissao-$$"
DEV="$RUN-dev" PRD="$RUN-prd" FREE="$RUN-livre"
KYVERNO=(kubectl --namespace kyverno)
COMMIT="$(git rev-parse HEAD)"
SIGNED="$(kubectl --namespace paynorte-dev get deployment payments-api \
  --output jsonpath='{.spec.template.spec.containers[0].image}')"
IMAGE="$(grep -oE 'docker\.io/library/postgres:[^ ]+@sha256:[0-9a-f]{64}' kubernetes/overlays/dev/postgres.yaml)"

"${KYVERNO[@]}" get deployment kyverno-admission-controller >/dev/null 2>&1 \
  || { echo "Kyverno não instalado: rode scripts/lab/kyverno.sh" >&2; exit 2; }

WORK="$(mktemp -d)"
restore_kyverno() {
  "${KYVERNO[@]}" scale deployment/kyverno-admission-controller --replicas=1 >/dev/null
  "${KYVERNO[@]}" rollout status deployment/kyverno-admission-controller --timeout=180s >/dev/null
}
cleanup() {
  restore_kyverno || echo "ATENÇÃO: confira o Kyverno com: kubectl --namespace kyverno get pods" >&2
  kubectl delete namespace "$DEV" "$PRD" "$FREE" --ignore-not-found --wait=false >/dev/null 2>&1 || true
  rm -rf "${WORK:?}"
}
trap cleanup EXIT
# shellcheck source=scripts/lab/lib.sh
source "$ROOT/scripts/lab/lib.sh"

# pod <nome> <privilegiado: true ou false>
pod() {
  jq -nc --arg name "$1" --argjson privileged "$2" --arg image "$IMAGE" '{
    apiVersion: "v1", kind: "Pod", metadata: {name: $name},
    spec: {
      automountServiceAccountToken: false, terminationGracePeriodSeconds: 0, activeDeadlineSeconds: 600,
      securityContext: {runAsNonRoot: true, runAsUser: 65532, seccompProfile: {type: "RuntimeDefault"}},
      containers: [{
        name: "teste", image: $image, command: ["sleep", "600"],
        resources: {requests: {cpu: "25m", memory: "32Mi"}, limits: {cpu: "100m", memory: "32Mi"}},
        securityContext: {allowPrivilegeEscalation: $privileged, privileged: $privileged,
          readOnlyRootFilesystem: true, capabilities: {drop: ["ALL"]}}
      }]
    }
  }'
}

# create <namespace> <nome> <privilegiado> [opções]: tenta criar e resume a resposta
create() {
  local namespace=$1 name=$2 privileged=$3
  shift 3
  if pod "$name" "$privileged" | kubectl --namespace "$namespace" create "$@" --filename - >"$WORK/out" 2>&1; then
    echo aceito
  elif grep -q 'failed calling webhook' "$WORK/out"; then
    echo "recusado:webhook-fora-do-ar"
  elif grep -q "ValidatingAdmissionPolicy 'paynorte-" "$WORK/out"; then
    echo "recusado:nativa"
  elif grep -q 'denied the request: Policy' "$WORK/out"; then
    echo "recusado:kyverno"
  else
    echo "erro:$(tr '\n\t' '  ' < "$WORK/out" | cut -c1-160)"
  fi
}

for item in "$DEV:dev" "$PRD:prd"; do
  kubectl create namespace "${item%%:*}" >/dev/null
  # sem os rótulos do Pod Security: aqui só o Kyverno pode recusar
  kubectl label namespace "${item%%:*}" paynorte.io/policy=enforced "paynorte.io/environment=${item#*:}" >/dev/null
done
kubectl create namespace "$FREE" >/dev/null

# violations <argumentos do admission.py>: roda as violações e registra cada resultado
violations() {
  uv run --quiet --frozen --project ai-security-intelligence python kyverno/lab/admission.py "$@" > "$WORK/results.tsv"
  while IFS=$'\t' read -r title expected actual; do
    check "$title" "$expected" "$actual"
  done < "$WORK/results.tsv"
}

webhook_exists() { kubectl get validatingwebhookconfiguration kyverno-resource-validating-webhook-cfg >/dev/null 2>&1; }

echo "### As mesmas violações da CLI, agora no cluster"
violations ligado "$DEV" "$PRD" "$FREE" "$SIGNED"

echo "### Criação de verdade, sem simulação"
check "pod seguro é criado" aceito "$(create "$DEV" seguro false)"
kubectl --namespace "$DEV" wait --for=condition=Ready pod/seguro --timeout=120s >/dev/null
check "pod privilegiado é recusado" "recusado:nativa" "$(create "$DEV" privilegiado true)"
check "e não existe no cluster" 0 "$(kubectl --namespace "$DEV" get pod privilegiado --ignore-not-found --output name | wc -l)"
timeout 30 kubectl --namespace "$DEV" debug pod/seguro --image="$IMAGE" --profile=restricted --container=depuracao \
  -- sleep 1 > "$WORK/debug" 2>&1 || true
check "container de depuração é recusado pela regra certa" "paynorte-disallow-ephemeral-containers" \
  "$(grep -oE 'paynorte-disallow-ephemeral-containers' "$WORK/debug" | head -1 || true)"
check "e não entra no pod" 0 "$(kubectl --namespace "$DEV" get pod seguro --output json \
  | jq '.spec.ephemeralContainers // [] | length')"

echo "### Kyverno travado: os webhooks continuam registrados"
"${KYVERNO[@]}" delete pod --selector app.kubernetes.io/component=admission-controller --grace-period=0 --force \
  >/dev/null 2>&1
check "pod seguro é recusado enquanto o Kyverno não responde" "recusado:webhook-fora-do-ar" \
  "$(create "$DEV" durante-travamento false --dry-run=server)"
check "pod privilegiado também é recusado" "recusado:(nativa|webhook-fora-do-ar)" \
  "$(create "$DEV" durante-travamento true --dry-run=server)"
check "namespaces fora das políticas continuam funcionando" aceito \
  "$(create "$FREE" durante-travamento false --dry-run=server)"
restore_kyverno

echo "### Kyverno desligado com 0 réplicas: ele remove os próprios webhooks"
"${KYVERNO[@]}" scale deployment/kyverno-admission-controller --replicas=0 >/dev/null
"${KYVERNO[@]}" wait --for=delete pod --selector app.kubernetes.io/component=admission-controller --timeout=120s >/dev/null
check "os webhooks sumiram" ausentes "$(webhook_exists && echo presentes || echo ausentes)"
violations desligado "$DEV" "$PRD"
check "sem simulação, o pod privilegiado é recusado" "recusado:nativa" "$(create "$DEV" durante-queda true)"

# O Deployment passa, porque só o Kyverno confere controladores, mas nenhum pod inseguro pode nascer dele.
pod modelo true | jq --arg name inseguro '{apiVersion: "apps/v1", kind: "Deployment", metadata: {name: $name},
  spec: {replicas: 1, selector: {matchLabels: {app: $name}}, template: {metadata: {labels: {app: $name}},
  spec: (.spec | del(.activeDeadlineSeconds))}}}' | kubectl --namespace "$DEV" create --filename - >/dev/null
events=""
for _ in $(seq 1 30); do
  events="$(kubectl --namespace "$DEV" get events --field-selector reason=FailedCreate --output json \
    | jq -r '[.items[].message | select(contains("ValidatingAdmissionPolicy"))] | length')"
  ((events > 0)) && break
  sleep 1
done
check "Deployment inseguro: a criação do pod é recusada" "[1-9][0-9]*" "$events"
check "Deployment inseguro: nenhum pod existe" 0 \
  "$(kubectl --namespace "$DEV" get pods --selector app=inseguro --output name | wc -l)"
kubectl --namespace "$DEV" delete deployment inseguro --wait=true >/dev/null

echo "### Kyverno religado"
restore_kyverno
# o Kyverno fica pronto antes de registrar os webhooks: nesse intervalo, só as regras nativas protegem
check "pod privilegiado é recusado assim que o Kyverno volta" "recusado:(nativa|kyverno)" \
  "$(create "$DEV" religando true --dry-run=server)"
for _ in $(seq 1 60); do
  webhook_exists && break
  sleep 1
done
check "os webhooks voltaram" presentes "$(webhook_exists && echo presentes || echo ausentes)"
check "pod seguro volta a ser aceito" aceito "$(create "$DEV" religado false --dry-run=server)"

finish "$ROOT/evidence/cluster/admissao.json"
