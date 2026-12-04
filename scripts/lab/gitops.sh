#!/usr/bin/env bash
# Testa o GitOps: deploy direto desfeito, regra apagada recriada, limites dos projetos, imagem sem assinatura barrada, e
# atualização e rollback com a API respondendo o tempo todo.
# Uso: scripts/lab/gitops.sh   (antes: scripts/lab/argocd.sh install). Precisa do Docker para criar as imagens de teste.
#
# As imagens de teste têm o mesmo conteúdo da imagem aprovada e mudam só um rótulo, que gera outro digest. No fim, a
# API volta à imagem original.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
cd "$ROOT"
SECRETS="$ROOT/lab-secrets"
export KUBECONFIG="$SECRETS/kubeconfig"

NAMESPACE=paynorte-dev
DEV=(kubectl --namespace "$NAMESPACE")
ARGO=(kubectl --namespace argocd)
RUN="gitops-$$"
PUSH_IMAGE=localhost:5001/paynorte-payments-api
IMAGE=paynorte-registry.localhost:5000/paynorte-payments-api
PROBE_IMAGE="$(grep -oE 'docker\.io/library/postgres:[^ ]+@sha256:[0-9a-f]{64}' kubernetes/overlays/dev/postgres.yaml)"
COMMIT="$(git rev-parse HEAD)"

docker info >/dev/null 2>&1 || { echo "sem acesso ao Docker: abra um novo terminal" >&2; exit 2; }
"${ARGO[@]}" get application payments-api-dev >/dev/null 2>&1 \
  || { echo "Argo CD não instalado: rode scripts/lab/argocd.sh install" >&2; exit 2; }

WORK="$(mktemp -d)"
current_image() { "${DEV[@]}" get deployment payments-api --output jsonpath='{.spec.template.spec.containers[0].image}'; }
ORIGINAL="$(current_image)"
ORIGINAL="${ORIGINAL##*@}"

cleanup() {
  local code=$?
  "${DEV[@]}" delete pod,networkpolicy --selector "paynorte.io/teste=$RUN" --ignore-not-found --wait=false >/dev/null 2>&1 || true
  "${ARGO[@]}" delete application "$RUN-destino" "$RUN-origem" --ignore-not-found --wait=false >/dev/null 2>&1 || true
  if ! grep -qF "$ORIGINAL" "$SECRETS/gitops/kubernetes/overlays/dev/kustomization.yaml"; then
    echo "voltando à imagem original" >&2
    scripts/lab/argocd.sh promote "$ORIGINAL" >&2 || echo "ATENÇÃO: confira com scripts/lab/argocd.sh status" >&2
  fi
  rm -rf "${WORK:?}"
  exit "$code"
}
trap cleanup EXIT
# shellcheck source=scripts/lab/lib.sh
source "$ROOT/scripts/lab/lib.sh"
# shellcheck source=scripts/lab/signing.sh
source "$ROOT/scripts/lab/signing.sh"

# eventually <segundos> <esperado> <comando...>: repete até o resultado esperado e devolve o último resultado
eventually() {
  local deadline=$((SECONDS + $1)) expected=$2 actual=""
  shift 2
  while true; do
    actual="$("$@" 2>/dev/null || true)"
    [[ $actual == "$expected" ]] && break
    ((SECONDS < deadline)) || break
    sleep 2
  done
  echo "$actual"
}

replicas() { "${DEV[@]}" get deployment payments-api --output jsonpath='{.spec.replicas}/{.status.readyReplicas}'; }
binding() { kubectl get validatingadmissionpolicybinding paynorte-require-non-root --ignore-not-found --output name; }
condition() { "${ARGO[@]}" get application "$1" --output jsonpath='{.status.conditions[?(@.type=="InvalidSpecError")].type}'; }
lab_head() { git -C "$SECRETS/gitops" rev-parse HEAD; }
INITIAL_COMMIT="$(lab_head)"

