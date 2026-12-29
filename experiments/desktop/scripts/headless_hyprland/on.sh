#!/bin/sh
# Usage: on.sh DIR command... Runs a command, from the repository, on the compositor of up.sh DIR.
set -eu
here=$(dirname "$(realpath "$0")")
root=$(realpath "$1")
shift
cd "$here/../../../.."
exec env -u DISPLAY -u HYPRLAND_INSTANCE_SIGNATURE XDG_CURRENT_DESKTOP=Hyprland \
    WAYLAND_DISPLAY="$root/runtime/wayland-1" \
    DBUS_SESSION_BUS_ADDRESS="$(head -1 "$root/bus.address")" \
    "$@"
