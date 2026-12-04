#!/usr/bin/env bash
# Funções comuns dos testes do laboratório. Quem carrega este arquivo define antes a pasta temporária WORK e o COMMIT.

CHECKS="${WORK:?}/checks.jsonl"
: > "$CHECKS"

# check <título> <esperado, como expressão regular> <obtido>
check() {
  local ok=false
  [[ $3 =~ ^($2)$ ]] && ok=true
  jq -nc --arg title "$1" --arg expected "$2" --arg actual "$3" --argjson ok "$ok" \
    '{title: $title, expected: $expected, actual: $actual, ok: $ok}' >> "$CHECKS"
  if [[ $ok == true ]]; then echo "ok     $1 ($3)"; else echo "FALHOU $1: esperado $2, obtido $3"; fi
}

# finish <arquivo>: grava o resultado e só termina com sucesso se houve verificações e todas passaram
finish() {
  mkdir -p "$(dirname "$1")"
  jq --slurp --arg commit "${COMMIT:?}" \
    '{commit: $commit, passed: (length > 0 and all(.ok)), total: length, checks: .}' "$CHECKS" > "$1"
  echo "### $(jq -r '"\([.checks[] | select(.ok)] | length) de \(.total) verificações passaram"' "$1")"
  jq -e '.passed' "$1" >/dev/null
}
