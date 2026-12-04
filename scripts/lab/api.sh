#!/usr/bin/env bash
# Funções para chamar a API nos testes e na demonstração. Os tokens ficam em arquivos, e não na linha de comando.

# ready_pod <aplicação> [campo do jq]: nome, ou outro campo, de um pod pronto do ambiente dev
# Um pod que está sendo encerrado ainda aparece como Running e pode sumir no meio do teste. Por isso, ele fica de fora.
ready_pod() {
  kubectl --namespace paynorte-dev get pods --selector "app.kubernetes.io/name=$1" --output json | jq -er "
    [.items[] | select(.metadata.deletionTimestamp == null
      and any(.status.conditions[]?; .type == \"Ready\" and .status == \"True\"))][0] | ${2:-.metadata.name}"
}

base64url() { openssl base64 -A | tr '+/' '-_' | tr -d '='; }

# token <arquivo de saída> <chave privada> <cliente> <escopos> [PF|PJ]: grava o cabeçalho HTTP com um token de 10 minutos
token() {
  local now header claims
  now="$(date +%s)"
  header="$(printf '{"alg":"RS256","typ":"JWT"}' | base64url)"
  claims="$(jq -nc --arg sub "$3" --arg scope "$4" --arg type "${5:-PF}" --argjson now "$now" \
    '{iss: "https://idp.paynorte.example", aud: "paynorte-payments-api", sub: $sub, scope: $scope,
      customer_type: $type, iat: $now, exp: ($now + 600)}' | base64url)"
  printf 'Authorization: Bearer %s.%s.%s\n' "$header" "$claims" \
    "$(printf '%s.%s' "$header" "$claims" | openssl dgst -sha256 -sign "$2" | base64url)" > "$1"
}

status() { curl --silent --output /dev/null --max-time 10 --write-out '%{http_code}' "$@"; }

# lookup <endereço da API> <arquivo com o cabeçalho> <chave Pix>: devolve só o código HTTP
lookup() {
  status --header "@$2" --header 'Content-Type: application/json' \
    --data "$(jq -nc --arg key "$3" '{key: $key}')" "$1/api/v1/pix/keys/lookup"
}
