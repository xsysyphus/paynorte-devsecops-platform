#!/usr/bin/env bash
# Laboratório na AWS: o mesmo cluster do laboratório local, numa máquina sem saída para a internet.
# Uso: scripts/lab/aws.sh bootstrap        cria o bucket do estado do Terraform (uma vez)
#      scripts/lab/aws.sh plan             grava o plan em lab-secrets/aws/tfplan e mostra o resumo
#      scripts/lab/aws.sh apply            aplica o plan gravado
#      scripts/lab/aws.sh publish          envia ao bucket as imagens, as ferramentas e o código (roda aqui, com internet)
#      scripts/lab/aws.sh setup            instala o laboratório na máquina, pelo Session Manager
#      scripts/lab/aws.sh start | stop     liga ou desliga a máquina; desligada, só o disco e os endpoints são cobrados
#      scripts/lab/aws.sh shell            abre um terminal na máquina, como o usuário paynorte
#      scripts/lab/aws.sh tunnel <porta>   traz uma porta da máquina para 127.0.0.1, por exemplo 3000 do Grafana
#      scripts/lab/aws.sh run <comando>    roda um comando na pasta do projeto, na máquina, e mostra a saída
#      scripts/lab/aws.sh status
#
# A conta fica em lab-secrets/aws/conta e o e-mail do orçamento em lab-secrets/aws-alerta-email, fora do Git.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
cd "$ROOT"

export AWS_PROFILE="${AWS_PROFILE:-claude-code-lab}" AWS_REGION=us-east-2
SECRETS="$ROOT/lab-secrets"
STATE="$SECRETS/aws"
TF_DIR=infrastructure/aws/environments/lab
PLAN="$STATE/tfplan"
export TF_DATA_DIR="$STATE/terraform" TF_PLUGIN_CACHE_DIR="$ROOT/infrastructure/aws/.tfcache"
mkdir -p "$STATE" "$TF_PLUGIN_CACHE_DIR"

fail() { echo "ERRO: $1" >&2; exit 1; }

# Para antes de tudo se a credencial for de outra conta.
account() {
  local expected actual
  [[ -s $STATE/conta ]] || fail "grave a conta da AWS do laboratório em $STATE/conta"
  expected="$(< "$STATE/conta")"
  actual="$(aws sts get-caller-identity --query Account --output text)"
  [[ $actual == "$expected" ]] || fail "a credencial é da conta $actual, e o laboratório é da conta $expected"
  echo "$expected"
}

state_bucket() { echo "paynorte-lab-tfstate-$1"; }

bootstrap() {
  local id bucket
  id="$(account)"
  bucket="$(state_bucket "$id")"
  if aws s3api head-bucket --bucket "$bucket" >/dev/null 2>&1; then
    echo "o bucket do estado já existe: $bucket"
    return 0
  fi
  aws s3api create-bucket --bucket "$bucket" --create-bucket-configuration "LocationConstraint=$AWS_REGION" >/dev/null
  aws s3api put-public-access-block --bucket "$bucket" --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
  aws s3api put-bucket-ownership-controls --bucket "$bucket" \
    --ownership-controls 'Rules=[{ObjectOwnership=BucketOwnerEnforced}]'
  # o estado guarda o histórico: cada apply vira uma versão nova, e nenhuma é apagada
  aws s3api put-bucket-versioning --bucket "$bucket" --versioning-configuration Status=Enabled
  aws s3api put-bucket-encryption --bucket "$bucket" --server-side-encryption-configuration \
    '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"},"BucketKeyEnabled":true}]}'
  aws s3api put-bucket-policy --bucket "$bucket" --policy "$(jq -nc --arg arn "arn:aws:s3:::$bucket" '{
    Version: "2012-10-17",
    Statement: [{Sid: "SoHTTPS", Effect: "Deny", Principal: "*", Action: "s3:*", Resource: [$arn, "\($arn)/*"],
      Condition: {Bool: {"aws:SecureTransport": "false"}}}]}')"
  aws s3api put-bucket-tagging --bucket "$bucket" \
    --tagging 'TagSet=[{Key=Project,Value=paynorte},{Key=Environment,Value=lab},{Key=Terraform,Value=false}]'
  echo "bucket do estado criado: $bucket"
}

terraform_init() {
  terraform -chdir="$TF_DIR" init -input=false -no-color -reconfigure -lockfile=readonly \
    -backend-config="bucket=$(state_bucket "$1")" >/dev/null
}

