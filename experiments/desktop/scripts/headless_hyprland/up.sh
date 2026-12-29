#!/bin/sh
# Usage: up.sh NEW_SHORT_DIR. Starts the compositor, its screen and a bus with no activation.
set -eu
here=$(dirname "$(realpath "$0")")
root=$(realpath -m "$1")
mkdir -p "$root"
setsid nohup timeout 8h "$here/start.sh" "$root" > "$root/hyprland.out" 2>&1 &
echo $! > "$root/hyprland.pid"
setsid nohup timeout 8h dbus-daemon --config-file="$here/bus.conf" --nofork --print-address=1 \
    > "$root/bus.address" 2> "$root/bus.log" &
echo $! > "$root/bus.pid"
for _ in $(seq 50); do
    [ -S "$root/runtime/wayland-1" ] && break
    sleep 0.2
done
sleep 2
XDG_RUNTIME_DIR="$root/runtime" hyprctl -i 0 output create headless BENCH
