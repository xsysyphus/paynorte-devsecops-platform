#!/usr/bin/env bash
# Argo CD no laboratório: instala, publica commits no Git local e acompanha a sincronização.
# Uso: scripts/lab/argocd.sh install             (antes: scripts/lab/cluster.sh up e scripts/lab/kyverno.sh)
#      scripts/lab/argocd.sh promote <digest>    (exige a assinatura do laboratório)
#      scripts/lab/argocd.sh rollback <commit>   (novo commit com o estado do commit escolhido; exige a assinatura)
#      scripts/lab/argocd.sh wait                (espera tudo ficar igual ao último commit publicado)
#      scripts/lab/argocd.sh status
#
# O Git do laboratório contém só os manifests e as políticas do commit atual, mais o digest promovido. Ele fica em
# lab-secrets/gitops, fora deste repositório. O histórico só avança: nenhum commit publicado é reescrito.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
cd "$ROOT"
SECRETS="$ROOT/lab-secrets"
GITOPS="$SECRETS/gitops"
export KUBECONFIG="$SECRETS/kubeconfig"

VERSION=v3.6.3
MANIFEST_SHA256=22b404352546b3bd000cd8354de793e8ca748fc8f3b2798cefe397dc4cafef27
MANIFEST="$ROOT/.tools/manifests/argocd-$VERSION.yaml"
PUBLIC_REPO=https://github.com/xsysyphus/paynorte-devsecops-platform.git
LAB_REPO=git://lab-git.argocd.svc.cluster.local/paynorte.git
PUSH_IMAGE=localhost:5001/paynorte-payments-api
IMAGE=paynorte-registry.localhost:5000/paynorte-payments-api
APPLICATIONS=(admission-native kyverno-policies payments-api-dev observability)
ARGO=(kubectl --namespace argocd)

kubectl get --raw /readyz >/dev/null 2>&1 || { echo "cluster fora do ar: rode scripts/lab/cluster.sh up" >&2; exit 2; }
WORK="$(mktemp -d)"
trap 'rm -rf "${WORK:?}"' EXIT

fetch_manifest() {
  if [[ ! -s $MANIFEST ]]; then
    mkdir -p "$(dirname "$MANIFEST")"
    curl --silent --show-error --fail --location --retry 3 --max-time 120 --output "$MANIFEST.parcial" \
      "https://raw.githubusercontent.com/argoproj/argo-cd/$VERSION/manifests/install.yaml"
    mv "$MANIFEST.parcial" "$MANIFEST"
  fi
  echo "$MANIFEST_SHA256  $MANIFEST" | sha256sum --check --quiet || { echo "hash do manifesto não confere" >&2; exit 1; }
}

lab_git() { git -C "$GITOPS" -c user.name=laboratorio -c user.email=laboratorio@paynorte.example -c commit.gpgsign=false "$@"; }

# Se a cópia local sumiu, recupera o histórico que está no cluster.
open_gitops() {
  [[ -d $GITOPS/.git ]] && return 0
  git init --quiet --initial-branch=main "$GITOPS"
  if "${ARGO[@]}" exec deployment/lab-git -- git -C /srv/git/paynorte.git rev-parse --verify --quiet main >/dev/null 2>&1; then
    "${ARGO[@]}" exec deployment/lab-git -- git -C /srv/git/paynorte.git bundle create --quiet - main > "$WORK/current.bundle"
    lab_git pull --quiet "$WORK/current.bundle" main
  fi
}

# publish <mensagem>: registra e envia ao cluster. Sem "+main:main", o Git recusa reescrever o histórico.
publish() {
  lab_git add --all
  lab_git diff --cached --quiet || lab_git commit --quiet --message "$1"
  lab_git bundle create --quiet "$WORK/update.bundle" main
  "${ARGO[@]}" exec --stdin deployment/lab-git -- sh -ec \
    'cat > /tmp/update.bundle; git -C /srv/git/paynorte.git fetch --quiet /tmp/update.bundle main:main; rm /tmp/update.bundle' \
    < "$WORK/update.bundle"
  echo "commit publicado no Git do laboratório: $(lab_git rev-parse --short HEAD) ($1)"
}

wait_applications() {
  local revision application state deadline=$((SECONDS + 420))
  revision="$(lab_git rev-parse HEAD)"
  for application in "${APPLICATIONS[@]}"; do
    "${ARGO[@]}" annotate application "$application" argocd.argoproj.io/refresh=normal --overwrite >/dev/null
    while true; do
      state="$("${ARGO[@]}" get application "$application" --output json | jq -r '"\(.status.sync.status) \(.status.health.status) \(.status.sync.revision)"')"
      [[ $state == "Synced Healthy $revision" ]] && break
      if ((SECONDS > deadline)); then
        echo "ERRO: $application não sincronizou: $state" >&2
        "${ARGO[@]}" get application "$application" --output json \
          | jq -r '(.status.conditions[]?.message), (.status.operationState.message // empty)' >&2
        return 1
      fi
      sleep 3
    done
    echo "$application: Synced, Healthy, commit ${revision:0:7}"
  done
}

