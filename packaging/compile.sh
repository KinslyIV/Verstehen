#!/bin/bash
set -euo pipefail
cd /build
export npm_config_cache=/cache/npm UV_CACHE_DIR=/cache/uv
uv sync --project backend --locked
npm ci --prefix app
npm run build --prefix app
npm run build:drawing-pad --prefix app
cd backend
uv run pyinstaller --noconfirm packaging/verstehen.spec
cd ..
test ! -e backend/dist/verstehen/_internal/claude_agent_sdk/_bundled/claude || { echo "The frozen app must not bundle the Claude Code CLI; filter it in verstehen.spec"; exit 1; }
uv run --project backend python packaging/smoke.py backend/dist/verstehen/verstehen
bash packaging/server-bundle.sh
case "${BUILD_TARGET:-arch}" in
  arch)
    cd packaging
    PKGDEST=/output makepkg --force --nodeps
    pacman -Qp /output/verstehen-*.pkg.tar.zst
    pacman -Qlp /output/verstehen-*.pkg.tar.zst > /output/package-contents.txt
    cd ..
    ;;
  deb)
    bash packaging/package-deb.sh
    ;;
  rpm)
    bash packaging/package-rpm.sh
    ;;
  *)
    echo "Unknown BUILD_TARGET: ${BUILD_TARGET}" >&2
    exit 1
    ;;
esac
du -sh backend/dist/verstehen