# probe: consulta a API sem parar, com uma conexão nova por vez, e anota acertos e erros. O 401 prova que a API respondeu
start_probe() {
  jq -nc --arg namespace "$NAMESPACE" --arg run "$RUN" '{
    apiVersion: "networking.k8s.io/v1", kind: "NetworkPolicy",
    metadata: {name: $run, namespace: $namespace, labels: {"paynorte.io/teste": $run}},
    spec: {podSelector: {matchLabels: {"paynorte.io/teste": $run}}, policyTypes: ["Egress"],
      egress: [{to: [{podSelector: {matchLabels: {"app.kubernetes.io/name": "payments-api"}}}],
                ports: [{protocol: "TCP", port: 8080}]}]}
  }' | kubectl apply --filename - >/dev/null
  # shellcheck disable=SC2016 # as variáveis são do shell do pod
  jq -nc --arg namespace "$NAMESPACE" --arg run "$RUN" --arg image "$PROBE_IMAGE" --arg script '
    ok=0; erro=0
    while true; do
      if wget -S -T 2 -O /dev/null http://payments-api/api/v1/payments 2>&1 | grep -q " 401"; then ok=$((ok+1)); else erro=$((erro+1)); fi
      echo "$ok $erro" > /tmp/novo && mv /tmp/novo /tmp/placar
      sleep 0.1
    done' '{
    apiVersion: "v1", kind: "Pod",
    metadata: {name: $run, namespace: $namespace, labels: {"paynorte.io/teste": $run, "paynorte.io/payments-client": "true"}},
    spec: {
      automountServiceAccountToken: false, enableServiceLinks: false, restartPolicy: "Never",
      activeDeadlineSeconds: 1800, terminationGracePeriodSeconds: 0,
      securityContext: {runAsNonRoot: true, runAsUser: 65532, runAsGroup: 65532, seccompProfile: {type: "RuntimeDefault"}},
      containers: [{
        name: "teste", image: $image, command: ["sh", "-c", $script],
        resources: {requests: {cpu: "50m", memory: "32Mi"}, limits: {cpu: "200m", memory: "32Mi"}},
        securityContext: {allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities: {drop: ["ALL"]}},
        volumeMounts: [{name: "tmp", mountPath: "/tmp"}]
      }],
      volumes: [{name: "tmp", emptyDir: {sizeLimit: "8Mi"}}]
    }
  }' | kubectl apply --filename - >/dev/null
  "${DEV[@]}" wait --for=condition=Ready "pod/$RUN" --timeout=120s >/dev/null
  # tempo para a regra de saída valer; depois, zera o placar reiniciando a contagem a partir daqui
  sleep 8
  read -r BASE_OK BASE_ERROR < <("${DEV[@]}" exec "$RUN" -- cat /tmp/placar)
}

# score: acertos e erros desde o início da medição
score() {
  local ok error
  read -r ok error < <("${DEV[@]}" exec "$RUN" -- cat /tmp/placar)
  echo "$((ok - BASE_OK)) $((error - BASE_ERROR))"
}

echo "### Estado inicial"
for application in admission-native kyverno-policies payments-api-dev; do
  check "$application segue o Git" "Synced Healthy" "$("${ARGO[@]}" get application "$application" \
    --output jsonpath='{.status.sync.status} {.status.health.status}')"
done
check "quem desenvolve lê os pods" yes "$("${DEV[@]}" auth can-i get pods --as=pessoa --as-group=paynorte:developers || true)"
check "quem desenvolve não faz deploy direto" no \
  "$("${DEV[@]}" auth can-i patch deployments.apps --as=pessoa --as-group=paynorte:developers 2>/dev/null || true)"

echo "### Imagens de teste"
ensure_signing_key
NEW="$(image_variant "$PUSH_IMAGE" "$ORIGINAL" "$RUN-assinada")"
UNSIGNED="$(image_variant "$PUSH_IMAGE" "$ORIGINAL" "$RUN-sem-assinatura")"
[[ $NEW =~ ^sha256: && $UNSIGNED =~ ^sha256: && $NEW != "$ORIGINAL" && $UNSIGNED != "$NEW" ]] \
  || { echo "ERRO: digests de teste inválidos" >&2; exit 1; }
sign_image "$PUSH_IMAGE@$NEW" "$SECRETS/cosign.key" "$SECRETS/cosign-senha"

echo "### Mudanças feitas por fora do Git, com acesso de administrador"
"${DEV[@]}" scale deployment/payments-api --replicas=1 >/dev/null
check "réplicas reduzidas à mão voltam a 2" 2/2 "$(eventually 120 2/2 replicas)"
# a imagem tem assinatura válida e passa pelo Kyverno: só o Argo CD pode perceber que ela não está no Git
"${DEV[@]}" set image deployment/payments-api "payments-api=$IMAGE@$NEW" >/dev/null
check "deploy direto, mesmo de imagem assinada, é desfeito" "$IMAGE@$ORIGINAL" \
  "$(eventually 120 "$IMAGE@$ORIGINAL" current_image)"
"${DEV[@]}" rollout status deployment/payments-api --timeout=180s >/dev/null
kubectl delete validatingadmissionpolicybinding paynorte-require-non-root >/dev/null
check "regra de segurança apagada é recriada" \
  "validatingadmissionpolicybinding.admissionregistration.k8s.io/paynorte-require-non-root" \
  "$(eventually 120 "validatingadmissionpolicybinding.admissionregistration.k8s.io/paynorte-require-non-root" binding)"