require_signature() {
  cosign verify --key "$SECRETS/cosign.pub" --insecure-ignore-tlog=true "$PUSH_IMAGE@$1" >/dev/null 2>&1 && return 0
  echo "promoção recusada: a imagem não tem a assinatura do laboratório" >&2
  exit 1
}

promote() {
  local digest=${1:-}
  [[ $digest =~ ^sha256:[0-9a-f]{64}$ && $digest != sha256:0000000000* ]] || { echo "informe o digest da imagem" >&2; exit 2; }
  if [[ -n "$(git status --porcelain -- kubernetes kyverno observability)" ]]; then
    echo "há mudanças sem commit nos manifests, nas políticas ou na observabilidade" >&2
    exit 2
  fi
  require_signature "$digest"
  open_gitops
  rm -rf "${GITOPS:?}/kubernetes" "${GITOPS:?}/kyverno" "${GITOPS:?}/observability"
  git archive HEAD kubernetes kyverno/native kyverno/policies observability | tar -x -C "$GITOPS"
  python3 -B scripts/lab/set_digest.py "$GITOPS/kubernetes/overlays/dev/kustomization.yaml" "$IMAGE" "$digest"
  kubectl kustomize "$GITOPS/kubernetes/overlays/dev" >/dev/null
  publish "chore(dev): promove payments-api ${digest:7:12}"
}

# Desfazer sempre o último commit é perigoso: na segunda vez, desfaz o próprio rollback e traz o problema de volta.
# Por isso, o destino é sempre explícito.
rollback() {
  local target digest
  open_gitops
  target="$(lab_git rev-parse --verify --quiet "${1:?informe o commit de destino}^{commit}")" \
    || { echo "commit desconhecido: $1" >&2; exit 2; }
  lab_git merge-base --is-ancestor "$target" HEAD || { echo "o commit não faz parte do histórico publicado" >&2; exit 2; }
  digest="$(lab_git show "$target:kubernetes/overlays/dev/kustomization.yaml" \
    | sed -nE 's/^    digest: (sha256:[0-9a-f]{64})$/\1/p')"
  require_signature "$digest"
  # traz os arquivos daquele commit sem mover o histórico: o rollback vira um commit novo
  lab_git read-tree -u --reset "$target"
  publish "revert: volta ao estado de ${target:0:7}"
}

# A senha do Grafana nasce aqui, fica em lab-secrets e nunca passa pelo Git nem pelo terminal.
grafana_secret() {
  local file="$SECRETS/grafana-admin-password"
  [[ -s $file ]] || openssl rand -base64 24 | tr -d '\n' > "$file"
  kubectl create namespace observability --dry-run=client --output yaml | kubectl apply --filename - >/dev/null
  kubectl --namespace observability create secret generic grafana-admin --from-file=password="$file" \
    --dry-run=client --output yaml | kubectl apply --filename - >/dev/null
}

install() {
  local digest
  digest="$(kubectl --namespace paynorte-dev get deployment payments-api \
    --output jsonpath='{.spec.template.spec.containers[0].image}')"
  echo "### Argo CD $VERSION"
  fetch_manifest
  cp argocd/lab/*.yaml "$WORK/"
  cp "$MANIFEST" "$WORK/install.yaml"
  kubectl create namespace argocd --dry-run=client --output yaml | kubectl apply --filename - >/dev/null
  kubectl kustomize "$WORK" | kubectl apply --server-side --force-conflicts --filename - >/dev/null
  for workload in deployment/argocd-redis deployment/argocd-repo-server deployment/argocd-server \
    statefulset/argocd-application-controller deployment/lab-git; do
    "${ARGO[@]}" rollout status "$workload" --timeout=300s
  done

  echo "### Git do laboratório"
  promote "${digest##*@}"

  echo "### Projetos e aplicações"
  grafana_secret
  for file in argocd/projects/{dev,platform,observability}.yaml argocd/applications/{dev,platform,observability}.yaml; do
    grep -qF "$PUBLIC_REPO" "$file" || { echo "repositório inesperado em $file" >&2; exit 1; }
    sed "s#$PUBLIC_REPO#$LAB_REPO#" "$file" | kubectl apply --filename -
  done
  wait_applications
}

show_status() {
  "${ARGO[@]}" get applications --output custom-columns='APLICAÇÃO:.metadata.name,SINCRONIZAÇÃO:.status.sync.status,SAÚDE:.status.health.status,COMMIT:.status.sync.revision'
}

# com "&&", o bash ignoraria os erros dentro da primeira função; por isso, os comandos ficam separados por ";"
case ${1:-} in
  install) install ;;
  promote) promote "${2:-}"; wait_applications ;;
  rollback) rollback "${2:-}"; wait_applications ;;
  wait) open_gitops; wait_applications ;;
  status) show_status ;;
  # só para o teste: publica o que estiver em lab-secrets/gitops, como alguém que burla a promoção
  publish-sem-conferir) open_gitops; publish "${2:?mensagem}" ;;
  *) echo "uso: $0 install | promote <digest> | rollback <commit> | wait | status" >&2; exit 2 ;;
esac
