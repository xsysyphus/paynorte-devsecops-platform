#!/usr/bin/env bash
# Instala em .tools/ as ferramentas de scripts/tools.lock, sem root, e recusa arquivo com hash diferente.
# Uso: scripts/install-tools.sh [ferramenta ...]   (sem argumento, instala todas)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOCK="$ROOT/scripts/tools.lock"
DEST="${TOOLS_DIR:-$ROOT/.tools}"
BIN="$DEST/bin"
mkdir -p "$BIN" "$DEST/.stamp"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

wanted() {
  local name=$1; shift
  [[ $# -eq 0 ]] && return 0
  local item
  for item in "$@"; do [[ $item == "$name" ]] && return 0; done
  return 1
}

verify() {
  local file=$1 spec=$2 algo=${2%%:*} expected=${2#*:} actual
  case $algo in
    sha256|sha512) actual=$("${algo}sum" "$file" | cut -d' ' -f1) ;;
    *) echo "algoritmo não suportado: $spec" >&2; return 1 ;;
  esac
  if [[ $actual != "$expected" ]]; then
    echo "hash divergente em $(basename "$file"): esperado $expected, obtido $actual" >&2
    return 1
  fi
}

install_one() {
  local name=$1 version=$2 hash=$3 kind=$4 inner=$5 url=$6
  local stamp="$DEST/.stamp/$name" file="$TMP/$name.download"
  if [[ -f $stamp && $(<"$stamp") == "$hash" ]]; then
    echo "ok        $name $version"
    return
  fi
  # aborta transferência parada (menos de 50 KB/s por 20 s) e tenta de novo
  curl -fsSL --proto '=https' --retry 5 --retry-all-errors --speed-limit 50000 --speed-time 20 -o "$file" "$url"
  verify "$file" "$hash"
  case $kind in
    bin) install -m 0755 "$file" "$BIN/$name" ;;
    tgz)
      mkdir -p "$TMP/$name.d"
      tar -xzf "$file" -C "$TMP/$name.d" "$inner"
      install -m 0755 "$TMP/$name.d/$inner" "$BIN/$name"
      ;;
    zip)
      python3 -I -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extract(sys.argv[2], sys.argv[3])' \
        "$file" "$inner" "$TMP/$name.d"
      install -m 0755 "$TMP/$name.d/$inner" "$BIN/$name"
      ;;
    dir)
      mkdir -p "$TMP/$name.d"
      tar -xzf "$file" -C "$TMP/$name.d" --strip-components=1
      rm -rf "${DEST:?}/$name"
      mv "$TMP/$name.d" "$DEST/$name"
      ;;
    *) echo "tipo desconhecido para $name: $kind" >&2; return 1 ;;
  esac
  printf '%s' "$hash" > "$stamp"
  rm -f "$file"
  echo "instalado $name $version"
}

known=()
while IFS='|' read -r name version hash kind inner url; do
  [[ -z $name || $name == \#* ]] && continue
  known+=("$name")
  wanted "$name" "$@" || continue
  install_one "$name" "$version" "$hash" "$kind" "$inner" "$url"
done < "$LOCK"

for requested in "$@"; do
  wanted "$requested" "${known[@]}" || { echo "ferramenta fora do lock: $requested" >&2; exit 1; }
done
