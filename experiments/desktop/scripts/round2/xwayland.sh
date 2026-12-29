#!/bin/sh
# Usage: xwayland.sh COMPOSITOR_DIR. Prints the DISPLAY of that compositor's own XWayland.
pid=$(cat "$1/hyprland.pid")
for socket in $(ss -xlpn | awk '/Hyprland|Xwayland/ && match($0, /\/tmp\/\.X11-unix\/X[0-9]+ /) {
        name = substr($0, RSTART + 16, RLENGTH - 17); match($0, /pid=[0-9]+/)
        print name ":" substr($0, RSTART + 4, RLENGTH - 4) }'); do
    owner=${socket#*:}
    if [ "$(ps -o pgid= -p "$owner" | tr -d ' ')" = "$pid" ]; then
        echo ":${socket%:*}"
        exit 0
    fi
done
exit 1
