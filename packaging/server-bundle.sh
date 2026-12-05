#!/bin/bash
set -euo pipefail

bundle_dir=${1:-backend/dist/server-bundle}
mkdir -p "$bundle_dir"
rm -f -- "$bundle_dir"/verstehen-*.whl
uv build --wheel --out-dir "$bundle_dir" backend
uv export --project backend --frozen --no-dev --no-emit-project --extra server \
  --format requirements-txt -o "$bundle_dir/requirements.txt"
if grep -qiE '^(pyside6|shiboken6)' "$bundle_dir/requirements.txt"; then
  echo "The server bundle must not require PySide6; keep it in the desktop extra" >&2
  exit 1
fi
