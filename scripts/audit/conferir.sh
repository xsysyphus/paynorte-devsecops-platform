#!/usr/bin/env bash
# Confere a amostra de evidências: o hash de cada arquivo e o resultado de cada teste do laboratório.
# Uso: scripts/audit/conferir.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT/docs/auditoria/amostra"

echo "### Hashes"
sha256sum --check --strict SHA256SUMS

echo
echo "### Testes do laboratório"
for file in laboratorio-aws/*.json; do
  jq --raw-output --arg file "$file" \
    '"\($file): \([.checks[] | select(.ok)] | length) de \(.total) no commit \(.commit[0:7])" + (if .passed then "" else ", COM FALHA" end)' \
    "$file"
done
