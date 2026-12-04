#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
mkdir -p "$ROOT/dist"

docker build --quiet --tag verstehen-wails-build - < "$ROOT/experiments/wails/Dockerfile.arch"
docker run --rm \
  -u "$(id -u):$(id -g)" \
  -e HOME=/tmp \
  -e GOCACHE=/tmp/gocache \
  -e GOPATH=/tmp/gopath \
  -v "$ROOT:/src" \
  -w /src/experiments/wails \
  verstehen-wails-build \
  bash -lc '
    set -e
    mkdir -p /src/dist/verstehen-webkit
    gcc -Wall -Wextra -Werror -fPIC -shared webkit-probe/extension.c \
      -o /src/dist/verstehen-webkit/diagnostics.so \
      $(pkg-config --cflags --libs webkitgtk-web-process-extension-6.0)
    CGO_ENABLED=1 go build -o /src/dist/verstehen-wails .
  '

ls -lh "$ROOT/dist/verstehen-wails"
