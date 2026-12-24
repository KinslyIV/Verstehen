#!/bin/bash
set -euo pipefail

if [[ $(uname -s) != Darwin ]]; then
  echo "Run make app-macos on macOS." >&2
  exit 1
fi

uv sync --project backend --locked
npm ci --prefix app
npm run build --prefix app
npm run build:drawing-pad --prefix app
bash packaging/server-bundle.sh
(
  cd backend
  uv run pyinstaller --noconfirm packaging/verstehen.spec
)

version=$(uv run --project backend python -c 'from importlib.metadata import version; print(version("verstehen"))')
arch=$(uname -m)
bundle=backend/dist/Verstehen.app
mkdir -p dist
image="dist/verstehen-${version}-macos-${arch}.dmg"
lipo "$bundle/Contents/MacOS/verstehen" -verify_arch "$arch"

temp_dir=$(mktemp -d "${TMPDIR:-/tmp}/verstehen-macos.XXXXXX")
detach_image() {
  local delay
  for delay in 1 2 4; do
    if hdiutil detach "$temp_dir/mounted"; then return 0; fi
    sleep "$delay"
  done
  hdiutil detach "$temp_dir/mounted"
}

cleanup() {
  if [[ -d "$temp_dir/mounted/Verstehen.app" ]]; then
    detach_image || exit 1
  fi
  rm -rf "$temp_dir"
}
trap cleanup EXIT
mkdir "$temp_dir/staging" "$temp_dir/mounted"
ditto "$bundle" "$temp_dir/staging/Verstehen.app"
ln -s /Applications "$temp_dir/staging/Applications"
hdiutil create -ov -format UDZO -volname Verstehen -srcfolder "$temp_dir/staging" "$temp_dir/Verstehen.dmg"
hdiutil attach -nobrowse -readonly -mountpoint "$temp_dir/mounted" "$temp_dir/Verstehen.dmg"
mounted_app="$temp_dir/mounted/Verstehen.app"
codesign --verify --deep --strict "$mounted_app"
test -f "$mounted_app/Contents/Resources/server-bundle/requirements.txt"
uv run --project backend python packaging/smoke.py "$mounted_app/Contents/MacOS/verstehen"
detach_image || { trap - EXIT; exit 1; }
mv "$temp_dir/Verstehen.dmg" "$image"
printf 'Built %s\n' "$image"
