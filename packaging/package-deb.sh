#!/bin/bash
set -euo pipefail

version=$(uv run --project backend python -c 'import tomllib; print(tomllib.load(open("backend/pyproject.toml", "rb"))["project"]["version"])')
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT

install -d "$stage/DEBIAN" "$stage/usr/lib/verstehen/server-bundle" "$stage/usr/bin"
cp -a backend/dist/verstehen/. "$stage/usr/lib/verstehen/"
cp -a backend/dist/server-bundle/. "$stage/usr/lib/verstehen/server-bundle/"
ln -s /usr/lib/verstehen/verstehen "$stage/usr/bin/verstehen"
install -Dm644 packaging/verstehen.desktop "$stage/usr/share/applications/verstehen.desktop"
for size in 32 128 256; do
  install -Dm644 "packaging/icons/${size}x${size}.png" \
    "$stage/usr/share/icons/hicolor/${size}x${size}/apps/verstehen.png"
done

installed_kb=$(du -sk "$stage/usr" | awk '{print $1}')
cat > "$stage/DEBIAN/control" <<EOF
Package: verstehen
Version: ${version}-1
Section: education
Priority: optional
Architecture: amd64
Installed-Size: ${installed_kb}
Maintainer: Verstehen
Depends: libc6, zlib1g, libgl1, libegl1, libwayland-client0, libxcb1, libnss3, libxkbcommon0, libxkbcommon-x11-0, libfontconfig1, libdrm2, libgbm1, libasound2 | libasound2t64, libgssapi-krb5-2, libxcomposite1, libxdamage1, libxrandr2, libxtst6, libxkbfile1, libxshmfence1, libdbus-1-3, libatspi2.0-0 | libatspi2.0-0t64, libxcb-cursor0, libxcb-image0, libxcb-keysyms1, libxcb-render-util0, libxcb-icccm4, libxcb-shape0
Description: A local learning app with an AI tutor
EOF

out="/output/verstehen_${version}-1_amd64.deb"
dpkg-deb --build --root-owner-group "$stage" "$out"
dpkg-deb -I "$out"
dpkg-deb -c "$out" > /output/package-contents-deb.txt