echo "### Limites dos projetos do Argo CD"
# application <nome> <repositório> <namespace de destino>
application() {
  jq -nc --arg name "$1" --arg repo "$2" --arg namespace "$3" '{
    apiVersion: "argoproj.io/v1alpha1", kind: "Application", metadata: {name: $name, namespace: "argocd"},
    spec: {project: "paynorte-dev", source: {repoURL: $repo, targetRevision: "main", path: "kubernetes/overlays/dev"},
           destination: {server: "https://kubernetes.default.svc", namespace: $namespace}}
  }' | kubectl apply --filename - >/dev/null
}
LAB_REPO="$("${ARGO[@]}" get application payments-api-dev --output jsonpath='{.spec.source.repoURL}')"
application "$RUN-destino" "$LAB_REPO" kube-system
application "$RUN-origem" https://github.com/argoproj/argocd-example-apps.git "$NAMESPACE"
check "destino fora do projeto é recusado" InvalidSpecError "$(eventually 60 InvalidSpecError condition "$RUN-destino")"
check "repositório fora do projeto é recusado" InvalidSpecError "$(eventually 60 InvalidSpecError condition "$RUN-origem")"

echo "### Atualização, com a API sendo consultada o tempo todo"
start_probe
scripts/lab/argocd.sh promote "$NEW"
"${DEV[@]}" rollout status deployment/payments-api --timeout=180s >/dev/null
check "a nova versão está em execução" "$IMAGE@$NEW" "$(current_image)"
NEW_COMMIT="$(lab_head)"

echo "### Tentativas de publicar uma imagem sem assinatura"
before="$(lab_head)"
code=0
scripts/lab/argocd.sh promote "$UNSIGNED" > "$WORK/unsigned.log" 2>&1 || code=$?
check "a promoção recusa a imagem sem assinatura" "1 promoção recusada.*" "$code $(tail -1 "$WORK/unsigned.log")"
check "e não cria commit" "$before" "$(lab_head)"
# alguém burla a promoção e escreve direto no Git
python3 -B scripts/lab/set_digest.py "$SECRETS/gitops/kubernetes/overlays/dev/kustomization.yaml" "$IMAGE" "$UNSIGNED"
scripts/lab/argocd.sh publish-sem-conferir "teste: digest sem assinatura"
# o Argo CD simula a mudança antes de aplicar, e o Kyverno já recusa nessa hora: o Deployment nem chega a mudar
denied() {
  "${ARGO[@]}" get application payments-api-dev --output json | jq -r --arg digest "$UNSIGNED" \
    '[(.status.conditions[]?.message), (.status.operationState.message // empty)]
     | if any(.[]; contains("verify-signatures-lab") and contains($digest)) then "bloqueado" else "" end'
}
check "o Kyverno recusa o commit, e o Argo CD mostra o motivo" bloqueado "$(eventually 120 bloqueado denied)"
check "o Deployment continua com a versão assinada" "$IMAGE@$NEW" "$(current_image)"
check "nenhum pod usa a imagem sem assinatura" 0 "$("${DEV[@]}" get pods --output json \
  | jq --arg digest "$UNSIGNED" '[.items[] | select(any(.spec.containers[]; .image | contains($digest)))] | length')"
check "as 2 réplicas anteriores continuam atendendo" 2 \
  "$("${DEV[@]}" get deployment payments-api --output jsonpath='{.status.readyReplicas}')"

echo "### Rollback pelo Git"
unsigned_commit="$(lab_head)"
scripts/lab/argocd.sh rollback "$NEW_COMMIT"
check "o rollback volta à versão assinada" "$IMAGE@$NEW" "$(current_image)"
before="$(lab_head)"
code=0
scripts/lab/argocd.sh rollback "$unsigned_commit" > "$WORK/unsigned.log" 2>&1 || code=$?
check "rollback para o commit sem assinatura é recusado, sem novo commit" "1 $before" "$code $(lab_head)"
scripts/lab/argocd.sh rollback "$INITIAL_COMMIT"
"${DEV[@]}" rollout status deployment/payments-api --timeout=180s >/dev/null
check "o segundo rollback volta à versão original" "$IMAGE@$ORIGINAL" "$(current_image)"

read -r ok errors < <(score)
check "consultas respondidas durante tudo isso" "[1-9][0-9]{2,}" "$ok"
check "consultas sem resposta" 0 "$errors"

finish "$ROOT/evidence/cluster/gitops.json"
