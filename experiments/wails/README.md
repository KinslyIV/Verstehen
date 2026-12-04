# Wails v3 + WebKitGTK 6.0 Experiment

Minimal throwaway wrapper to benchmark Verstehen inside Wails v3 (GTK 4 + WebKitGTK 6.0) on Arch Linux and compare startup time, memory (PSS), scrolling, demos, PDF.js, and xterm.js against the PySide6 + QtWebEngine shell.

## Build (Arch Linux binary via Docker)

```bash
npm run build --prefix app
bash experiments/wails/build.sh
```

This produces `dist/verstehen-wails` linked against Arch Linux's `gtk4` and `webkitgtk-6.0`.

## Run on your Arch laptop

Make sure `gtk4` and `webkitgtk-6.0` are installed (`sudo pacman -S --needed gtk4 webkitgtk-6.0`), then from the Verstehen repo root:

```bash
# Use a throwaway data dir if you don't want to touch your real data:
VERSTEHEN_DATA_DIR=/tmp/verstehen-wails-test ./dist/verstehen-wails

# Or with DevTools enabled:
VERSTEHEN_DEVTOOLS=1 ./dist/verstehen-wails
```

## Quick PSS memory comparison

With the app open, compare against `verstehen` (QtWebEngine):

```bash
# Wails v3 + WebKitGTK 6.0 + Python backend:
ps -eo pid,comm | grep -E 'verstehen-wails|WebKit|python' | while read pid comm; do
  pss=$(awk '/^Pss:/ {print $2}' "/proc/$pid/smaps_rollup" 2>/dev/null || echo 0)
  printf "%-20s %6d MB  (pid %s)\n" "$comm" "$((pss / 1024))" "$pid"
done
```

## Native pickers

The Files panel and the Code session folder picker use Wails' native dialogs.
FastAPI calls the shell over a private Unix socket, then handles the selected paths
through the same attachment and Code APIs as the Qt edition.

## Intentionally out of scope for this experiment

- Demo runner (`DesktopDemoRunner` / Playwright) is unchanged.
- The external-link allowlist is not re-implemented here.
