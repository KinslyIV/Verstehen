#!/usr/bin/env bash
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
version=147.0.dev1324
wheel="cefpython3-$version-cp310.cp311.cp312.cp313.cp314-cp310.cp311.cp312.cp313.cp314-manylinux_2_34_x86_64.whl"
digest=29a583c423c565d871cde4a00a47cc6939ff3ada0a6e2640322ea6dd8a39ce83
venv="$here/.venv"

if [[ ! -x "$venv/bin/python" ]]; then
  uv venv --python 3.14 "$venv"
fi
(
  cd "$venv"
  if ! printf '%s  %s\n' "$digest" "$wheel" | sha256sum --check --status 2>/dev/null; then
    curl -fL --retry 2 --max-time 180 "https://github.com/cztomczak/cefpython/releases/download/v$version/$wheel" -o "$wheel"
  fi
  printf '%s  %s\n' "$digest" "$wheel" | sha256sum --check
  uv pip install --python bin/python "$wheel" 'pydantic==2.14.3'
)
