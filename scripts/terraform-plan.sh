#!/usr/bin/env bash
# Plan real de um ambiente da AWS, sem conta: só a identidade da conta (STS) é simulada. Nada é criado, e não existe apply.
# Uso: scripts/terraform-plan.sh <identity|dev|hml|prd> <pasta de saída>
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
PLAN="$ROOT/infrastructure/aws/plan"
PORTA=4599 # a mesma de plan_override.tf

ambiente="${1:?informe o ambiente: identity, dev, hml ou prd}"
saida="${2:?informe a pasta de saída}"
[[ -f "$PLAN/$ambiente.tfvars" ]] || { echo "ambiente desconhecido: $ambiente" >&2; exit 2; }
conta="$(sed -n 's/^account_id *= *"\([0-9]\{12\}\)"$/\1/p' "$PLAN/$ambiente.tfvars")"
[[ -n $conta ]] || { echo "$ambiente.tfvars precisa de account_id com 12 dígitos" >&2; exit 2; }
mkdir -p "$saida"
saida="$(cd "$saida" && pwd)"

# cópia de trabalho: o state local, o .terraform e os arquivos do plan nunca ficam no repositório
work="$(mktemp -d)"
sts=""
limpar() {
  [[ -n $sts ]] && kill "$sts" 2>/dev/null
  rm -rf "$work"
}
trap limpar EXIT
mkdir -p "$work/aws"
cp -r "$ROOT/infrastructure/aws/modules" "$ROOT/infrastructure/aws/environments" "$work/aws/"
dir="$work/aws/environments/$ambiente"
rm -rf "$dir/.terraform" "$dir"/*.tfstate*
cp "$PLAN/plan_override.tf" "$dir/"
cp "$PLAN/$ambiente.tfvars" "$dir/plan.auto.tfvars"

# nenhuma credencial real pode chegar ao provider. Os valores fictícios só servem para assinar as chamadas ao simulador
unset AWS_PROFILE AWS_SESSION_TOKEN AWS_ROLE_ARN AWS_WEB_IDENTITY_TOKEN_FILE AWS_CONFIG_FILE AWS_SHARED_CREDENTIALS_FILE
export AWS_ACCESS_KEY_ID=simulado AWS_SECRET_ACCESS_KEY=simulado AWS_EC2_METADATA_DISABLED=true TF_IN_AUTOMATION=1

CONTA_SIMULADA="$conta" python3 "$PLAN/sts_simulado.py" "$PORTA" 2>"$saida/chamadas.log" &
sts=$!
for _ in $(seq 50); do
  python3 -c "import socket; socket.create_connection(('127.0.0.1', $PORTA), 0.2)" 2>/dev/null && break
  sleep 0.1
done

echo "== $ambiente: conta fictícia $conta"
terraform -chdir="$dir" init -input=false -no-color -lockfile=readonly >"$saida/init.log"
terraform -chdir="$dir" plan -input=false -no-color -lock=false -out=tfplan >"$saida/plan.log"
terraform -chdir="$dir" show -no-color tfplan >"$saida/plan.txt"
terraform -chdir="$dir" show -json tfplan >"$saida/plan.json"

args=(--ambiente "$ambiente" --conta "$conta" --json "$saida/plan.json" --texto "$saida/plan.txt" --chamadas "$saida/chamadas.log")
[[ -n ${GITHUB_STEP_SUMMARY:-} ]] && args+=(--summary "$GITHUB_STEP_SUMMARY")
[[ -n ${GITHUB_OUTPUT:-} ]] && args+=(--output "$GITHUB_OUTPUT")
python3 "$PLAN/resumo.py" "${args[@]}"
