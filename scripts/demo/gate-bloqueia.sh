#!/usr/bin/env bash
# Demonstra o bloqueio real: a mesma varredura do projeto, trocando só o alvo das dependências pela fixture
# vulnerável. Termina com sucesso apenas se o gate aprovar o projeto, bloquear a fixture e citar o CVE esperado.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/scripts/env.sh"
cd "$ROOT"
export TRIVY_CACHE_DIR="${TRIVY_CACHE_DIR:-$ROOT/.tools/trivy-cache}"
EXPECTED_CVE=CVE-2024-1597
OUT="${1:-$ROOT/evidence/gate}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$OUT"
COMMIT="$(git rev-parse HEAD)"

gate() {
  python3 security/gate/gate.py --stage source --reports "$WORK" --commit "$COMMIT" --output "$OUT/$1.json"
}

echo "### 1. Projeto real"
security/scripts/scan.sh source "$WORK" >"$WORK/scan.log" 2>&1 || { cat "$WORK/scan.log" >&2; exit 1; }
gate projeto-aprovado

echo "### 2. Mesmo projeto, com a dependência vulnerável da fixture"
security/scripts/scan.sh dependencies "$WORK" security/fixtures/vulnerable-dependency \
  > "$WORK/fixture.log" 2>&1 || { cat "$WORK/fixture.log" >&2; exit 1; }
code=0
gate fixture-bloqueada || code=$?

if [[ $code -ne 1 ]]; then
  echo "ERRO: esperava bloqueio por achado (código 1), recebi $code" >&2
  exit 1
fi
if ! jq -e --arg cve "$EXPECTED_CVE" 'any(.blocked[]; .id == $cve)' "$OUT/fixture-bloqueada.json" >/dev/null; then
  echo "ERRO: $EXPECTED_CVE não está entre os bloqueios" >&2
  exit 1
fi
echo "### Comprovado: projeto aprovado (código 0) e fixture bloqueada (código 1) por $EXPECTED_CVE"
