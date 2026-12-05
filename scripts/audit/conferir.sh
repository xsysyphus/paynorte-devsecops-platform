#!/usr/bin/env bash
# Confere a amostra de evidências: o hash de cada arquivo, se há arquivo fora do manifesto e o resultado de cada teste do
# laboratório. Termina com erro se qualquer uma dessas conferências falhar.
# Uso: scripts/audit/conferir.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT/docs/auditoria/amostra"

echo "### Hashes"
sha256sum --check --strict SHA256SUMS

echo
echo "### Arquivos fora do manifesto"
extra="$(comm -13 <(awk '{print $2}' SHA256SUMS | sort) <(find . -type f ! -name SHA256SUMS | sed 's#^\./##' | sort))"
if [[ -n $extra ]]; then
  echo "$extra"
  echo "há arquivos sem hash no manifesto" >&2
  exit 1
fi
echo "nenhum"

echo
echo "### Testes do laboratório (os hashes conferem; isto confere o resultado)"
status=0
for file in laboratorio-aws/*.json laboratorio-local/*.json; do
  jq --raw-output --arg file "$file" \
    '"\($file): \([.checks[] | select(.ok)] | length) de \(.total) no commit \(.commit[0:7])"' "$file"
  jq --exit-status '.passed == true and .total == (.checks | length) and all(.checks[]; .ok)' "$file" >/dev/null \
    || { echo "  reprovado" >&2; status=1; }
done
exit "$status"
