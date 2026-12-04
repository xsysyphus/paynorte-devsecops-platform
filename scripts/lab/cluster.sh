#!/usr/bin/env bash
# Laboratório local: registro de imagens, cluster Kind de um nó e a API no ambiente dev.
# Uso: scripts/lab/cluster.sh up
#      scripts/lab/cluster.sh start   (religa o que já existe, por exemplo depois de reiniciar o PC, sem reconstruir nada)
#      scripts/lab/cluster.sh status
#      scripts/lab/cluster.sh down --confirmar   (apaga o cluster, o registro e os dados do laboratório)
#
# O kubeconfig e as chaves ficam em lab-secrets/, fora do Git. O ~/.kube não é lido nem alterado.
# O digest da imagem local só entra numa cópia temporária: os arquivos do Git não mudam.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
cd "$ROOT"

CLUSTER=paynorte
NODE="$CLUSTER-control-plane"
NAMESPACE=paynorte-dev
REGISTRY=paynorte-registry
# é o mesmo registro: PUSH_IMAGE é o endereço nesta máquina, e IMAGE é o endereço dentro do cluster.
# Com um nome .localhost, o Kyverno usa HTTP só neste registro, sem liberar registros inseguros em geral.
REGISTRY_ALIAS=paynorte-registry.localhost
PUSH_IMAGE=localhost:5001/paynorte-payments-api
IMAGE=$REGISTRY_ALIAS:5000/paynorte-payments-api
# Sem internet, no laboratório da AWS, as imagens vêm do espelho local, com o mesmo digest (scripts/lab/aws.sh).
MIRROR="${PAYNORTE_MIRROR:-}"
MIRROR_CONTAINER=paynorte-espelho
NODE_IMAGE=${MIRROR:+$MIRROR/docker.io/}kindest/node:v1.36.4@sha256:099e049362a1526b2db71494e1947aae99bd16290d7c895f2b7ea312e3cbfaed
REGISTRY_IMAGE=${MIRROR:+$MIRROR/}docker.io/library/registry:3@sha256:82f6ff4a7f982960c8aa51617fea3aabc485df6e55cce80d22deb1de36f1bc3c
MIN_FREE_MIB=3000
SECRETS="$ROOT/lab-secrets"
COMMAND="$*"
export KUBECONFIG="$SECRETS/kubeconfig"

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK:?}"' EXIT
# shellcheck source=scripts/lab/signing.sh
source "$ROOT/scripts/lab/signing.sh"

require_docker() {
  docker info >/dev/null 2>&1 && return 0
  echo "sem acesso ao Docker: esta sessão começou antes de o usuário entrar no grupo docker." >&2
  echo "No WSL, sem fechar nada, rode em uma sessão nova:" >&2
  echo "  wsl.exe -d \"\$WSL_DISTRO_NAME\" -u \"\$USER\" --cd \"\$PWD\" --exec scripts/lab/cluster.sh ${COMMAND}" >&2
  exit 2
}

cluster_exists() { kind get clusters 2>/dev/null | grep -qx "$CLUSTER"; }

# Só entra no cluster uma imagem que passou no scanner, no gate e nos testes de execução. A aprovação de um commit
# anterior continua valendo se nada do que ela conferiu mudou desde então: o código da API, a política, o gate e os testes.
APPROVAL_INPUTS=(application security/policies security/gate/gate.py scripts/lab/images.sh)

# approved_image <commit>: devolve o commit da imagem aprovada que vale para este commit, construindo se preciso
approved_image() {
  local commit=$1 result="$ROOT/evidence/images/resultado.json" approved
  approved="$(jq -r 'select(.passed == true) | .commit' "$result" 2>/dev/null || true)"
  if [[ -n $approved ]] && git cat-file -e "$approved^{commit}" 2>/dev/null \
    && git diff --quiet "$approved" "$commit" -- "${APPROVAL_INPUTS[@]}" \
    && docker image inspect "paynorte-payments-api:$approved" >/dev/null 2>&1; then
    echo "$approved"
    return 0
  fi
  echo "### A imagem deste commit ainda não foi aprovada: construindo e testando" >&2
  scripts/lab/images.sh >&2
  echo "$commit"
}

start_registry() {
  if ! docker inspect "$REGISTRY" >/dev/null 2>&1; then
    # só atende nesta máquina; o cluster chega nele pela rede do Kind
    docker run --detach --name "$REGISTRY" --publish 127.0.0.1:5001:5000 --cap-drop ALL \
      --security-opt no-new-privileges "$REGISTRY_IMAGE" >/dev/null
  fi
  docker start "$REGISTRY" >/dev/null
  for _ in $(seq 1 30); do
    curl --silent --fail --max-time 2 http://127.0.0.1:5001/v2/ >/dev/null && return 0
    sleep 1
  done
  echo "ERRO: o registro local não respondeu" >&2
  docker logs --tail 20 "$REGISTRY" >&2
  exit 1
}