plan() {
  local id
  id="$(account)"
  [[ -s $SECRETS/aws-alerta-email ]] || fail "grave o e-mail do aviso de orçamento em $SECRETS/aws-alerta-email"
  terraform_init "$id"
  # o e-mail só passa pelo ambiente deste processo: não aparece no terminal nem no plan
  TF_VAR_account_id="$id" TF_VAR_budget_email="$(< "$SECRETS/aws-alerta-email")" \
    terraform -chdir="$TF_DIR" plan -input=false -no-color -out="$PLAN" > "$STATE/plan.txt"
  grep -E '^  # |^Plan:|^No changes' "$STATE/plan.txt"
  if grep -qE '^Plan: .* [1-9][0-9]* to destroy' "$STATE/plan.txt"; then
    echo "ATENÇÃO: este plan destrói recursos. Confira cada um antes de aplicar." >&2
  fi
}

apply() {
  local id
  id="$(account)"
  [[ -s $PLAN ]] || fail "rode antes: $0 plan"
  terraform_init "$id"
  # o plan gravado não pede confirmação: ele já foi mostrado pelo comando plan
  terraform -chdir="$TF_DIR" apply -input=false -no-color "$PLAN" | grep -E 'Creation complete|Modifications|Apply complete|Error'
  rm -f "$PLAN"
  terraform -chdir="$TF_DIR" output -json > "$STATE/outputs.json"
}

output() {
  [[ -s $STATE/outputs.json ]] || fail "rode antes: $0 plan e $0 apply"
  jq -er --arg name "$1" '.[$name].value' "$STATE/outputs.json"
}

# remote <segundos> <script>: roda o script na máquina, como o usuário paynorte, e mostra a saída
remote() {
  local id command status
  id="$(output instance_id)"
  command="$(aws ssm send-command --instance-ids "$id" --document-name AWS-RunShellScript --comment paynorte-lab \
    --parameters "$(jq -nc --arg script "$(base64 -w0 <<< "$2")" --arg timeout "$1" \
      '{commands: ["echo \($script) | base64 -d | sudo -iu paynorte bash -s"], executionTimeout: [$timeout]}')" \
    --query Command.CommandId --output text)"
  while true; do
    status="$(aws ssm get-command-invocation --command-id "$command" --instance-id "$id" \
      --query Status --output text 2>/dev/null || echo Pending)"
    case $status in Pending | InProgress | Delayed) sleep 5 ;; *) break ;; esac
  done
  aws ssm get-command-invocation --command-id "$command" --instance-id "$id" \
    --query '[StandardOutputContent, StandardErrorContent]' --output text | sed '/^None$/d'
  [[ $status == Success ]] || fail "o comando terminou como $status na máquina $id"
}

