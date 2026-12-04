#!/usr/bin/env bash
# Compara a JVM sem ajuste, que causa o OOMKilled citado no case, com a configuração da API, e mede a API sob carga.
# Uso: scripts/lab/memory.sh   (antes: scripts/lab/cluster.sh up). Não precisa do Docker.
#
# Os três pods de teste usam a mesma imagem e o mesmo limite de memória da API. As opções da JVM são lidas do processo
# da API que está rodando. Tudo o que este script cria é removido no fim.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
cd "$ROOT"
export KUBECONFIG="$ROOT/lab-secrets/kubeconfig"

DEV=(kubectl --namespace paynorte-dev)
RUN="memoria-$$"
REQUESTS=4000
COMMIT="$(git rev-parse HEAD)"
WORK="$(mktemp -d)"
forward=""
cleanup() {
  [[ -z $forward ]] || kill "$forward" 2>/dev/null || true
  "${DEV[@]}" delete pod,configmap --selector "paynorte.io/teste=$RUN" --ignore-not-found --wait=false >/dev/null 2>&1 || true
  rm -rf "${WORK:?}"
}
trap cleanup EXIT
# shellcheck source=scripts/lab/lib.sh
source "$ROOT/scripts/lab/lib.sh"
# shellcheck source=scripts/lab/api.sh
source "$ROOT/scripts/lab/api.sh"

# ---------- a API em execução ----------

pod="$(ready_pod payments-api)" || { echo "API fora do ar: rode scripts/lab/cluster.sh start" >&2; exit 2; }
image="$("${DEV[@]}" get pod "$pod" --output jsonpath='{.spec.containers[0].image}')"
limit="$("${DEV[@]}" get pod "$pod" --output jsonpath='{.spec.containers[0].resources.limits.memory}')"
container="$("${DEV[@]}" get pod "$pod" --output jsonpath='{.status.containerStatuses[0].containerID}')"
container="${container##*/}"

process=""
for candidate in $(pgrep -x java || true); do
  if grep -q "$container" "/proc/$candidate/cgroup" 2>/dev/null; then process=$candidate; fi
done
[[ -n $process ]] || { echo "processo da API não encontrado" >&2; exit 1; }
cgroup="/sys/fs/cgroup$(sed -n 's/^0:://p' "/proc/$process/cgroup")"
# tudo entre o "java" e a classe principal
mapfile -d '' -t arguments < "/proc/$process/cmdline"
options=("${arguments[@]:1:${#arguments[@]}-2}")
printf '%s\n' "${options[@]}" | grep -q MaxRAMPercentage || { echo "opções da JVM não encontradas" >&2; exit 1; }

# ---------- JVM sem ajuste x JVM da API ----------

mkdir "$WORK/classes"
javac --release 25 -d "$WORK/classes" scripts/lab/memory/Carga.java
"${DEV[@]}" create configmap "$RUN" --from-file="$WORK/classes/Carga.class" >/dev/null
"${DEV[@]}" label configmap "$RUN" "paynorte.io/teste=$RUN" >/dev/null

# load <nome> <MiB no heap> <MiB fora do heap> <opções da JVM...>: roda até o fim e guarda o resultado
load() {
  local name="$RUN-$1" heap=$2 direct=$3
  shift 3
  jq -nc --arg name "$name" --arg run "$RUN" --arg image "$image" --arg limit "$limit" --arg heap "$heap" \
    --arg direct "$direct" '{
    apiVersion: "v1", kind: "Pod", metadata: {name: $name, labels: {"paynorte.io/teste": $run}},
    spec: {
      automountServiceAccountToken: false, enableServiceLinks: false, restartPolicy: "Never", activeDeadlineSeconds: 180,
      securityContext: {runAsNonRoot: true, runAsUser: 65532, runAsGroup: 65532, fsGroup: 65532,
        seccompProfile: {type: "RuntimeDefault"}},
      containers: [{
        name: "jvm", image: $image, command: (["java"] + $ARGS.positional + ["-cp", "/teste", "Carga", $heap, $direct]),
        resources: {requests: {cpu: "250m", memory: $limit}, limits: {cpu: "1", memory: $limit}},
        securityContext: {allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities: {drop: ["ALL"]}},
        volumeMounts: [{name: "classes", mountPath: "/teste", readOnly: true}, {name: "tmp", mountPath: "/tmp"}]
      }],
      volumes: [{name: "classes", configMap: {name: $run}}, {name: "tmp", emptyDir: {sizeLimit: "16Mi"}}]
    }
  }' --args -- "$@" | "${DEV[@]}" create --filename - >/dev/null
  "${DEV[@]}" wait --for=jsonpath='{.status.containerStatuses[0].state.terminated.reason}' "pod/$name" --timeout=150s >/dev/null
  result="$("${DEV[@]}" get pod "$name" \
    --output jsonpath='{.status.containerStatuses[0].state.terminated.reason} {.status.containerStatuses[0].state.terminated.exitCode}')"
  "${DEV[@]}" logs "$name" > "$WORK/$name.log" 2>&1 || true
  # libera a memória reservada antes do próximo teste
  "${DEV[@]}" delete pod "$name" --wait=true >/dev/null
}

