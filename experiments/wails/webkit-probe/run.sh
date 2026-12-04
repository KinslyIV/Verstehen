#!/bin/bash
set -euo pipefail

probe_dir="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$probe_dir/../../.." && pwd)"
fixtures="$repo/backend/tests/fixtures/workers/demo_runs.json"
display_file="$(mktemp)"
Xvfb -nolisten tcp -ac -screen 0 1280x720x24 -displayfd 3 3>"$display_file" &
display_pid=$!
trap 'kill "$display_pid" 2>/dev/null || true; rm -f "$display_file"' EXIT

for (( attempt = 0; attempt < 50; attempt++ )); do
    [[ -s "$display_file" ]] && break
    sleep 0.1
done
if [[ ! -s "$display_file" ]]; then
    echo "The temporary Xvfb display did not start." >&2
    exit 1
fi
display_number="$(<"$display_file")"

docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
    --tmpfs /tmp:exec,mode=1777 --shm-size 256m \
    --user "$(id -u):$(id -g)" \
    -v "/tmp/.X11-unix/X$display_number:/tmp/.X11-unix/X$display_number:ro" \
    -v "$probe_dir/..:/wails:ro" -v "$fixtures:/fixtures.json:ro" \
    -e "DISPLAY=:$display_number" -e GDK_BACKEND=x11 -e GSETTINGS_BACKEND=memory \
    -e XDG_CACHE_HOME=/tmp/cache -e XDG_CONFIG_HOME=/tmp/config -e XDG_DATA_HOME=/tmp/data \
    -e WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1 \
    -e VERSTEHEN_WEBKIT_EXTENSION_DIR=/tmp/extensions \
    verstehen-wails-build bash -euc '
        mkdir -p "$VERSTEHEN_WEBKIT_EXTENSION_DIR"
        gcc -Wall -Wextra -Werror -fPIC -shared /wails/webkit-probe/extension.c \
            -o "$VERSTEHEN_WEBKIT_EXTENSION_DIR/diagnostics.so" \
            $(pkg-config --cflags --libs webkitgtk-web-process-extension-6.0)
        gcc -Wall -Wextra -Werror /wails/webkit-probe/probe.c /wails/demo_view.c -o /tmp/webkit-probe \
            $(pkg-config --cflags --libs webkitgtk-6.0 json-glib-1.0)
        python /wails/webkit-probe/check.py /tmp/webkit-probe /fixtures.json "$@"
    ' bash "$@"
