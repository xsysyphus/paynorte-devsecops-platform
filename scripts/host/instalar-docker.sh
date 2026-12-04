#!/usr/bin/env bash
# Instala Docker Engine e buildx pelo apt do Ubuntu e libera o Docker para um usuário.
# Uso: sudo bash instalar-docker.sh [usuário]
# Idempotente. Não remove pacote, imagem, volume nem configuração existente.
#
# Atenção: quem está no grupo docker tem poder equivalente a root nesta máquina.
# É aceitável em uma estação de laboratório de usuário único; não faça isso em servidor.
set -euo pipefail

ALVO="${1:-${SUDO_USER:-}}"

if [[ $EUID -ne 0 ]]; then
  echo "rode com sudo: sudo bash $0" >&2
  exit 1
fi
if [[ -z "$ALVO" || "$ALVO" == "root" ]] || ! id "$ALVO" >/dev/null 2>&1; then
  echo "informe o usuário que vai usar o Docker: sudo bash $0 <usuário>" >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y --no-install-recommends docker.io docker-buildx iptables

systemctl enable --now docker
usermod -aG docker "$ALVO"

echo
echo "== conferência"
docker version --format 'Docker Engine {{.Server.Version}}'
docker buildx version
id -nG "$ALVO" | tr ' ' '\n' | grep -qx docker && echo "usuário $ALVO está no grupo docker"
echo "pronto: avise no chat que o Docker foi instalado."