start_cluster() {
  if cluster_exists; then
    docker start "$NODE" >/dev/null
    kind export kubeconfig --name "$CLUSTER" --kubeconfig "$KUBECONFIG" --quiet
  else
    local free
    free="$(awk '/^MemAvailable:/ { print int($2 / 1024) }' /proc/meminfo)"
    if ((free < MIN_FREE_MIB)); then
      echo "memória livre insuficiente: ${free} MiB, mínimo de ${MIN_FREE_MIB} MiB" >&2
      exit 2
    fi
    kind create cluster --name "$CLUSTER" --image "$NODE_IMAGE" --kubeconfig "$KUBECONFIG" --wait 180s
  fi
  if ! docker inspect "$REGISTRY" --format '{{json .NetworkSettings.Networks.kind}}' | grep -qF "\"$REGISTRY_ALIAS\""; then
    docker network disconnect kind "$REGISTRY" >/dev/null 2>&1 || true
    docker network connect --alias "$REGISTRY_ALIAS" kind "$REGISTRY"
  fi
  # alguns programas tratam .localhost como a própria máquina: o containerd usa o nome do container
  docker exec "$NODE" mkdir -p "/etc/containerd/certs.d/$REGISTRY_ALIAS:5000"
  printf '[host."http://%s:5000"]\n  capabilities = ["pull", "resolve"]\n' "$REGISTRY" \
    | docker exec --interactive "$NODE" cp /dev/stdin "/etc/containerd/certs.d/$REGISTRY_ALIAS:5000/hosts.toml"
  [[ -z $MIRROR ]] || use_mirror
  for _ in $(seq 1 60); do
    kubectl get --raw /readyz >/dev/null 2>&1 && break
    sleep 2
  done
  kubectl wait --for=condition=Ready "node/$NODE" --timeout=180s
}

# O containerd do nó busca cada registro de origem no espelho, que guarda as imagens com o caminho do registro na frente.
use_mirror() {
  local registry
  if ! docker inspect "$MIRROR_CONTAINER" --format '{{json .NetworkSettings.Networks.kind}}' | grep -qF "\"$MIRROR_CONTAINER\""; then
    docker network connect kind "$MIRROR_CONTAINER"
  fi
  for registry in $(docker exec "$MIRROR_CONTAINER" ls /var/lib/registry/docker/registry/v2/repositories); do
    # só os registros de origem; a imagem da API vai para o registro do laboratório, como no local
    [[ $registry == *.* ]] || continue
    docker exec "$NODE" mkdir -p "/etc/containerd/certs.d/$registry"
    printf '[host."http://%s:5000/v2/%s"]\n  capabilities = ["pull", "resolve"]\n  override_path = true\n' \
      "$MIRROR_CONTAINER" "$registry" \
      | docker exec --interactive "$NODE" cp /dev/stdin "/etc/containerd/certs.d/$registry/hosts.toml"
  done
}

# Publica só no registro local e devolve o digest que o registro guardou.
push_image() {
  local commit=$1 digest
  docker tag "paynorte-payments-api:$commit" "$PUSH_IMAGE:$commit"
  docker push --quiet "$PUSH_IMAGE:$commit" >/dev/null
  digest="$(curl --silent --fail --head \
    --header 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json' \
    "http://127.0.0.1:5001/v2/paynorte-payments-api/manifests/$commit" \
    | tr -d '\r' | awk 'tolower($1) == "docker-content-digest:" { print $2 }')"
  [[ $digest =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "ERRO: o registro não informou o digest" >&2; exit 1; }
  echo "$digest"
}

create_secrets() {
  # a senha só é criada uma vez: o banco guarda os dados com ela
  if ! kubectl --namespace "$NAMESPACE" get secret payments-api-db >/dev/null 2>&1; then
    printf 'payments' > "$WORK/username"
    openssl rand -hex 24 | tr -d '\n' > "$WORK/password"
    kubectl --namespace "$NAMESPACE" create secret generic payments-api-db \
      --from-file="$WORK/username" --from-file="$WORK/password" >/dev/null
  fi
  # a chave privada assina os tokens de teste e nunca entra no cluster
  if [[ ! -s "$SECRETS/jwt-private.pem" ]]; then
    openssl genpkey -quiet -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$SECRETS/jwt-private.pem"
  fi
  openssl pkey -in "$SECRETS/jwt-private.pem" -pubout -out "$WORK/public.pem"
  kubectl --namespace "$NAMESPACE" create configmap payments-api-jwt --from-file="$WORK/public.pem" \
    --dry-run=client --output yaml | kubectl apply --filename - >/dev/null
}