echo "### Limite de $limit para todos. Opções da API: ${options[*]}"
load sem-ajuste 600 0 -Xmx1g
check "JVM sem ajuste (heap de até 1 GiB): o kernel mata o container" "OOMKilled 137" "$result"
load api-excesso 600 0 "${options[@]}"
check "JVM da API, com o mesmo excesso: encerra sozinha, sem OOMKilled" "Error 3" "$result"
check "e registra o motivo" "java.lang.OutOfMemoryError: Java heap space" \
  "$(grep -oE 'java\.lang\.OutOfMemoryError: Java heap space' "$WORK/$RUN-api-excesso.log" | head -1 || true)"
load api-normal 180 30 "${options[@]}"
check "JVM da API, com 180 MiB no heap e 30 MiB fora dele: termina bem" "Completed 0" "$result"

# ---------- API real sob carga ----------

echo "### API real: $REQUESTS consultas ao banco, 16 por vez"
restarts() { "${DEV[@]}" get pod "$pod" --output jsonpath='{.status.containerStatuses[0].restartCount}'; }
killed() { awk '$1 == "oom_kill" { print $2 }' "$cgroup/memory.events"; }
restarts_before="$(restarts)"
killed_before="$(killed)"
"${DEV[@]}" port-forward "pod/$pod" :8080 --address 127.0.0.1 > "$WORK/forward" 2>&1 &
forward=$!
port=""
for _ in $(seq 1 30); do
  port="$(sed -nE 's/^Forwarding from 127\.0\.0\.1:([0-9]+).*/\1/p' "$WORK/forward" | head -1)"
  [[ -n $port ]] && break
  sleep 0.5
done
[[ -n $port ]] || { echo "não foi possível abrir o acesso local à API" >&2; exit 1; }
token "$WORK/client" "$ROOT/lab-secrets/jwt-private.pem" "cliente-$(openssl rand -hex 6)" "payments:read"
responses="$(python3 -I - "http://127.0.0.1:$port/api/v1/payments" "$WORK/client" "$REQUESTS" <<'PYTHON'
import sys
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

url, header_file, total = sys.argv[1], sys.argv[2], int(sys.argv[3])
name, value = Path(header_file).read_text(encoding="utf-8").strip().split(": ", 1)


def call(_: int) -> str:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={name: value}), timeout=15) as response:
            response.read()
            return str(response.status)
    except Exception as error:
        return str(getattr(error, "code", type(error).__name__))


with ThreadPoolExecutor(max_workers=16) as pool:
    counts = Counter(pool.map(call, range(total)))
print(" ".join(f"{status}={count}" for status, count in sorted(counts.items())))
PYTHON
)"
check "todas as consultas responderam 200" "200=$REQUESTS" "$responses"
check "nenhum processo da API foi morto por falta de memória durante a carga" "$killed_before" "$(killed)"
check "a API não reiniciou durante a carga" "$restarts_before" "$(restarts)"
max="$(($(< "$cgroup/memory.max") / 1048576))"
peak="$(($(< "$cgroup/memory.peak") / 1048576))"
check "limite de memória aplicado pelo kernel, em MiB" 512 "$max"
# o pico vale desde o início do container e inclui o cache de arquivos; não substitui um teste de carga real
check "pico de memória abaixo do limite, em MiB (limite de $max)" "[1-4][0-9]{2}" "$peak"

finish "$ROOT/evidence/cluster/memoria.json"
