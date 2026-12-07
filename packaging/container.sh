#!/bin/bash
set -euo pipefail
group_name=$(getent group "$BUILD_GID" | cut -d: -f1 || true)
if [ -z "$group_name" ]; then
  groupadd -g "$BUILD_GID" builder
  group_name=builder
fi
user_name=$(getent passwd "$BUILD_UID" | cut -d: -f1 || true)
if [ -z "$user_name" ]; then
  useradd -m -u "$BUILD_UID" -g "$group_name" builder
  user_name=builder
fi
mkdir -p /build /cache/npm /cache/uv
chown -R "$BUILD_UID:$BUILD_GID" /build /cache /output
tar -C /source --exclude=.git --exclude=node_modules --exclude=.venv --exclude='./dist' --exclude='./backend/dist' --exclude=build --exclude=.svelte-kit --exclude=verify-output -cf - . | tar -C /build -xf -
chown -R "$BUILD_UID:$BUILD_GID" /build
exec runuser -u "$user_name" -- bash /build/packaging/compile.sh
