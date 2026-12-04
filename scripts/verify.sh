#!/usr/bin/env bash
# Verificações do projeto. O CI chama este mesmo script, então o resultado local vale para o pipeline.
# Uso: scripts/verify.sh [app|ai|gate|policies|manifests|observability|terraform|workflows ...]
#      sem argumento, roda tudo e para no primeiro erro
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
cd "$ROOT"
export PYTHONDONTWRITEBYTECODE=1
K8S_VERSION=1.36.0
CRDS='https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json'

# usa as versões fixadas no uv.lock do serviço de IA também para testar o gate e as políticas
py() { uv run --quiet --frozen --project ai-security-intelligence "$@"; }

verify_app() { (cd application && mvn -B -ntp verify); }

verify_ai() {
  (
    cd ai-security-intelligence
    uv run --quiet --frozen ruff format --check .
    uv run --quiet --frozen ruff check .
    uv run --quiet --frozen mypy
    uv run --quiet --frozen pytest
    # falha se a definição de um agente mudou e não foi publicada
    uv run --quiet --frozen python -m paynorte_ai.provision --check
  )
}

verify_gate() {
  py ruff check security
  py pytest -q -p no:cacheprovider --rootdir=security/gate security/gate/tests
}

verify_policies() {
  py ruff check kyverno
  python3 kyverno/native/build.py --check
  py pytest -q -p no:cacheprovider --rootdir=kyverno kyverno/tests
}

verify_manifests() {
  local overlay
  for overlay in kubernetes/overlays/*/ observability argocd/projects argocd/applications kyverno/native; do
    echo "== $overlay"
    kubectl kustomize "$overlay" |
      kubeconform -strict -summary -kubernetes-version "$K8S_VERSION" -schema-location default -schema-location "$CRDS" -
  done
}

verify_observability() {
  promtool check config --syntax-only observability/prometheus/prometheus.yaml
  promtool check rules observability/prometheus/rules/*.yaml
  promtool test rules observability/prometheus/tests/*.yaml
  amtool check-config observability/alertmanager/alertmanager.yaml
  (cd observability && python3 -m unittest discover -s tests)
}

verify_terraform() {
  terraform fmt -check -recursive infrastructure/aws
  export TF_PLUGIN_CACHE_DIR="${TF_PLUGIN_CACHE_DIR:-$ROOT/infrastructure/aws/.tfcache}"
  mkdir -p "$TF_PLUGIN_CACHE_DIR"
  # os módulos não têm arquivo de lock. Sem isto, cada init baixa e regrava o provider, e falha com "text file busy"
  # se outro processo o estiver usando
  export TF_PLUGIN_CACHE_MAY_BREAK_DEPENDENCY_LOCK_FILE=1
  local dir work lock
  for dir in infrastructure/aws/modules/*/ infrastructure/aws/environments/*/; do
    [[ -f $dir/versions.tf ]] || continue
    echo "== $dir"
    work="$(mktemp -d)"
    lock=()
    if [[ $dir == */environments/* ]]; then
      # no ambiente, o provider precisa ser exatamente o do lock: se ele faltar ou não servir, a verificação falha
      lock=(-lockfile=readonly)
    fi
    TF_DATA_DIR="$work" terraform -chdir="$dir" init -backend=false -input=false -no-color "${lock[@]}" >/dev/null
    TF_DATA_DIR="$work" terraform -chdir="$dir" validate -no-color
    if compgen -G "$dir/tests/*.tftest.hcl" >/dev/null; then
      TF_DATA_DIR="$work" terraform -chdir="$dir" test -no-color | tail -1
    fi
    rm -rf "$work"
    # só os ambientes versionam o arquivo de lock
    if [[ $dir == */modules/* ]]; then rm -f "$dir/.terraform.lock.hcl"; fi
  done
}

verify_workflows() {
  actionlint
  # toda action externa precisa do SHA completo, e todo workflow começa sem permissão nenhuma
  if grep -rnE '^\s*(- )?uses:' .github | grep -vE 'uses: (\./|[A-Za-z0-9._/-]+@[0-9a-f]{40} # v[0-9])'; then
    echo "action sem SHA completo" >&2
    return 1
  fi
  local file
  for file in .github/workflows/*.yml; do
    grep -qx 'permissions: {}' "$file" || { echo "$file: falta 'permissions: {}' no topo" >&2; return 1; }
    if grep -nE '^\s*(pull_request_target|workflow_run):' "$file"; then
      echo "$file: gatilho proibido, pode executar código de fork com acesso a segredos" >&2
      return 1
    fi
  done
  for file in scripts/*.sh scripts/*/*.sh security/scripts/*.sh; do bash -n "$file"; done
}

ALL=(workflows gate manifests policies observability terraform ai app)
[[ $# -gt 0 ]] || set -- "${ALL[@]}"
for target in "$@"; do
  declare -F "verify_$target" >/dev/null || { echo "verificação desconhecida: $target" >&2; exit 2; }
done
for target in "$@"; do
  echo "### $target"
  "verify_$target"
done
echo "### verificações concluídas: $*"
