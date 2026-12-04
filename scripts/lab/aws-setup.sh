#!/usr/bin/env bash
# Roda na máquina da AWS, como o usuário paynorte, chamado por scripts/lab/aws.sh setup.
# Baixa do bucket o que scripts/lab/aws.sh publish enviou, sobe o espelho de imagens e instala o laboratório.
# Uso: scripts/lab/aws-setup.sh <bucket de artefatos>
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
BUCKET="${1:?informe o bucket de artefatos}"
MIRROR=127.0.0.1:5002
MIRROR_CONTAINER=paynorte-espelho
MIRROR_DATA="$HOME/espelho"
MIRROR_CONFIG="$HOME/espelho.yml"

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK:?}"' EXIT

fetch() { aws s3 cp --only-show-errors "s3://$BUCKET/lab/$1" "$2"; }

echo "### Ferramentas fixadas do projeto"
fetch ferramentas.tar.gz "$WORK/ferramentas.tar.gz"
mkdir -p .tools
tar -xzf "$WORK/ferramentas.tar.gz" -C .tools

echo "### Espelho de imagens"
fetch espelho.sha256 "$WORK/espelho.sha256"
if ! cmp -s "$WORK/espelho.sha256" "$HOME/espelho.sha256"; then
  fetch espelho.tar "$WORK/espelho.tar"
  (cd "$WORK" && sha256sum --check --quiet espelho.sha256)
  docker rm --force "$MIRROR_CONTAINER" >/dev/null 2>&1 || true
  rm -rf "${MIRROR_DATA:?}"
  mkdir -p "$MIRROR_DATA"
  tar -xf "$WORK/espelho.tar" -C "$MIRROR_DATA"
  cp "$WORK/espelho.sha256" "$HOME/espelho.sha256"
fi
if ! docker inspect "$MIRROR_CONTAINER" >/dev/null 2>&1; then
  fetch registro.tar "$WORK/registro.tar"
  image="$(docker load --quiet --input "$WORK/registro.tar" | sed -nE 's/^Loaded image( ID)?: //p' | tail -1)"
  # só leitura: o espelho entrega o que veio do bucket e não aceita envio
  printf '%s\n' 'version: 0.1' 'log: {level: error}' \
    'storage: {filesystem: {rootdirectory: /var/lib/registry}, maintenance: {readonly: {enabled: true}}}' \
    'http: {addr: ":5000"}' > "$MIRROR_CONFIG"
  chmod 644 "$MIRROR_CONFIG"
  docker run --detach --name "$MIRROR_CONTAINER" --restart unless-stopped --user "$(id -u):$(id -g)" \
    --read-only --cap-drop ALL --security-opt no-new-privileges --tmpfs /tmp:size=16m \
    --volume "$MIRROR_DATA:/var/lib/registry:ro" --volume "$MIRROR_CONFIG:/etc/distribution/config.yml:ro" \
    --publish "$MIRROR:5000" "$image" >/dev/null
fi
for _ in $(seq 1 30); do
  curl --silent --fail --max-time 2 "http://$MIRROR/v2/" >/dev/null && break
  sleep 1
done
curl --silent --fail --max-time 2 "http://$MIRROR/v2/" >/dev/null || { echo "ERRO: o espelho não respondeu" >&2; exit 1; }

echo "### Imagem aprovada da API"
fetch aprovacao.tar.gz "$WORK/aprovacao.tar.gz"
rm -rf evidence/images
mkdir -p evidence/images
tar -xzf "$WORK/aprovacao.tar.gz" -C evidence/images
approved="$(jq -r 'select(.passed == true) | .commit' evidence/images/resultado.json)"
[[ $approved =~ ^[0-9a-f]{40}$ ]] || { echo "ERRO: a evidência não traz uma imagem aprovada" >&2; exit 1; }
docker pull --quiet "$MIRROR/paynorte/payments-api:$approved" >/dev/null
docker tag "$MIRROR/paynorte/payments-api:$approved" "paynorte-payments-api:$approved"
echo "paynorte-payments-api:${approved:0:7}"

# os comandos do laboratório, inclusive os da demonstração, passam a usar o espelho em toda sessão
grep -q '^export PAYNORTE_MIRROR=' "$HOME/.bashrc" || echo "export PAYNORTE_MIRROR=$MIRROR" >> "$HOME/.bashrc"
export PAYNORTE_MIRROR=$MIRROR

echo "### Laboratório"
source scripts/env.sh
if kind get clusters 2>/dev/null | grep -qx paynorte; then
  scripts/lab/cluster.sh start
else
  scripts/lab/cluster.sh up
  scripts/lab/kyverno.sh
  scripts/lab/argocd.sh install
fi
