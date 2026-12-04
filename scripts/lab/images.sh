#!/usr/bin/env bash
# Constrói as duas imagens, passa cada uma pelo scanner e pelo gate e as executa com as restrições do cluster.
# Uso: scripts/lab/images.sh [pasta-de-saída]
#
# Não publica nada. Senha, token e chaves são criados a cada execução e apagados no fim. Ao sair, remove só os
# containers, a rede e os arquivos temporários desta execução. As imagens ficam, para o laboratório usar.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
cd "$ROOT"

IMAGES=(payments-api:application ai-security-intelligence:ai-security-intelligence)
OUT="${1:-$ROOT/evidence/images}"
RUN="paynorte-teste-$$"
DB="$RUN-db" API="$RUN-api" AI="$RUN-ai"
# as mesmas restrições dos manifests; o tmpfs do Docker ainda acrescenta noexec
HARDENED=(--read-only --cap-drop ALL --security-opt no-new-privileges --tmpfs "/tmp:size=64m,mode=1777")

docker info >/dev/null 2>&1 || { echo "sem acesso ao Docker: abra um novo terminal" >&2; exit 2; }
if [[ -n "$(git status --porcelain -- application ai-security-intelligence)" ]]; then
  echo "há mudanças sem commit nas aplicações: a imagem não corresponderia ao commit" >&2
  exit 2
fi
COMMIT="$(git rev-parse HEAD)"
POSTGRES_IMAGE="$(grep -oE 'docker\.io/library/postgres:[^ ]+@sha256:[0-9a-f]{64}' kubernetes/overlays/dev/postgres.yaml)"

WORK="$(mktemp -d)"
cleanup() {
  docker rm --force --volumes "$DB" "$API" "$AI" >/dev/null 2>&1 || true
  docker network rm "$RUN" >/dev/null 2>&1 || true
  rm -rf "${WORK:?}"
}
trap cleanup EXIT
# shellcheck source=scripts/lab/lib.sh
source "$ROOT/scripts/lab/lib.sh"
# shellcheck source=scripts/lab/api.sh
source "$ROOT/scripts/lab/api.sh"
mkdir -p "$OUT"

# ---------- construção, scanner e gate ----------

build_and_gate() {
  local name=$1 context=$2 image="paynorte-$1:$COMMIT" reports="$OUT/$1"
  echo "### $name: construção, scanner, SBOM e gate"
  docker buildx build --progress=plain --load --tag "$image" \
    --label "org.opencontainers.image.revision=$COMMIT" "$context" > "$WORK/build.log" 2>&1 \
    || { tail -n 40 "$WORK/build.log" >&2; exit 1; }
  mkdir -p "$reports"
  security/scripts/scan.sh image "$reports" "$image"
  local code=0
  python3 -B security/gate/gate.py --stage image --reports "$reports" --output "$reports/gate-image.json" \
    --commit "$COMMIT" || code=$?
  check "$name: gate da imagem aprova" 0 "$code"
  check "$name: SBOM tem componentes" '[1-9][0-9]*' "$(jq '.components | length' "$reports/sbom.cdx.json")"
  check "$name: usuário da imagem" 65532:65532 "$(docker image inspect --format '{{.Config.User}}' "$image")"
  code=0
  docker run --rm --network none --entrypoint /bin/sh "$image" -c true >/dev/null 2>&1 || code=$?
  check "$name: sem shell na imagem" 127 "$code"
}

# ---------- o que o kernel aplica ao processo ----------

kernel_checks() {
  local name=$1 container=$2 pid
  pid="$(docker inspect --format '{{.State.Pid}}' "$container")"
  field() { awk -v key="$1:" '$1 == key { print $2 }' "/proc/$pid/status"; }
  check "$name: processo sem root (UID real)" 65532 "$(field Uid)"
  check "$name: nenhuma capability efetiva" 0000000000000000 "$(field CapEff)"
  check "$name: no_new_privs ativo" 1 "$(field NoNewPrivs)"
  check "$name: filtro seccomp ativo" 2 "$(field Seccomp)"
  check "$name: raiz somente leitura" true "$(docker inspect --format '{{.HostConfig.ReadonlyRootfs}}' "$container")"
}

stop_checks() {
  local name=$1 container=$2 seconds=$3
  docker stop --time "$seconds" "$container" >/dev/null
  check "$name: encerra sozinho ao receber SIGTERM" "0|143" "$(docker inspect --format '{{.State.ExitCode}}' "$container")"
  check "$name: não foi morto por falta de memória" false "$(docker inspect --format '{{.State.OOMKilled}}' "$container")"
}