# Monta e envia ao bucket tudo o que a máquina precisa. Roda aqui: só esta máquina tem internet.
publish() {
  local bucket commit approved inputs list
  account >/dev/null
  bucket="$(output artifacts_bucket)"
  [[ -z "$(git status --porcelain)" ]] || fail "há mudanças sem commit: a máquina recebe só o que está no Git"
  commit="$(git rev-parse HEAD)"
  # a mesma regra do laboratório local: vale a imagem aprovada se nada do que a aprovação conferiu mudou
  read -ra inputs <<< "$(sed -nE 's/^APPROVAL_INPUTS=\((.*)\)$/\1/p' scripts/lab/cluster.sh)"
  approved="$(jq -r 'select(.passed == true) | .commit' evidence/images/resultado.json 2>/dev/null || true)"
  if [[ -z $approved ]] || ! git diff --quiet "$approved" "$commit" -- "${inputs[@]}" \
    || ! docker image inspect "paynorte-payments-api:$approved" >/dev/null 2>&1; then
    fail "falta aprovar a imagem da API deste commit: rode scripts/lab/images.sh"
  fi
  # em disco: o /tmp do WSL fica na memória, e o espelho passa de 1 GB
  mkdir -p .tools/tmp
  WORK="$(mktemp -d -p "$ROOT/.tools/tmp")"
  trap 'rm -rf "${WORK:?}"' EXIT
  # shellcheck source=scripts/lab/mirror.sh
  source scripts/lab/mirror.sh

  echo "### Espelho de imagens"
  list="$(lab_images; echo "$approved")"
  if [[ $list == "$(aws s3 cp --only-show-errors "s3://$bucket/lab/espelho.lista" - 2>/dev/null || true)" ]]; then
    echo "  igual ao que já está no bucket"
  else
    build_mirror "$WORK/espelho" "$approved"
    tar -C "$WORK/espelho" -cf "$WORK/espelho.tar" docker
    (cd "$WORK" && sha256sum espelho.tar > espelho.sha256)
    echo "  enviando $(du -h "$WORK/espelho.tar" | cut -f1)"
    aws s3 cp --only-show-errors "$WORK/espelho.tar" "s3://$bucket/lab/espelho.tar"
    aws s3 cp --only-show-errors "$WORK/espelho.sha256" "s3://$bucket/lab/espelho.sha256"
    aws s3 cp --only-show-errors - "s3://$bucket/lab/espelho.lista" <<< "$list"
  fi

  echo "### Registro de imagens, ferramentas, evidência da aprovação e código"
  docker save --output "$WORK/registro.tar" "$MIRROR_REGISTRY_IMAGE"
  tar -C .tools -czf "$WORK/ferramentas.tar.gz" bin/kind bin/kubectl bin/helm bin/cosign charts manifests
  tar -C evidence/images -czf "$WORK/aprovacao.tar.gz" .
  git bundle create --quiet "$WORK/codigo.bundle" HEAD
  for file in registro.tar ferramentas.tar.gz aprovacao.tar.gz codigo.bundle; do
    aws s3 cp --only-show-errors "$WORK/$file" "s3://$bucket/lab/$file"
  done
  echo "enviado: commit ${commit:0:7}, imagem da API aprovada no commit ${approved:0:7}"
}

# Atualiza o código na máquina e instala ou religa o laboratório. O registro completo fica em ~/aws-setup.log.
setup() {
  local bucket
  bucket="$(output artifacts_bucket)"
  remote 3600 "set -uo pipefail
cd ~
aws s3 cp --only-show-errors s3://$bucket/lab/codigo.bundle ~/codigo.bundle || exit 1
[[ -d paynorte-devsecops-platform/.git ]] || git init --quiet --initial-branch=lab paynorte-devsecops-platform
cd paynorte-devsecops-platform
git fetch --quiet ~/codigo.bundle HEAD && git checkout --quiet -B lab FETCH_HEAD || exit 1
rm ~/codigo.bundle
echo \"commit \$(git rev-parse --short HEAD)\"
scripts/lab/aws-setup.sh $bucket > ~/aws-setup.log 2>&1
code=\$?
tail -n 40 ~/aws-setup.log
exit \$code"
}

run() {
  [[ $# -gt 0 ]] || fail "informe o comando"
  remote 1800 "cd ~/paynorte-devsecops-platform && source scripts/env.sh && $*"
}

wait_online() {
  local id=$1
  for _ in $(seq 1 60); do
    [[ "$(aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$id" \
      --query 'InstanceInformationList[0].PingStatus' --output text 2>/dev/null)" == Online ]] && return 0
    sleep 5
  done
  fail "a máquina não se registrou no Session Manager"
}

start() {
  local id
  account >/dev/null
  id="$(output instance_id)"
  aws ec2 start-instances --instance-ids "$id" >/dev/null
  aws ec2 wait instance-running --instance-ids "$id"
  wait_online "$id"
  run scripts/lab/cluster.sh start
}

stop() {
  local id
  account >/dev/null
  id="$(output instance_id)"
  aws ec2 stop-instances --instance-ids "$id" >/dev/null
  aws ec2 wait instance-stopped --instance-ids "$id"
  echo "máquina desligada: o cluster volta com $0 start"
}

require_plugin() {
  command -v session-manager-plugin >/dev/null \
    || fail "instale o session-manager-plugin da AWS para abrir terminal ou túnel (veja infrastructure/aws/environments/lab/README.md)"
}

shell() {
  require_plugin
  aws ssm start-session --target "$(output instance_id)" --document-name AWS-StartInteractiveCommand \
    --parameters 'command=["sudo -iu paynorte"]'
}

# tunnel <porta>: a porta precisa estar aberta em 127.0.0.1 na máquina, por exemplo por um kubectl port-forward
tunnel() {
  [[ ${1:-} =~ ^[0-9]+$ ]] || fail "informe a porta"
  require_plugin
  aws ssm start-session --target "$(output instance_id)" --document-name AWS-StartPortForwardingSession \
    --parameters "portNumber=$1,localPortNumber=$1"
}

status() {
  local id
  account >/dev/null
  id="$(output instance_id)"
  aws ec2 describe-instances --instance-ids "$id" \
    --query 'Reservations[0].Instances[0].[InstanceId, InstanceType, State.Name]' --output text
  if [[ "$(aws ec2 describe-instances --instance-ids "$id" --query 'Reservations[0].Instances[0].State.Name' \
    --output text)" == running ]]; then
    run scripts/lab/cluster.sh status
  fi
}

case ${1:-} in
  bootstrap) bootstrap ;;
  plan) plan ;;
  apply) apply ;;
  publish) publish ;;
  setup) setup ;;
  start) start ;;
  stop) stop ;;
  shell) shell ;;
  tunnel) tunnel "${2:-}" ;;
  run) shift; run "$@" ;;
  status) status ;;
  *) sed -n '3,12p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2 ;;
esac
