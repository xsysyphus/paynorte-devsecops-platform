#!/usr/bin/env bash
# Instala o Kyverno no laboratório, a partir do chart oficial conferido por hash, e aplica as políticas do projeto.
# Uso: scripts/lab/kyverno.sh   (antes: scripts/lab/cluster.sh up)
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
cd "$ROOT"
SECRETS="$ROOT/lab-secrets"
export KUBECONFIG="$SECRETS/kubeconfig"
# sem ler nem alterar a configuração do Helm do usuário
export HELM_CACHE_HOME="$ROOT/.tools/helm/cache" HELM_CONFIG_HOME="$ROOT/.tools/helm/config" HELM_DATA_HOME="$ROOT/.tools/helm/data"

CHART_VERSION=3.10.0
CHART_SHA256=55961392dc0821eb367323f0e9585c061dd4407ef7ada921bd56ea1642c2a301
CHART="$ROOT/.tools/charts/kyverno-$CHART_VERSION.tgz"

kubectl get --raw /readyz >/dev/null 2>&1 || { echo "cluster fora do ar: rode scripts/lab/cluster.sh up" >&2; exit 2; }

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK:?}"' EXIT
# shellcheck source=scripts/lab/signing.sh
source "$ROOT/scripts/lab/signing.sh"

if [[ ! -s $CHART ]]; then
  mkdir -p "$(dirname "$CHART")"
  curl --silent --show-error --fail --location --retry 3 --max-time 120 --output "$CHART.parcial" \
    "https://kyverno.github.io/kyverno/kyverno-$CHART_VERSION.tgz"
  mv "$CHART.parcial" "$CHART"
fi
echo "$CHART_SHA256  $CHART" | sha256sum --check --quiet || { echo "hash do chart não confere" >&2; exit 1; }

echo "### Kyverno (chart $CHART_VERSION)"
helm upgrade --install kyverno "$CHART" --namespace kyverno --create-namespace \
  --values kyverno/lab/values.yaml --wait --timeout 5m >/dev/null
kubectl --namespace kyverno rollout status deployment/kyverno-admission-controller --timeout=180s

echo "### Regras nativas, que não dependem do Kyverno"
python3 -B kyverno/native/build.py --check
kubectl apply --kustomize kyverno/native

echo "### Políticas"
kubectl apply --kustomize kyverno/policies
ensure_signing_key
apply_signature_policy
for kind in validatingpolicies imagevalidatingpolicies; do
  kubectl wait "$kind.policies.kyverno.io" --all --for=jsonpath='{.status.conditionStatus.ready}'=true --timeout=120s
done
