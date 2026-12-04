#!/usr/bin/env bash
# Executa os scanners e grava os relatórios que o gate lê. É o mesmo script no computador e no CI.
# Uso: security/scripts/scan.sh source <pasta-de-saída>                   as quatro varreduras do código
#      security/scripts/scan.sh secrets|code|config <pasta-de-saída>      só uma delas
#      security/scripts/scan.sh dependencies <pasta-de-saída> [projeto]   as bibliotecas do produto ou de outro projeto
#      security/scripts/scan.sh image <pasta-de-saída> <imagem>
#
# Este script só coleta: achado não é erro aqui, quem decide é o gate. Falha de scanner é erro e interrompe tudo.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
SEMGREP_VERSION=1.187.0
MAVEN_LIST=org.apache.maven.plugins:maven-dependency-plugin:3.10.0:list
export TRIVY_CACHE_DIR="${TRIVY_CACHE_DIR:-$ROOT/.tools/trivy-cache}"
export TRIVY_DISABLE_VEX_NOTICE=true

stage=${1:?informe source, secrets, code, dependencies, config ou image}
out=${2:?informe a pasta de saída}
mkdir -p "$out"
out="$(cd "$out" && pwd)"
cd "$ROOT"

# scan_dependencies <pasta com o pom> <pasta varrida> [opções do Trivy]
# O Trivy lê os POMs do cache do Maven. Sem esse cache, ele busca cada POM na internet. Se for bloqueado, para; mas, se a
# conexão falhar, pode terminar sem erro e com uma lista incompleta. Por isso, o Maven resolve tudo antes, e o
# relatório só é mantido se tiver todas as dependências.
scan_dependencies() {
  local project=$1 target=$2 report="$out/trivy-dependencies.json" list
  shift 2
  rm -f "$report"
  list="$(mktemp)"
  echo "== Maven (resolve as dependências)"
  mvn -q -B -ntp -f "$project/pom.xml" "$MAVEN_LIST" -DincludeScope=runtime "-DoutputFile=$list"
  echo "== Trivy (dependências)"
  trivy fs --quiet --scanners vuln --list-all-pkgs --format json --output "$report" "$@" "$target"
  if ! python3 security/gate/dependencies.py "$list" "$report"; then
    rm -f "$report" "$list"
    return 1
  fi
  rm -f "$list"
}

scan_product_dependencies() {
  # fixtures são inseguras de propósito e ficam fora da varredura do produto
  scan_dependencies application . --skip-dirs security/fixtures --skip-dirs .tools --skip-dirs .delegacao \
    --skip-dirs '**/.venv' --skip-dirs '**/.terraform' --skip-dirs '**/.tfcache' --skip-dirs '**/target'
}

scan_secrets() {
  rm -f "$out/gitleaks.json"
  echo "== Gitleaks (todo o histórico)"
  gitleaks git --no-banner --redact --exit-code 0 --report-format json --report-path "$out/gitleaks.json" .
}

scan_code() {
  rm -f "$out/semgrep.json"
  echo "== Semgrep"
  uv tool run --quiet --python 3.13 --from "semgrep==$SEMGREP_VERSION" semgrep scan --metrics=off --disable-version-check \
    --quiet --json --output "$out/semgrep.json" \
    --config security/scanners/semgrep --config p/java --config p/python --config p/owasp-top-ten \
    --config p/github-actions --exclude security/fixtures --exclude .delegacao --exclude .tools .
}

scan_config() {
  rm -f "$out/trivy-config.json"
  echo "== Trivy (Dockerfile, Kubernetes e Terraform)"
  # Analisa os manifests montados, como vão para o cluster. Um patch solto do Kustomize não tem o contexto completo:
  # geraria alarme falso e poderia esconder uma configuração insegura que só aparece no resultado final.
  local stage
  stage="$(mktemp -d)"
  mkdir -p "$stage"/{application,ai-security-intelligence,kubernetes}
  cp application/Dockerfile "$stage/application/"
  cp ai-security-intelligence/Dockerfile "$stage/ai-security-intelligence/"
  kubectl kustomize kubernetes/overlays/dev > "$stage/kubernetes/dev.yaml"
  (cd infrastructure && tar -cf - --exclude=.tfcache --exclude=.terraform aws) | tar -xf - -C "$stage"
  (cd "$stage" && trivy config --quiet --format json --output "$out/trivy-config.json" .)
  rm -rf "$stage"
}

scan_source() {
  # nenhum relatório antigo pode sobrar se uma das varreduras falhar
  rm -f "$out"/{gitleaks,semgrep,trivy-dependencies,trivy-config}.json
  scan_secrets
  scan_code
  scan_product_dependencies
  scan_config
}

scan_image() {
  local image=${1:?informe a imagem}
  rm -f "$out/trivy-image.json" "$out/sbom.cdx.json"
  echo "== Trivy (imagem)"
  trivy image --quiet --scanners vuln,secret,misconfig --image-config-scanners misconfig \
    --format json --output "$out/trivy-image.json" "$image"
  echo "== SBOM CycloneDX"
  trivy image --quiet --format cyclonedx --output "$out/sbom.cdx.json" "$image"
}

case $stage in
  source) scan_source ;;
  secrets) scan_secrets ;;
  code) scan_code ;;
  dependencies) if [[ -n ${3:-} ]]; then scan_dependencies "$3" "$3"; else scan_product_dependencies; fi ;;
  config) scan_config ;;
  image) scan_image "${3:-}" ;;
  *) echo "etapa desconhecida: $stage" >&2; exit 2 ;;
esac
