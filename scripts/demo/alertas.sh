#!/usr/bin/env bash
# Demonstração: uma varredura de chaves Pix vira alerta no Alertmanager, com o time e o roteiro de resposta.
# Uso: scripts/demo/alertas.sh   (antes: scripts/lab/argocd.sh install, que instala a observabilidade)
# Não precisa do Docker. Usa um cliente novo a cada execução, e o alerta se apaga sozinho 5 minutos depois.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/scripts/env.sh"
source "$ROOT/scripts/lab/api.sh"
cd "$ROOT"
export KUBECONFIG="$ROOT/lab-secrets/kubeconfig"
ALERT=VarreduraPixBloqueada
ATTEMPTS=10

fail() { echo "ERRO: $1" >&2; exit 1; }

WORK="$(mktemp -d)"
forwards=()
cleanup() {
  for pid in "${forwards[@]}"; do kill "$pid" 2>/dev/null || true; done
  rm -rf "${WORK:?}"
}
trap cleanup EXIT

# forward <namespace> <serviço> <porta>: abre um acesso local e devolve o endereço
forward() {
  local log="$WORK/$2.log" port=""
  kubectl --namespace "$1" port-forward "service/$2" ":$3" --address 127.0.0.1 > "$log" 2>&1 &
  forwards+=("$!")
  for _ in $(seq 1 30); do
    port="$(sed -nE 's/^Forwarding from 127\.0\.0\.1:([0-9]+).*/\1/p' "$log" | head -1)"
    [[ -n $port ]] && break
    sleep 0.5
  done
  [[ -n $port ]] || fail "não foi possível abrir o acesso local a $2"
  echo "http://127.0.0.1:$port"
}

active() {
  curl --silent --fail --max-time 10 --get --data-urlencode "filter=alertname=\"$ALERT\"" \
    "$alertmanager/api/v2/alerts?active=true&silenced=false&inhibited=false"
}

echo "### 1. Observabilidade no cluster"
kubectl --namespace observability get deployments
for name in prometheus alertmanager grafana kube-state-metrics; do
  ready="$(kubectl --namespace observability get deployment "$name" --output jsonpath='{.status.readyReplicas}')"
  [[ $ready == 1 ]] || fail "$name não está pronto"
done

api="$(forward paynorte-dev payments-api 80)"
prometheus="$(forward observability prometheus 9090)"
alertmanager="$(forward observability alertmanager 9093)"

echo
echo "### 2. O Prometheus lê as réplicas da API"
# só as réplicas que existem agora: um pod recém-substituído continua na consulta por alguns minutos
replicas="$(kubectl --namespace paynorte-dev get pods --selector app.kubernetes.io/name=payments-api \
  --output jsonpath='{.items[*].metadata.name}')"
curl --silent --fail --get --data-urlencode 'query=up{job="payments-api"}' "$prometheus/api/v1/query" \
  | jq -r --arg replicas "$replicas" '(.data.result | map({(.metric.pod): .value[1]}) | add // {}) as $up
      | $replicas | split(" ")[] | select(length > 0)
      | "\(.): \(if $up[.] == "1" then "no ar" elif $up[.] == null then "sem dados no Prometheus" else "fora" end)"'

# um alerta de uma execução anterior seria confundido com o novo: espera ele se apagar sozinho
if [[ "$(active | jq 'length')" != 0 ]]; then
  echo
  echo "O alerta da execução anterior ainda está ativo. Ele se apaga sozinho em até 5 minutos; aguardando..."
  deadline=$((SECONDS + 420))
  until [[ "$(active | jq 'length')" == 0 ]]; do
    ((SECONDS < deadline)) || fail "o alerta anterior não se apagou"
    sleep 10
  done
fi

echo
echo "### 3. Varredura: $ATTEMPTS chaves inexistentes com o mesmo cliente"
token "$WORK/scanner" "$ROOT/lab-secrets/jwt-private.pem" "varredura-$(openssl rand -hex 6)" "pix:lookup"
attack=""
for attempt in $(seq 1 "$ATTEMPTS"); do
  attack+="$(lookup "$api" "$WORK/scanner" "inexistente-$attempt@example.com") "
done
echo "respostas: $attack"
[[ $attack == *429* ]] || fail "a API não bloqueou a varredura"
started=$SECONDS

echo
echo "### 4. Alerta no Alertmanager"
# coleta a cada 15 s, avaliação a cada 15 s e espera de 10 s para agrupar: chega em até 1 minuto
alert=""
while ((SECONDS - started < 120)); do
  alert="$(active | jq -c 'first(.[] | select(.labels.namespace == "paynorte-dev")) // empty')"
  [[ -n $alert ]] && break
  sleep 5
done
[[ -n $alert ]] || fail "o alerta $ALERT não chegou ao Alertmanager em 2 minutos"
echo "chegou $((SECONDS - started)) s depois da varredura"
jq '{alerta: .labels.alertname, severidade: .labels.severity, time: .labels.team, namespace: .labels.namespace,
  destino: [.receivers[].name], resumo: .annotations.summary, descricao: (.annotations.description | rtrimstr("\n")),
  roteiro: .annotations.runbook_url, desde: .startsAt}' <<< "$alert"

echo
echo "### Comprovado: a varredura foi barrada pela API e virou alerta crítico para o time de segurança"
