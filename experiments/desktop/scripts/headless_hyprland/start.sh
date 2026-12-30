#!/bin/sh
# Usage: start.sh NEW_DIR. A private, invisible Hyprland on the AMD GPU; see README.md.
set -eu
here=$(dirname "$(realpath "$0")")
root=$(realpath -m "$1")
mkdir -p "$root/runtime" "$root/home" "$root/bin"
chmod 700 "$root/runtime"
g++ -shared -fPIC -O2 "$here/render_node.cpp" -o "$root/render_node.so"
# Nothing may reach the real session's systemd or D-Bus environment.
for name in systemctl dbus-update-activation-environment; do
    printf '#!/bin/sh\necho "%s $*" >> "%s/stubbed.log"\n' "$name" "$root" > "$root/bin/$name"
    chmod 700 "$root/bin/$name"
done
exec env -i HOME="$root/home" XDG_RUNTIME_DIR="$root/runtime" PATH="$root/bin:/usr/bin" \
    LANG=C.UTF-8 XDG_CURRENT_DESKTOP=Hyprland LIBSEAT_BACKEND=none \
    HYPRLAND_NO_SD_VARS=1 HYPRLAND_NO_SD_TARGET=1 HYPRLAND_NO_SD_NOTIFY=1 \
    HYPRLAND_NO_CRASHREPORTER=1 BENCH_XWAYLAND="${BENCH_XWAYLAND:-0}" \
    BENCH_MODE="${BENCH_MODE:-1920x1080@60}" BENCH_SCALE="${BENCH_SCALE:-1}" \
    dbus-run-session -- env LD_PRELOAD="$root/render_node.so" \
    BENCH_RENDER_NODE="${BENCH_RENDER_NODE:-/dev/dri/renderD129}" \
    Hyprland -c "$here/hyprland.lua"
