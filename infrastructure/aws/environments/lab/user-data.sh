#!/bin/bash
# Primeira inicialização: Docker e ferramentas de base, todos do repositório do Amazon Linux, que fica no S3 da região.
# O laboratório em si é instalado depois, por scripts/lab/aws.sh setup.
set -euo pipefail

dnf install --assumeyes --quiet docker git jq tar gzip python3.12 zstd
systemctl enable --now docker

# o Kind roda muitos processos que observam arquivos
cat > /etc/sysctl.d/90-kind.conf <<'SYSCTL'
fs.inotify.max_user_watches = 524288
fs.inotify.max_user_instances = 512
SYSCTL
sysctl --system >/dev/null

# os scripts do laboratório usam o python3 do PATH; o do sistema (3.9) continua com o dnf
ln -sf /usr/bin/python3.12 /usr/local/bin/python3

# quem opera o laboratório; quem entra pelo Session Manager usa: sudo -iu paynorte
id paynorte >/dev/null 2>&1 || useradd --create-home --groups docker paynorte
install --directory --owner paynorte --group paynorte --mode 0700 /home/paynorte/paynorte
