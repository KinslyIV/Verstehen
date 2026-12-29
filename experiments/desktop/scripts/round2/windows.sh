#!/bin/sh
# Usage: windows.sh COMPOSITOR_DIR LOG. Every 10 s, the pid, mapping and window system of each window.
while true; do
    XDG_RUNTIME_DIR="$1/runtime" timeout 3 hyprctl -i 0 clients |
        awk -v now="$(date +%s)" '$1 == "mapped:" { m = $2 } $1 == "pid:" { p = $2 }
            $1 == "xwayland:" { print now, "pid=" p, "mapped=" m, "xwayland=" $2 }' >> "$2"
    sleep 10
done