deploy_dev() {
  local digest=$1
  # depois que o Argo CD assume, ninguém mais faz deploy direto: a mudança entra por um commit
  if kubectl --namespace argocd get application payments-api-dev >/dev/null 2>&1; then
    scripts/lab/argocd.sh promote "$digest"
    return 0
  fi
  cp -r kubernetes "$WORK/kubernetes"
  python3 -B scripts/lab/set_digest.py "$WORK/kubernetes/overlays/dev/kustomization.yaml" "$IMAGE" "$digest"
  kubectl kustomize "$WORK/kubernetes/overlays/dev" > "$WORK/dev.yaml"
  kubectl apply --filename kubernetes/overlays/dev/namespace.yaml
  create_secrets
  kubectl apply --filename "$WORK/dev.yaml"
  kubectl --namespace "$NAMESPACE" rollout status statefulset/postgres --timeout=300s
  kubectl --namespace "$NAMESPACE" rollout status deployment/payments-api --timeout=300s
}

# Só lê o cluster pelo kubectl: não precisa de acesso ao Docker.
show_status() {
  if [[ ! -s $KUBECONFIG ]] || ! kubectl get --raw /readyz --request-timeout=10s >/dev/null 2>&1; then
    echo "o cluster $CLUSTER não existe ou está desligado" >&2
    return 1
  fi
  kubectl get nodes
  kubectl --namespace "$NAMESPACE" get pods --output wide
  echo "imagens em execução:"
  kubectl --namespace "$NAMESPACE" get pods \
    --output jsonpath='{range .items[*]}{.metadata.name}{"  "}{.status.containerStatuses[0].imageID}{"\n"}{end}'
}

up() {
  local commit approved digest
  mkdir -p "$SECRETS"
  chmod 700 "$SECRETS"
  if [[ -n "$(git status --porcelain -- application kubernetes)" ]]; then
    echo "há mudanças sem commit na aplicação ou nos manifests" >&2
    exit 2
  fi
  commit="$(git rev-parse HEAD)"
  approved="$(approved_image "$commit")"
  if [[ $approved != "$commit" ]]; then
    echo "imagem aprovada no commit ${approved:0:7}: a API, a política e os testes não mudaram desde então"
  fi
  echo "### Registro local"
  start_registry
  echo "### Cluster"
  start_cluster
  echo "### Imagem"
  digest="$(push_image "$approved")"
  echo "$IMAGE@$digest"
  echo "### Assinatura da imagem aprovada"
  ensure_signing_key
  sign_image "$PUSH_IMAGE@$digest" "$SECRETS/cosign.key" "$SECRETS/cosign-senha"
  cosign verify --key "$SECRETS/cosign.pub" --insecure-ignore-tlog=true "$PUSH_IMAGE@$digest" >/dev/null 2>&1
  echo "assinada e conferida"
  echo "### Aplicação no ambiente dev"
  deploy_dev "$digest"
  show_status
}

# Religa o registro e o cluster existentes. Não reconstrói imagens nem muda o que está implantado.
start() {
  cluster_exists || { echo "o cluster $CLUSTER não existe: rode $0 up" >&2; exit 2; }
  docker inspect "$REGISTRY" >/dev/null 2>&1 || { echo "o registro não existe: rode $0 up" >&2; exit 2; }
  start_registry
  start_cluster
  kubectl --namespace "$NAMESPACE" rollout status statefulset/postgres --timeout=300s
  kubectl --namespace "$NAMESPACE" rollout status deployment/payments-api --timeout=300s
  # com o registro desligado, o Kyverno não confere as assinaturas e o Argo CD não consegue comparar a API com o Git
  if kubectl --namespace argocd get application payments-api-dev >/dev/null 2>&1; then
    scripts/lab/argocd.sh wait
  fi
  show_status
}

down() {
  if [[ ${1:-} != --confirmar ]]; then
    echo "isso apaga o cluster, o registro e os dados do laboratório. Para continuar: $0 down --confirmar" >&2
    exit 2
  fi
  kind delete cluster --name "$CLUSTER" --kubeconfig "$KUBECONFIG"
  docker rm --force --volumes "$REGISTRY" >/dev/null 2>&1 || true
}

case ${1:-} in
  up) require_docker; up ;;
  start) require_docker; start ;;
  status) show_status ;;
  down) require_docker; down "${2:-}" ;;
  *) echo "uso: $0 up | start | status | down --confirmar" >&2; exit 2 ;;
esac
