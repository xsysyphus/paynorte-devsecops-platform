#!/usr/bin/env bash
# Demonstração 2: a imagem da API rodando sem root, sem shell e com a JVM dentro do limite de memória.
# Uso: scripts/demo/container-sem-root.sh   (antes: scripts/lab/cluster.sh up). Só lê o cluster e não precisa do Docker.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/scripts/env.sh"
source "$ROOT/scripts/lab/api.sh"
cd "$ROOT"
export KUBECONFIG="$ROOT/lab-secrets/kubeconfig"
NAMESPACE=paynorte-dev

fail() { echo "ERRO: $1" >&2; exit 1; }

pod="$(ready_pod payments-api)" \
  || fail "API fora do ar: rode scripts/lab/cluster.sh up"

echo "### 1. Dockerfile: $(grep -c '^FROM ' application/Dockerfile) etapas, e só a última vai para produção"
grep -E '^(FROM|USER)' application/Dockerfile | sed -E 's/@sha256:([0-9a-f]{12})[0-9a-f]*/@sha256:\1.../'

echo
echo "### 2. Processos da API vistos pelo kernel do Linux"
count=0
for process in $(pgrep -x java || true); do
  tr '\0' ' ' < "/proc/$process/cmdline" 2>/dev/null | grep -q 'loader.launch.JarLauncher' || continue
  grep -q kubepods "/proc/$process/cgroup" 2>/dev/null || grep -q kubelet "/proc/$process/cgroup" 2>/dev/null || continue
  read -r uid caps privileges seccomp < <(awk '/^Uid:/ { u = $2 } /^CapEff:/ { c = $2 } /^NoNewPrivs:/ { n = $2 }
    /^Seccomp:/ { s = $2 } END { print u, c, n, s }' "/proc/$process/status")
  echo "processo $process: usuário=$uid capabilities=$caps no_new_privs=$privileges seccomp=$seccomp"
  [[ "$uid $caps $privileges $seccomp" == "65532 0000000000000000 1 2" ]] || fail "proteção ausente no processo $process"
  count=$((count + 1))
done
((count > 0)) || fail "nenhum processo da API encontrado"

echo
echo "### 3. Tentativa de abrir um shell dentro do container"
if output="$(timeout 20 kubectl --namespace "$NAMESPACE" exec "$pod" -- sh -c id 2>&1)"; then
  fail "o container tem shell"
fi
# qualquer outro erro, como falha de rede, não prova que falta o shell
grep -qE 'exec: "sh": executable file not found' <<< "$output" || fail "erro inesperado: ${output:0:200}"
echo 'recusado: exec: "sh": executable file not found'

echo
echo "### 4. Memória da JVM dentro do limite do container"
limit="$(kubectl --namespace "$NAMESPACE" get pod "$pod" \
  --output jsonpath='{.spec.containers[0].resources.limits.memory}')"
heap="$(kubectl get --raw "/api/v1/namespaces/$NAMESPACE/pods/$pod:8081/proxy/actuator/prometheus" \
  | awk '/^jvm_memory_max_bytes\{.*area="heap"/ { sum += $NF } END { printf "%d", sum / 1048576 }')"
echo "limite do container: $limit | heap máximo da JVM: $heap MiB (o resto fica para a memória fora do heap)"
if [[ $limit != 512Mi ]] || ((heap < 290 || heap > 307)); then
  fail "o heap não segue os 60% do limite"
fi

echo
echo "### Comprovado: $count processos sem root, container sem shell e JVM limitada pela memória do container"