wait_for() {
  local title=$1 container=$2
  shift 2
  for _ in $(seq 1 90); do
    "$@" >/dev/null 2>&1 && return 0
    [[ "$(docker inspect --format '{{.State.Running}}' "$container")" == true ]] || break
    sleep 1
  done
  echo "ERRO: $title não ficou pronto" >&2
  docker logs --tail 30 "$container" >&2
  exit 1
}

# ---------- API ----------

start_database() {
  openssl rand -hex 24 | tr -d '\n' > "$WORK/db-secret"
  {
    echo "POSTGRES_DB=payments"
    echo "POSTGRES_USER=payments"
    echo "POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256"
    printf 'POSTGRES_PASSWORD=%s\n' "$(< "$WORK/db-secret")"
  } > "$WORK/db.env"
  docker run --detach --name "$DB" --network "$RUN" --network-alias postgres --user 70:70 --env-file "$WORK/db.env" \
    "${HARDENED[@]}" --tmpfs /var/lib/postgresql:uid=70,gid=70,mode=0700,size=512m \
    --tmpfs /var/run/postgresql:uid=70,gid=70,mode=0755,size=8m "$POSTGRES_IMAGE" >/dev/null
  # por TCP: o servidor temporário da primeira inicialização só atende pelo socket local
  wait_for "o PostgreSQL" "$DB" docker exec "$DB" pg_isready --host 127.0.0.1 --dbname payments
}

start_api() {
  mkdir -m 755 "$WORK/jwt"
  openssl genpkey -quiet -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$WORK/trusted.pem"
  openssl genpkey -quiet -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$WORK/attacker.pem"
  # só a chave pública entra no container
  openssl pkey -in "$WORK/trusted.pem" -pubout -out "$WORK/jwt/public.pem"
  chmod 644 "$WORK/jwt/public.pem"
  {
    echo "DB_URL=jdbc:postgresql://postgres:5432/payments"
    echo "DB_USERNAME=payments"
    printf 'DB_PASSWORD=%s\n' "$(< "$WORK/db-secret")"
    echo "JWT_ISSUER=https://idp.paynorte.example"
    echo "JWT_PUBLIC_KEY_LOCATION=file:/etc/paynorte/jwt/public.pem"
    echo "SPRING_PROFILES_ACTIVE=lab"
  } > "$WORK/api.env"
  docker run --detach --name "$API" --network "$RUN" --env-file "$WORK/api.env" "${HARDENED[@]}" \
    --memory 512m --memory-swap 512m --cpus 1 --volume "$WORK/jwt:/etc/paynorte/jwt:ro" \
    --publish 127.0.0.1::8080 --publish 127.0.0.1::8081 "paynorte-payments-api:$COMMIT" >/dev/null
  api="http://$(docker port "$API" 8080/tcp | head -1)"
  management="http://$(docker port "$API" 8081/tcp | head -1)"
  wait_for "a API" "$API" curl --silent --fail --max-time 3 "$management/actuator/health/readiness"
}

api_checks() {
  local customer scanner payment misses=""
  customer="cliente-$(openssl rand -hex 6)"
  scanner="cliente-$(openssl rand -hex 6)"
  payment="$(cat /proc/sys/kernel/random/uuid)"
  token "$WORK/customer" "$WORK/trusted.pem" "$customer" "payments:read payments:write pix:lookup"
  token "$WORK/scanner" "$WORK/trusted.pem" "$scanner" "pix:lookup"
  token "$WORK/forged" "$WORK/attacker.pem" "$customer" "payments:read payments:write pix:lookup"

  check "API: banco migrado e pronta para tráfego" 200 "$(status "$management/actuator/health/readiness")"
  check "API: métricas na porta de gerenciamento" 200 "$(status "$management/actuator/prometheus")"
  # a JVM não conta um dos dois espaços survivor, por isso o valor fica um pouco abaixo de 307 MiB
  check "API: heap máximo da JVM, em MiB (60% de 512)" "29[0-9]|30[0-7]" "$(curl --silent --max-time 10 \
    "$management/actuator/prometheus" | awk '/^jvm_memory_max_bytes\{.*area="heap"/ { sum += $NF } END { printf "%d", sum / 1048576 }')"
  check "API: /actuator/env não existe" "401|403|404" "$(status "$management/actuator/env")"
  check "API: Actuator fora da porta pública" "401|403|404" "$(status "$api/actuator/health")"
  check "API: sem token" 401 "$(status "$api/api/v1/payments")"
  check "API: token assinado por outra chave" 401 "$(status --header "@$WORK/forged" "$api/api/v1/payments")"
  check "API: token válido sem o escopo" 403 "$(status --header "@$WORK/scanner" "$api/api/v1/payments")"
  check "API: chave Pix existente" 200 "$(lookup "$api" "$WORK/customer" ana.lima@example.com)"

  local body='{"pixKey":"ana.lima@example.com","amount":10.50,"description":"teste da imagem"}'
  local request=(--header "@$WORK/customer" --header 'Content-Type: application/json'
    --header "Idempotency-Key: $payment" --data "$body" "$api/api/v1/payments")
  check "API: pagamento criado" 201 "$(status "${request[@]}")"
  check "API: repetição não cria outro pagamento" 200 "$(status "${request[@]}")"

  # 100 fichas e 20 por erro: cinco erros esgotam o saldo, e a sexta consulta é recusada
  for attempt in 1 2 3 4 5 6; do
    misses+="$(lookup "$api" "$WORK/scanner" "inexistente-$attempt@example.com") "
  done
  check "API: varredura de chaves bloqueada na sexta consulta" "404 404 404 404 404 429" "${misses% }"
}

