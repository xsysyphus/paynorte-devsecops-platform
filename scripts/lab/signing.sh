#!/usr/bin/env bash
# Assinatura com chave local, usada só no laboratório. No pipeline, a assinatura é keyless e não existe chave guardada.
# Quem carrega este arquivo define antes SECRETS (pasta fora do Git) e WORK (pasta temporária).

ensure_signing_key() {
  [[ -s "${SECRETS:?}/cosign.key" && -s "$SECRETS/cosign.pub" && -s "$SECRETS/cosign-senha" ]] && return 0
  openssl rand -hex 24 | tr -d '\n' > "$SECRETS/cosign-senha"
  COSIGN_PASSWORD="$(< "$SECRETS/cosign-senha")" cosign generate-key-pair \
    --output-key-prefix "$SECRETS/cosign" >/dev/null 2>&1
}

# sign_image <imagem@digest> <chave privada> <arquivo com a senha>
sign_image() {
  [[ $1 =~ @sha256:[0-9a-f]{64}$ ]] || { echo "assine pelo digest, nunca pela tag" >&2; return 2; }
  # sem Fulcio, Rekor nem carimbo de tempo: a assinatura fica só no registro local
  cosign signing-config create --out "${WORK:?}/signing-config.json" >/dev/null 2>&1
  COSIGN_PASSWORD="$(< "$3")" cosign sign --yes --key "$2" --signing-config "$WORK/signing-config.json" "$1" \
    > "$WORK/cosign.log" 2>&1 || { cat "$WORK/cosign.log" >&2; return 1; }
}

# Aplica a política que exige a assinatura do laboratório, com a chave pública gerada nesta máquina.
apply_signature_policy() {
  python3 -B - "$SECRETS/cosign.pub" kyverno/lab/verify-signatures.yaml > "$WORK/verify-signatures.yaml" <<'PYTHON'
import sys
from pathlib import Path

key, template = (Path(name).read_text(encoding="utf-8") for name in sys.argv[1:3])
marker = "            CHAVE_PUBLICA\n"
if template.count(marker) != 1 or not key.startswith("-----BEGIN PUBLIC KEY-----"):
    sys.exit("modelo da política ou chave pública inválidos")
sys.stdout.write(template.replace(marker, "".join(f"            {line}\n" for line in key.strip().splitlines())))
PYTHON
  kubectl apply --filename "$WORK/verify-signatures.yaml"
}

# image_variant <repositório> <digest de origem> <rótulo>: cria e envia uma imagem de teste com o mesmo conteúdo e um
# rótulo diferente, o que muda o digest, e devolve o digest novo. Precisa do Docker.
image_variant() {
  local repository=$1 source=$2 label=$3
  printf 'FROM %s@%s\nLABEL paynorte.teste="%s"\n' "$repository" "$source" "$label" \
    | docker buildx build --quiet --load --provenance=false --tag "$repository:$label" - >/dev/null
  docker push --quiet "$repository:$label" >/dev/null
  docker image inspect "$repository:$label" --format '{{range .RepoDigests}}{{println .}}{{end}}' \
    | sed -nE "s#^$repository@(sha256:[0-9a-f]{64})\$#\1#p" | head -1
}
