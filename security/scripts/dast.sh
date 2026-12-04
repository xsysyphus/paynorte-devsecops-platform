#!/usr/bin/env bash
# Ataque simulado: sobe a API com um PostgreSQL de verdade e deixa o OWASP ZAP atacar as rotas de security/dast/openapi.yaml.
# Uso: security/scripts/dast.sh <imagem-da-api> <pasta-de-saída>
#
# Gera zap.json, que o gate lê no estágio dast, e zap.html, para leitura. Não decide nada: quem aprova ou bloqueia é o gate.
# O ZAP entra com o token de um cliente PJ (1.000 fichas), para o balde antivarredura não barrar a varredura logo no começo.
# Chaves, senha e token são criados a cada execução e apagados no fim, com os containers e a rede.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/lab/api.sh
source "$ROOT/scripts/lab/api.sh"
cd "$ROOT"

IMAGE="${1:?informe a imagem da API}"
OUT="${2:?informe a pasta de saída}"
ZAP_IMAGE=ghcr.io/zaproxy/zaproxy:2.17.1@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c
POSTGRES_IMAGE="$(grep -oE 'docker\.io/library/postgres:[^ ]+@sha256:[0-9a-f]{64}' kubernetes/overlays/dev/postgres.yaml)"
RUN="paynorte-dast-$$"
DB="$RUN-db" API="$RUN-api"
HARDENED=(--read-only --cap-drop ALL --security-opt no-new-privileges --tmpfs "/tmp:size=64m,mode=1777")

WORK="$(mktemp -d)"
cleanup() {
  docker rm --force --volumes "$DB" "$API" >/dev/null 2>&1 || true
  docker network rm "$RUN" >/dev/null 2>&1 || true
  rm -rf "${WORK:?}"
}
trap cleanup EXIT
mkdir -p "$OUT"

wait_for() {
  local title=$1 container=$2
  shift 2
  for _ in $(seq 1 90); do
    "$@" >/dev/null 2>&1 && return 0
    sleep 2
  done
  echo "ERRO: $title não ficou pronto" >&2
  docker logs --tail 30 "$container" >&2
  exit 1
}

echo "### Banco e API"
docker network create "$RUN" >/dev/null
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
wait_for "o PostgreSQL" "$DB" docker exec "$DB" pg_isready --host 127.0.0.1 --dbname payments

mkdir -m 755 "$WORK/jwt"
openssl genpkey -quiet -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$WORK/trusted.pem"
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
docker run --detach --name "$API" --network "$RUN" --network-alias api --env-file "$WORK/api.env" "${HARDENED[@]}" \
  --memory 512m --memory-swap 512m --cpus 1 --volume "$WORK/jwt:/etc/paynorte/jwt:ro" \
  --publish 127.0.0.1::8081 "$IMAGE" >/dev/null
management="http://$(docker port "$API" 8081/tcp | head -1)"
wait_for "a API" "$API" curl --silent --fail --max-time 3 "$management/actuator/health/readiness"

echo "### Ataque com o OWASP ZAP"
token "$WORK/header" "$WORK/trusted.pem" "dast-$(openssl rand -hex 6)" "payments:read payments:write pix:lookup" PJ
# o token vai por arquivo de ambiente, e não pela linha de comando, que fica visível na lista de processos
printf 'ZAP_AUTH_HEADER=Authorization\nZAP_AUTH_HEADER_VALUE=%s\n' "$(sed 's/^Authorization: //' "$WORK/header")" \
  > "$WORK/zap.env"
mkdir -m 777 "$WORK/zap"
cp security/dast/openapi.yaml "$WORK/zap/"
chmod 644 "$WORK/zap/openapi.yaml"
code=0
# -I: avisos não mudam o código de saída. A decisão fica com o gate, que lê o relatório.
docker run --rm --network "$RUN" --env-file "$WORK/zap.env" --volume "$WORK/zap:/zap/wrk:rw" "$ZAP_IMAGE" \
  zap-api-scan.py -t openapi.yaml -f openapi -O http://api:8080 -J zap.json -r zap.html -I || code=$?
# 0 e 2 são varreduras completas; 1 só aparece com regra marcada como FAIL, que este projeto não usa; 3 é erro do ZAP
if [[ $code == 3 || ! -s $WORK/zap/zap.json ]]; then
  echo "ERRO: o ZAP não terminou a varredura (código $code)" >&2
  exit 1
fi
cp "$WORK/zap/zap.json" "$WORK/zap/zap.html" "$OUT/"
echo "relatórios em $OUT: zap.json e zap.html"
