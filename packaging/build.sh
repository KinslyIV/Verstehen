#!/bin/bash
set -euo pipefail
target="${1:-arch}"
case "$target" in
  arch)
    dockerfile="packaging/Dockerfile"
    tag="verstehen-build"
    ;;
  deb)
    dockerfile="packaging/Dockerfile.debian"
    tag="verstehen-build-deb"
    ;;
  rpm)
    dockerfile="packaging/Dockerfile.fedora"
    tag="verstehen-build-rpm"
    ;;
  *)
    echo "Unknown package target: $target (expected arch, deb, or rpm)" >&2
    exit 1
    ;;
esac
mkdir -p dist
docker build --quiet --tag "$tag" - < "$dockerfile"
docker run --rm \
  -e BUILD_UID="$(id -u)" -e BUILD_GID="$(id -g)" -e BUILD_TARGET="$target" \
  -v "$PWD:/source:ro" -v "$PWD/dist:/output" \
  -v verstehen-npm:/cache/npm -v verstehen-uv:/cache/uv \
  "$tag" bash /source/packaging/container.sh
printf 'Build duration (%s): %s seconds\n' "$target" "$SECONDS"
