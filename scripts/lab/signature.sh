#!/usr/bin/env bash
# Testa a assinatura das imagens no cluster: aceita a imagem assinada e recusa a que não tem assinatura, a assinada com
# outra chave e a que recebeu a assinatura copiada de outra imagem.
# Uso: scripts/lab/signature.sh   (antes: scripts/lab/cluster.sh up e scripts/lab/kyverno.sh). Precisa do Docker.
#
# Os pods usam --dry-run=server: passam pelo Kyverno, mas não são criados. Todos atendem às outras regras, então só a
# assinatura pode causar a recusa.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
cd "$ROOT"
SECRETS="$ROOT/lab-secrets"
export KUBECONFIG="$SECRETS/kubeconfig"

RUN="assinatura-$$"
PUSH_IMAGE=localhost:5001/paynorte-payments-api
IMAGE=paynorte-registry.localhost:5000/paynorte-payments-api
REGISTRY_API=http://127.0.0.1:5001/v2/paynorte-payments-api/manifests
INDEX=application/vnd.oci.image.index.v1+json
COMMIT="$(git rev-parse HEAD)"

docker info >/dev/null 2>&1 || { echo "sem acesso ao Docker: abra um novo terminal" >&2; exit 2; }
kubectl get imagevalidatingpolicies.policies.kyverno.io verify-signatures-lab >/dev/null 2>&1 \
  || { echo "política de assinatura ausente: rode scripts/lab/kyverno.sh" >&2; exit 2; }

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK:?}"' EXIT
# shellcheck source=scripts/lab/lib.sh
source "$ROOT/scripts/lab/lib.sh"
# shellcheck source=scripts/lab/signing.sh
source "$ROOT/scripts/lab/signing.sh"

signed="$(kubectl --namespace paynorte-dev get deployment payments-api \
  --output jsonpath='{.spec.template.spec.containers[0].image}')"
signed="${signed##*@}"

# admission <digest>: envia um pod que cumpre as outras regras e resume a resposta
admission() {
  jq -nc --arg name "$RUN" --arg image "$IMAGE@$1" '{
    apiVersion: "v1", kind: "Pod", metadata: {name: $name},
    spec: {
      automountServiceAccountToken: false,
      securityContext: {runAsNonRoot: true, runAsUser: 65532, seccompProfile: {type: "RuntimeDefault"}},
      containers: [{
        name: "teste", image: $image,
        resources: {requests: {cpu: "25m", memory: "32Mi"}, limits: {cpu: "100m", memory: "32Mi"}},
        securityContext: {allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities: {drop: ["ALL"]}}
      }]
    }
  }' > "$WORK/pod.json"
  if kubectl --namespace paynorte-dev create --dry-run=server --filename "$WORK/pod.json" > "$WORK/out" 2>&1; then
    echo aceita
  elif grep -q 'Policy verify-signatures-lab failed' "$WORK/out"; then
    echo "recusada:$(grep -oE 'failed to verify cosign signatures: [a-z ]+' "$WORK/out" | head -1 | sed 's/.*signatures: //')"
  else
    echo "erro:$(tr '\n\t' '  ' < "$WORK/out" | cut -c1-200)"
  fi
}

# consumer <digest>: confere a assinatura fora do cluster, como faria quem recebe a imagem
consumer() {
  if cosign verify --key "$SECRETS/cosign.pub" --insecure-ignore-tlog=true "$PUSH_IMAGE@$1" >/dev/null 2>&1; then
    echo aceita
  else
    echo recusada
  fi
}

echo "### Imagens de teste"
unsigned="$(image_variant "$PUSH_IMAGE" "$signed" "$RUN-sem-assinatura")"
other="$(image_variant "$PUSH_IMAGE" "$signed" "$RUN-outra-chave")"
copied="$(image_variant "$PUSH_IMAGE" "$signed" "$RUN-copiada")"
for digest in "$unsigned" "$other" "$copied"; do
  [[ $digest =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "ERRO: digest de teste inválido" >&2; exit 1; }
done
openssl rand -hex 24 | tr -d '\n' > "$WORK/senha"
COSIGN_PASSWORD="$(< "$WORK/senha")" cosign generate-key-pair --output-key-prefix "$WORK/outra" >/dev/null 2>&1
sign_image "$PUSH_IMAGE@$other" "$WORK/outra.key" "$WORK/senha"
# o registro guarda a lista de assinaturas na tag sha256-<digest>: aqui ela é copiada para outra imagem
curl --silent --fail --header "Accept: $INDEX" "$REGISTRY_API/${signed/:/-}" > "$WORK/index.json"
jq -e '.manifests | length > 0' "$WORK/index.json" >/dev/null || { echo "ERRO: lista de assinaturas vazia" >&2; exit 1; }
curl --silent --fail --output /dev/null --request PUT --header "Content-Type: $INDEX" \
  --data-binary "@$WORK/index.json" "$REGISTRY_API/${copied/:/-}"
check "controle: a lista de assinaturas foi mesmo copiada" "$(sha256sum < "$WORK/index.json")" \
  "$(curl --silent --fail --header "Accept: $INDEX" "$REGISTRY_API/${copied/:/-}" | sha256sum)"

echo "### No cluster"
check "imagem assinada" aceita "$(admission "$signed")"
check "imagem sem assinatura" "recusada:.+" "$(admission "$unsigned")"
check "imagem assinada com outra chave" "recusada:.+" "$(admission "$other")"
check "imagem com a assinatura copiada de outra" "recusada:.+" "$(admission "$copied")"

echo "### Fora do cluster, com o Cosign"
check "imagem assinada, pelo Cosign" aceita "$(consumer "$signed")"
check "imagem sem assinatura, pelo Cosign" recusada "$(consumer "$unsigned")"
check "imagem assinada com outra chave, pelo Cosign" recusada "$(consumer "$other")"
check "imagem com a assinatura copiada, pelo Cosign" recusada "$(consumer "$copied")"

finish "$ROOT/evidence/cluster/assinatura.json"
