#!/usr/bin/env bash
# Espelho das imagens de terceiros do laboratório, para a máquina da AWS, que não tem internet.
# Quem carrega este arquivo está na raiz do projeto, com as ferramentas no PATH, e define WORK (pasta temporária).
#
# Cada registro de origem passa por um registry:3 em modo cache, que guarda o manifest original e só a versão linux/amd64.
# O digest não muda: os manifests do projeto continuam fixados nas mesmas imagens, e o containerd confere cada uma.

MIRROR_ACCEPT='application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json,
  application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json'
MIRROR_ACCEPT="$(tr -d '\n' <<< "$MIRROR_ACCEPT" | tr -s ' ')"
MIRROR_REGISTRY_IMAGE="$(grep -oE 'docker\.io/library/registry:3@sha256:[0-9a-f]{64}' scripts/lab/cluster.sh)"
MIRROR_HARDENED=(--read-only --cap-drop ALL --security-opt no-new-privileges --tmpfs /tmp:size=64m)

# Toda imagem de terceiros do laboratório, como está nos manifests: o nó do Kind, o registro e as do cluster.
lab_images() {
  local render="$WORK/render" version chart
  version="$(sed -nE 's/^VERSION=(v[0-9.]+)$/\1/p' scripts/lab/argocd.sh)"
  chart=".tools/charts/kyverno-$(sed -nE 's/^CHART_VERSION=([0-9.]+)$/\1/p' scripts/lab/kyverno.sh).tgz"
  [[ -s .tools/manifests/argocd-$version.yaml && -s $chart ]] \
    || { echo "faltam o manifesto do Argo CD ou o chart do Kyverno em .tools: rode o laboratório local uma vez" >&2; return 1; }
  mkdir -p "$render"
  cp argocd/lab/*.yaml "$render/"
  cp ".tools/manifests/argocd-$version.yaml" "$render/install.yaml"
  {
    grep -E '^(NODE|REGISTRY)_IMAGE=' scripts/lab/cluster.sh
    kubectl kustomize "$render"
    HELM_CACHE_HOME="$WORK/helm" HELM_CONFIG_HOME="$WORK/helm" HELM_DATA_HOME="$WORK/helm" \
      helm template kyverno "$chart" --namespace kyverno --values kyverno/lab/values.yaml
    kubectl kustomize kubernetes/overlays/dev
    kubectl kustomize observability
  } | grep -oE '[a-z0-9][a-z0-9._/:-]*@sha256:[0-9a-f]{64}' | grep -v '^paynorte-registry' | sort -u
}

# split_image <referência>: imprime "registro repositório digest", com o registro padrão e o library/ do Docker Hub
split_image() {
  local name=${1%@*} digest=${1#*@} registry repository
  [[ ${name##*/} == *:* ]] && name=${name%:*}
  registry=${name%%/*}
  if [[ $name != */* || ($registry != *.* && $registry != *:*) ]]; then
    registry=docker.io
    repository=$name
  else
    repository=${name#*/}
  fi
  [[ $registry == docker.io && $repository != */* ]] && repository="library/$repository"
  echo "$registry $repository $digest"
}

upstream() { if [[ $1 == docker.io ]]; then echo https://registry-1.docker.io; else echo "https://$1"; fi; }

# get_manifest <endereço> <repositório> <digest> <arquivo>: baixa e confere se o conteúdo bate com o digest
get_manifest() {
  curl --silent --show-error --fail --retry 3 --max-time 120 --header "Accept: $MIRROR_ACCEPT" --output "$4" \
    "$1/v2/$2/manifests/$3"
  [[ "sha256:$(sha256sum "$4" | cut -d' ' -f1)" == "$3" ]] || { echo "ERRO: o manifest de $2 não confere com $3" >&2; return 1; }
}

# fetch_image <endereço do cache> <repositório> <digest>: passa o manifest, a versão amd64 e as camadas pelo cache
fetch_image() {
  local base=$1 repository=$2 digest=$3 file="$WORK/manifest.json" child blob
  get_manifest "$base" "$repository" "$digest" "$file"
  if jq -e 'has("manifests")' "$file" >/dev/null; then
    child="$(jq -r '[.manifests[] | select(.platform.os == "linux" and .platform.architecture == "amd64")][0].digest // empty' "$file")"
    [[ -n $child ]] || { echo "ERRO: $repository@$digest não tem versão linux/amd64" >&2; return 1; }
    get_manifest "$base" "$repository" "$child" "$file"
  fi
  for blob in $(jq -r '.config.digest, .layers[].digest' "$file"); do
    # o cache confere o digest de cada camada antes de guardar
    curl --silent --show-error --fail --retry 3 --max-time 1800 --output /dev/null "$base/v2/$repository/blobs/$blob"
  done
}

# start_registry <nome> <pasta de dados> <configuração>: sobe um registry:3 só nesta máquina e devolve o endereço
start_mirror_registry() {
  local base
  chmod 644 "$3"
  docker run --detach --rm --name "$1" --user "$(id -u):$(id -g)" "${MIRROR_HARDENED[@]}" \
    --volume "$2:/var/lib/registry" --volume "$3:/etc/distribution/config.yml:ro" \
    --publish 127.0.0.1::5000 "$MIRROR_REGISTRY_IMAGE" >/dev/null
  base="http://$(docker port "$1" 5000/tcp | head -1)"
  for _ in $(seq 1 30); do
    curl --silent --fail --max-time 2 "$base/v2/" >/dev/null && { echo "$base"; return 0; }
    sleep 1
  done
  echo "ERRO: o registro $1 não respondeu" >&2
  docker logs --tail 20 "$1" >&2
  return 1
}

# mirror_registry <registro> <pasta do espelho> <repositório digest>...: busca as imagens de um registro de origem
mirror_registry() {
  local registry=$1 out=$2 root="$WORK/cache/$1" config="$WORK/cache/$1.yml" name="paynorte-cache-$$" base entry
  shift 2
  mkdir -p "$root"
  # sem conferir as outras plataformas do índice: o espelho só guarda a amd64
  printf '%s\n' 'version: 0.1' 'log: {level: error}' 'storage: {filesystem: {rootdirectory: /var/lib/registry}}' \
    'http: {addr: ":5000"}' "proxy: {remoteurl: \"$(upstream "$registry")\"}" \
    'validation: {manifests: {indexes: {platforms: none}}}' > "$config"
  base="$(start_mirror_registry "$name" "$root" "$config")"
  for entry in "$@"; do
    echo "  $registry/${entry% *}"
    # shellcheck disable=SC2086
    fetch_image "$base" $entry || { docker rm --force "$name" >/dev/null; return 1; }
  done
  docker rm --force "$name" >/dev/null
  # os blobs são endereçados pelo conteúdo; cada repositório ganha o registro de origem na frente do nome
  mkdir -p "$out/docker/registry/v2/blobs" "$out/docker/registry/v2/repositories/$registry"
  cp -a "$root/docker/registry/v2/blobs/." "$out/docker/registry/v2/blobs/"
  cp -a "$root/docker/registry/v2/repositories/." "$out/docker/registry/v2/repositories/$registry/"
}

# build_mirror <pasta do espelho> <commit da imagem aprovada>: monta o espelho, confere cada imagem e inclui a da API
build_mirror() {
  local out=$1 approved=$2 images registry entries config base image
  images="$(lab_images)"
  for registry in $(while read -r image; do split_image "$image"; done <<< "$images" | cut -d' ' -f1 | sort -u); do
    mapfile -t entries < <(while read -r image; do split_image "$image"; done <<< "$images" \
      | awk -v r="$registry" '$1 == r { print $2, $3 }')
    mirror_registry "$registry" "$out" "${entries[@]}"
  done
  config="$WORK/espelho.yml"
  printf '%s\n' 'version: 0.1' 'log: {level: error}' 'storage: {filesystem: {rootdirectory: /var/lib/registry}}' \
    'http: {addr: ":5000"}' 'validation: {manifests: {indexes: {platforms: none}}}' > "$config"
  base="$(start_mirror_registry "paynorte-espelho-$$" "$out" "$config")"
  while read -r image; do
    read -r registry repository digest <<< "$(split_image "$image")"
    curl --silent --fail --head --output /dev/null --header "Accept: $MIRROR_ACCEPT" \
      "$base/v2/$registry/$repository/manifests/$digest" || { echo "ERRO: $image ficou fora do espelho" >&2; return 1; }
  done <<< "$images"
  echo "  $(wc -l <<< "$images") imagens conferidas no espelho, pelo digest"
  image="${base#http://}/paynorte/payments-api:$approved"
  docker tag "paynorte-payments-api:$approved" "$image"
  docker push --quiet "$image" >/dev/null
  docker rmi "$image" >/dev/null
  docker rm --force "paynorte-espelho-$$" >/dev/null
  echo "  imagem aprovada da API incluída: commit ${approved:0:7}"
}
