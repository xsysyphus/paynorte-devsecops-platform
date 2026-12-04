#!/usr/bin/env bash
# Demonstração 3: a API no Kubernetes, respondendo, com probes e limites, e a recusa de uma configuração insegura.
# Uso: scripts/demo/kubernetes.sh   (antes: scripts/lab/cluster.sh up e scripts/lab/kyverno.sh)
# Não precisa do Docker. A configuração insegura usa --dry-run=server: passa pelas regras reais, mas não é criada.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/scripts/env.sh"
source "$ROOT/scripts/lab/api.sh"
cd "$ROOT"
export KUBECONFIG="$ROOT/lab-secrets/kubeconfig"
NAMESPACE=paynorte-dev
KUBECTL=(kubectl --namespace "$NAMESPACE")

fail() { echo "ERRO: $1" >&2; exit 1; }

WORK="$(mktemp -d)"
forward=""
cleanup() {
  [[ -z $forward ]] || kill "$forward" 2>/dev/null || true
  rm -rf "${WORK:?}"
}
trap cleanup EXIT

echo "### 1. Aplicação no cluster"
"${KUBECTL[@]}" get deployment,statefulset,pods
ready="$("${KUBECTL[@]}" get deployment payments-api --output jsonpath='{.status.readyReplicas}')"
[[ $ready == 2 ]] || fail "a API não tem 2 réplicas prontas"

echo
echo "### 2. Proteções, limites e probes da versão em execução"
"${KUBECTL[@]}" get deployment payments-api --output json | jq '.spec.template.spec | .containers[0] as $c | {
  usuario: .securityContext.runAsUser, sem_root: $c.securityContext.runAsNonRoot,
  disco_somente_leitura: $c.securityContext.readOnlyRootFilesystem, capabilities_removidas: $c.securityContext.capabilities.drop,
  reserva: $c.resources.requests, limite: $c.resources.limits,
  probes: {inicio: $c.startupProbe.httpGet.path, vida: $c.livenessProbe.httpGet.path, pronta: $c.readinessProbe.httpGet.path}}'

echo
echo "### 3. Chamadas reais à API"
"${KUBECTL[@]}" port-forward service/payments-api :80 --address 127.0.0.1 > "$WORK/forward" 2>&1 &
forward=$!
for _ in $(seq 1 30); do
  port="$(sed -nE 's/^Forwarding from 127\.0\.0\.1:([0-9]+).*/\1/p' "$WORK/forward" | head -1)"
  [[ -n $port ]] && break
  sleep 0.5
done
[[ -n ${port:-} ]] || fail "não foi possível abrir o acesso local à API"
api="http://127.0.0.1:$port"
# clientes novos a cada execução: cada um começa com 100 fichas
token "$WORK/client" "$ROOT/lab-secrets/jwt-private.pem" "cliente-$(openssl rand -hex 6)" "pix:lookup"
token "$WORK/scanner" "$ROOT/lab-secrets/jwt-private.pem" "cliente-$(openssl rand -hex 6)" "pix:lookup"
anonymous="$(status "$api/api/v1/payments")"
found="$(lookup "$api" "$WORK/client" ana.lima@example.com)"
attack=""
for attempt in 1 2 3 4 5 6; do
  attack+="$(lookup "$api" "$WORK/scanner" "inexistente-$attempt@example.com") "
done
echo "sem token: $anonymous"
echo "com token, chave Pix existente: $found"
echo "tentativa de enumeração, 6 chaves inexistentes: $attack"
[[ "$anonymous $found ${attack% }" == "401 200 404 404 404 404 404 429" ]] || fail "resposta inesperada da API"

echo
# rejected <arquivo> <trecho esperado>: envia pela entrada padrão, para o caminho local não aparecer na mensagem
rejected() {
  local output
  if output="$("${KUBECTL[@]}" create --dry-run=server --filename - < "$1" 2>&1)"; then
    fail "a configuração insegura foi aceita: $1"
  fi
  # outro erro, como falha de conexão, não prova que a regra bloqueou
  grep -qF "$2" <<< "$output" || fail "erro inesperado: ${output:0:300}"
  # cada motivo em uma linha, sem os avisos que aparecem antes da recusa
  grep -F "$2" <<< "$output" | grep -v '^Warning:' | sed 's/; Policy /\n- Policy /g' | fold --spaces --width=110
}

echo "### 4. Pod como root: recusado pelo próprio Kubernetes"
rejected security/fixtures/insecure-pod/pod.yaml 'violates PodSecurity "restricted'

echo
echo "### 5. Deployment inseguro: recusado pelo Kyverno, com todos os motivos"
rejected security/fixtures/insecure-workload/deployment.yaml 'Policy disallow-privileged failed'

echo
echo "### Comprovado: API respondendo, enumeração bloqueada na sexta consulta e configurações inseguras recusadas"
echo "Para testar o tráfego permitido e negado pelas NetworkPolicies: scripts/lab/network.sh"