api_log_checks() {
  docker logs "$API" > "$WORK/api.log" 2>&1
  check "API: logs em JSON" true "$(jq --raw-input --slurp \
    'split("\n") | map(select(length > 0)) | (length > 0) and (map(fromjson? // null) | all(type == "object"))' \
    "$WORK/api.log" 2>/dev/null || echo false)"
  check "API: senha do banco fora dos logs" 0 "$(grep -cFf "$WORK/db-secret" "$WORK/api.log" || true)"
  check "API: chave Pix fora dos logs" 0 "$(grep -cE 'ana\.lima@|inexistente-[0-9]@' "$WORK/api.log" || true)"
}

# ---------- serviço de IA ----------

# Faz a chamada de dentro do container, que está sem rede. O token vai por variável de ambiente.
ai_status() {
  docker exec --env AI_TOKEN "$AI" python3 -c '
import os, sys, urllib.error, urllib.request
request = urllib.request.Request("http://127.0.0.1:8090" + sys.argv[1])
if len(sys.argv) > 2:
    request.add_header("Authorization", "Bearer " + os.environ["AI_TOKEN"])
try:
    print(urllib.request.urlopen(request, timeout=5).status)
except urllib.error.HTTPError as error:
    print(error.code)
' "$@"
}

start_ai() {
  AI_TOKEN="$(openssl rand -hex 32)"
  export AI_TOKEN
  local hash
  hash="$(printf '%s' "$AI_TOKEN" | sha256sum | cut -d' ' -f1)"
  {
    # endereço fictício: este teste não chama o Foundry, e o container nem tem rede
    echo "PAYNORTE_AI_FOUNDRY_ENDPOINT=https://paynorte-sem-rede.services.ai.azure.com/api/projects/teste"
    echo "PAYNORTE_AI_DOCS_ENABLED=false"
    echo "AZURE_CLIENT_ID=00000000-0000-0000-0000-000000000000"
    echo "AZURE_TENANT_ID=00000000-0000-0000-0000-000000000000"
    echo "AZURE_FEDERATED_TOKEN_FILE=/var/run/secrets/azure/token"
    printf 'PAYNORTE_AI_PRINCIPALS=%s\n' "$(jq -nc --arg hash "$hash" \
      '[{name: "leitor-teste", role: "reader", kind: "service", token_sha256: $hash}]')"
  } > "$WORK/ai.env"
  docker run --detach --name "$AI" --network none --env-file "$WORK/ai.env" "${HARDENED[@]}" \
    --memory 256m --memory-swap 256m --cpus 0.5 --tmpfs /data:uid=65532,gid=65532,mode=0700,size=32m \
    "paynorte-ai-security-intelligence:$COMMIT" >/dev/null
  wait_for "o serviço de IA" "$AI" ai_status /health/live
}

ai_checks() {
  check "IA: inicia sem rede e sem o Foundry" 200 "$(ai_status /health/live)"
  check "IA: banco da auditoria pronto" 200 "$(ai_status /health/ready)"
  check "IA: sem token" 401 "$(ai_status /v1/agents)"
  check "IA: token válido" 200 "$(ai_status /v1/agents com-token)"
  check "IA: documentação da API desligada" 404 "$(ai_status /docs)"
  check "IA: gravação fora dos volumes recusada pelo kernel" EROFS "$(docker exec "$AI" python3 -c '
import errno
try:
    open("/app/teste", "w")
    print("gravou")
except OSError as error:
    print(errno.errorcode[error.errno])
')"
}

# ---------- execução ----------

for entry in "${IMAGES[@]}"; do
  build_and_gate "${entry%%:*}" "${entry#*:}"
done

echo "### API em execução, com PostgreSQL real"
docker network create "$RUN" >/dev/null
start_database
start_api
api_checks
kernel_checks API "$API"
stop_checks API "$API" 45
api_log_checks

echo "### Serviço de IA em execução, sem rede"
start_ai
kernel_checks IA "$AI"
ai_checks
stop_checks IA "$AI" 60

finish "$OUT/resultado.json"
