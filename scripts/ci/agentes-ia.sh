#!/usr/bin/env bash
# Passos do workflow agentes-ia.yml. Relatórios e arquivos do PR são lidos como dados: nada daqui executa código do PR.
# Uso: scripts/ci/agentes-ia.sh target|inputs|agents|comment
# Ambiente: PR, GITHUB_*, RUNNER_TEMP e GH_TOKEN; SHA e RUN depois de "target"; FOUNDRY_ENDPOINT em "agents".
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
WORK="$RUNNER_TEMP/agentes"
REPO_URL="$GITHUB_SERVER_URL/$GITHUB_REPOSITORY"
mkdir -p "$WORK"

review() { (cd "$ROOT/ai-security-intelligence" && PYTHONPATH=. uv run --quiet --frozen python scripts/pr_review.py "$@"); }
fail() { echo "::error title=Agentes de IA::$1" >&2; exit 1; }

# Commit e execução do CI cujos relatórios serão lidos.
target() {
  local sha run
  [[ $PR =~ ^[0-9]+$ ]] || fail "número de PR inválido"
  if [[ $GITHUB_EVENT_NAME == pull_request ]]; then
    # chamado pelo próprio CI: os relatórios são os desta execução
    sha="$EVENT_SHA"
    run="$GITHUB_RUN_ID"
  else
    gh api "repos/$GITHUB_REPOSITORY/pulls/$PR" > "$WORK/pr.json"
    # PR de fork fica de fora: o código dele nunca passou pelo CI com acesso aos agentes
    sha="$(jq -r --arg repo "$GITHUB_REPOSITORY" 'select(.head.repo.full_name == $repo) | .head.sha' "$WORK/pr.json")"
    [[ $sha =~ ^[0-9a-f]{40}$ ]] || fail "o PR $PR não existe ou vem de um fork"
    run="$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/ci.yml/runs?head_sha=$sha&event=pull_request&status=completed&per_page=1" \
      --jq '.workflow_runs[0].id // empty')"
  fi
  [[ $sha =~ ^[0-9a-f]{40}$ && $run =~ ^[0-9]+$ ]] || fail "o commit do PR $PR ainda não tem execução completa do CI"
  echo "PR #$PR, commit $sha, execução do CI $REPO_URL/actions/runs/$run"
  { echo "sha=$sha"; echo "run=$run"; } >> "$GITHUB_OUTPUT"
}

# Baixa os relatórios do CI e os arquivos de infraestrutura alterados, e monta a entrada de cada agente.
inputs() {
  mkdir -p "$WORK/ci" "$WORK/alterados"
  # sem relatório, o comentário diz o que faltou
  gh run download "$RUN" --repo "$GITHUB_REPOSITORY" --dir "$WORK/ci" --pattern 'security-*' \
    || echo "::warning title=Agentes de IA::os relatórios do CI não foram baixados"
  gh api --paginate "repos/$GITHUB_REPOSITORY/pulls/$PR/files" \
    --jq '.[] | select(.status != "removed") | .filename' > "$WORK/arquivos.txt"
  # select só devolve caminhos simples, sem "..", que podem ir direto na URL
  review select --files "$WORK/arquivos.txt" > "$WORK/escolhidos.txt"
  local path
  while IFS= read -r path; do
    mkdir -p "$WORK/alterados/$(dirname "$path")"
    gh api "repos/$GITHUB_REPOSITORY/contents/$path?ref=$SHA" -H 'Accept: application/vnd.github.raw' \
      > "$WORK/alterados/$path"
  done < "$WORK/escolhidos.txt"
  review prepare --reports "$WORK/ci" --changed "$WORK/alterados" --files "$WORK/arquivos.txt" \
    --input "$WORK/entrada" --context "$WORK/contexto.json" | tee -a "$GITHUB_OUTPUT"
}

# Chama os agentes no Foundry. Uma falha aqui vira aviso: o comentário explica, e a decisão do gate não muda.
agents() {
  : "${FOUNDRY_ENDPOINT:?falta o segredo FOUNDRY_ENDPOINT}"
  # limites menores que os do serviço: no CI, cada PR tem no máximo duas tentativas por agente
  export PAYNORTE_AI_MAX_ATTEMPTS=2 PAYNORTE_AI_MAX_OUTPUT_TOKENS=8000 PAYNORTE_AI_DOCS_ENABLED=false
  (cd "$ROOT/ai-security-intelligence" &&
    uv run --quiet --frozen python scripts/demo.py --endpoint "$FOUNDRY_ENDPOINT" --input "$WORK/entrada" \
      --output "$WORK/comentario/respostas") \
    || echo "::warning title=Agentes de IA::algum agente não respondeu; o comentário mostra qual"
}

# Escreve o comentário e o resultado de cada agente: nos nomes das etapas, nos avisos e no resumo do job.
# As respostas e a trilha de auditoria vão junto no artefato.
comment() {
  local extra=()
  if [[ -n ${UNAVAILABLE:-} ]]; then extra=(--unavailable "$UNAVAILABLE"); fi
  review comment --context "$WORK/contexto.json" --results "$WORK/comentario/respostas" --pr "$PR" --sha "$SHA" \
    --repository "$REPO_URL" --ci-url "$REPO_URL/actions/runs/$RUN" \
    --agents-url "$REPO_URL/actions/runs/$GITHUB_RUN_ID" "${extra[@]}" --login "${LOGIN:-skipped}" \
    --output "$WORK/comentario/comentario.md" --summary "$GITHUB_STEP_SUMMARY" --outputs "$GITHUB_OUTPUT"
}

case "${1:-}" in
  target | inputs | agents | comment) "$1" ;;
  *) fail "uso: $0 target|inputs|agents|comment" ;;
esac
