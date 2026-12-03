#!/usr/bin/env bash
# Optimises avatar GLBs for the web: meshopt geometry compression, WebP textures at 1024 px.
#
#   scripts/optimize-avatars.sh [input-dir] [output-dir]
#
# Defaults: input and output are public/avatars (in place). Pass a separate output dir to keep the
# raw exports. Requires pnpm (uses `pnpm dlx @gltf-transform/cli`).
#
# Note: meshopt-compressed files need a meshopt decoder on the client. drei's useGLTF registers one
# by default in drei 10; verify in the browser after switching the assets.
set -euo pipefail

CLIENT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IN_DIR="${1:-$CLIENT_DIR/public/avatars}"
OUT_DIR="${2:-$IN_DIR}"

shopt -s nullglob
files=("$IN_DIR"/*.glb)
if [ ${#files[@]} -eq 0 ]; then
  echo "no .glb files in $IN_DIR" >&2
  exit 1
fi

mkdir -p "$OUT_DIR"
for in_file in "${files[@]}"; do
  name="$(basename "$in_file")"
  tmp_file="$OUT_DIR/.$name.tmp"
  pnpm dlx @gltf-transform/cli optimize "$in_file" "$tmp_file" \
    --compress meshopt \
    --texture-compress webp \
    --texture-size 1024
  mv "$tmp_file" "$OUT_DIR/$name"
  echo "optimised $name"
done
