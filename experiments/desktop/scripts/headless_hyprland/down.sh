#!/bin/sh
# Usage: down.sh DIR. Stops only what up.sh DIR started (each pid leads its own process group).
root=$(realpath "$1")
for name in hyprland bus; do
    kill -TERM -- "-$(cat "$root/$name.pid")" 2>/dev/null || true
done
