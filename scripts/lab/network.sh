#!/usr/bin/env bash
# Testa as NetworkPolicies no cluster: o que deve passar, o que deve ser negado e os controles que provam a diferença.
# Uso: scripts/lab/network.sh   (antes: scripts/lab/cluster.sh up)
#
# Os pods de teste podem sair para qualquer destino, menos o "trancado". Assim, quando a conexão falha, quem negou foi
# a regra de entrada do destino. Tudo o que este script cria é removido no fim.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
cd "$ROOT"
export KUBECONFIG="$ROOT/lab-secrets/kubeconfig"

NAMESPACE=paynorte-dev
RUN="rede-$$"
OUTSIDE="paynorte-$RUN"
COMMIT="$(git rev-parse HEAD)"
# imagem já aprovada para o dev; aqui ela só fornece o nc
PROBE_IMAGE="$(grep -oE 'docker\.io/library/postgres:[^ ]+@sha256:[0-9a-f]{64}' kubernetes/overlays/dev/postgres.yaml)"

kubectl get --raw /readyz >/dev/null 2>&1 || { echo "cluster fora do ar: rode scripts/lab/cluster.sh up" >&2; exit 2; }

# destino fora do cluster: a internet; na máquina da AWS, que não tem internet, o espelho de imagens ligado à rede do kind
EXTERNAL=1.1.1.1 EXTERNAL_PORT=443
mirror="$(docker inspect paynorte-espelho --format '{{with index .NetworkSettings.Networks "kind"}}{{.IPAddress}}{{end}}' \
  2>/dev/null || true)"
[[ -z $mirror ]] || EXTERNAL=$mirror EXTERNAL_PORT=5000

WORK="$(mktemp -d)"
cleanup() {
  kubectl --namespace "$NAMESPACE" delete pod,networkpolicy --selector "paynorte.io/teste=$RUN" \
    --ignore-not-found --wait=false >/dev/null 2>&1 || true
  kubectl delete namespace "$OUTSIDE" --ignore-not-found --wait=false >/dev/null 2>&1 || true
  rm -rf "${WORK:?}"
}
trap cleanup EXIT
# shellcheck source=scripts/lab/lib.sh
source "$ROOT/scripts/lab/lib.sh"
# shellcheck source=scripts/lab/api.sh
source "$ROOT/scripts/lab/api.sh"

# pod <namespace> <nome> <rótulos extras em JSON>
pod() {
  jq -nc --arg namespace "$1" --arg name "$2" --argjson labels "$3" --arg run "$RUN" --arg image "$PROBE_IMAGE" '{
    apiVersion: "v1", kind: "Pod",
    metadata: {name: $name, namespace: $namespace, labels: ({"paynorte.io/teste": $run} + $labels)},
    spec: {
      automountServiceAccountToken: false, enableServiceLinks: false, restartPolicy: "Never",
      activeDeadlineSeconds: 900, terminationGracePeriodSeconds: 0,
      securityContext: {runAsNonRoot: true, runAsUser: 65532, runAsGroup: 65532, seccompProfile: {type: "RuntimeDefault"}},
      containers: [{
        name: "teste", image: $image, command: ["sleep", "900"],
        resources: {requests: {cpu: "25m", memory: "32Mi"}, limits: {cpu: "100m", memory: "32Mi"}},
        securityContext: {allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities: {drop: ["ALL"]}}
      }]
    }
  }' | kubectl apply --filename - >/dev/null
}

# connect <namespace> <pod> <destino> <porta>: informa "conecta" ou "bloqueado"
connect() {
  if kubectl --namespace "$1" exec "$2" -- nc -z -w 4 "$3" "$4" >/dev/null 2>&1; then echo conecta; else echo bloqueado; fi
}


# se os pods da API estiverem sendo trocados, espera terminar
kubectl --namespace "$NAMESPACE" rollout status deployment/payments-api --timeout=180s >/dev/null

echo "### Preparando os pods de teste"
kubectl create namespace "$OUTSIDE" >/dev/null
jq -nc --arg namespace "$NAMESPACE" --arg run "$RUN" '{
  apiVersion: "networking.k8s.io/v1", kind: "NetworkPolicy",
  metadata: {name: $run, namespace: $namespace, labels: {"paynorte.io/teste": $run}},
  spec: {podSelector: {matchLabels: {"paynorte.io/teste": $run, "paynorte.io/saida": "livre"}},
         policyTypes: ["Egress"], egress: [{}]}
}' | kubectl apply --filename - >/dev/null
pod "$NAMESPACE" "$RUN-autorizado" '{"paynorte.io/saida": "livre", "paynorte.io/payments-client": "true"}'
pod "$NAMESPACE" "$RUN-sem-rotulo" '{"paynorte.io/saida": "livre"}'
pod "$NAMESPACE" "$RUN-trancado" '{"paynorte.io/payments-client": "true"}'
# finge ser o Prometheus, mas em outro namespace
pod "$OUTSIDE" "$RUN-externo" '{"app.kubernetes.io/name": "prometheus"}'
kubectl --namespace "$NAMESPACE" wait --for=condition=Ready pod --selector "paynorte.io/teste=$RUN" --timeout=120s >/dev/null
kubectl --namespace "$OUTSIDE" wait --for=condition=Ready pod --all --timeout=120s >/dev/null
# tempo para o plugin de rede aplicar as regras aos pods novos
sleep 5
api="$(ready_pod payments-api .status.podIP)"
database="$(ready_pod postgres .status.podIP)"
dns="$(kubectl --namespace kube-system get service kube-dns --output jsonpath='{.spec.clusterIP}')"

echo "### Controles: a rede funciona e os destinos estão no ar"
check "controle: API pronta, com acesso ao banco" 2 "$(kubectl --namespace "$NAMESPACE" get deployment payments-api \
  --output jsonpath='{.status.readyReplicas}')"
check "controle: pod sem rótulo sai do cluster" conecta \
  "$(connect "$NAMESPACE" "$RUN-sem-rotulo" "$EXTERNAL" "$EXTERNAL_PORT")"
check "controle: pod de outro namespace sai do cluster" conecta "$(connect "$OUTSIDE" "$RUN-externo" "$EXTERNAL" "$EXTERNAL_PORT")"
# sem este controle, um erro ao executar o comando no pod trancado pareceria um bloqueio
check "controle: pod trancado chega ao DNS, a única saída liberada" conecta \
  "$(connect "$NAMESPACE" "$RUN-trancado" "$dns" 53)"

echo "### Permitido"
check "cliente autorizado chega à API" conecta "$(connect "$NAMESPACE" "$RUN-autorizado" "$api" 8080)"
check "cliente autorizado chega à API pelo nome do Service" conecta \
  "$(connect "$NAMESPACE" "$RUN-autorizado" payments-api 80)"

echo "### Negado"
check "pod sem rótulo não chega à API" bloqueado "$(connect "$NAMESPACE" "$RUN-sem-rotulo" "$api" 8080)"
check "pod de outro namespace não chega à API" bloqueado "$(connect "$OUTSIDE" "$RUN-externo" "$api" 8080)"
check "cliente autorizado não chega ao Actuator" bloqueado "$(connect "$NAMESPACE" "$RUN-autorizado" "$api" 8081)"
check "Prometheus falso, em outro namespace, não chega ao Actuator" bloqueado \
  "$(connect "$OUTSIDE" "$RUN-externo" "$api" 8081)"
check "cliente autorizado não chega ao banco" bloqueado "$(connect "$NAMESPACE" "$RUN-autorizado" "$database" 5432)"
check "pod de outro namespace não chega ao banco" bloqueado "$(connect "$OUTSIDE" "$RUN-externo" "$database" 5432)"
check "sem regra de saída, nem o cliente autorizado chega à API" bloqueado \
  "$(connect "$NAMESPACE" "$RUN-trancado" "$api" 8080)"
check "sem regra de saída, o pod não sai do cluster" bloqueado \
  "$(connect "$NAMESPACE" "$RUN-trancado" "$EXTERNAL" "$EXTERNAL_PORT")"

finish "$ROOT/evidence/cluster/rede.json"
