# Wails v3 + WebKitGTK 6.0 Experiment

Minimal throwaway wrapper to benchmark Verstehen inside Wails v3 (GTK 4 + WebKitGTK 6.0) on Arch Linux and compare startup time, memory (PSS), scrolling, demos, PDF.js, and xterm.js against the PySide6 + QtWebEngine shell.

## Build (Arch Linux binary via Docker)

```bash
npm run build --prefix app
bash experiments/wails/build.sh
```

This produces `dist/verstehen-wails` linked against Arch Linux's `gtk4` and `webkitgtk-6.0`,
with the demo request guard in `dist/verstehen-webkit/diagnostics.so`. Keep that directory
next to the binary.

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

## Native demo verifier

The Wails launcher sends demo checks from FastAPI to Go over the private shell socket.
Go runs each check in a separate WebKitGTK view behind the chat, with an ephemeral
session and the native request guard. The result goes back to the agent through the
same demo tool used by the Qt edition.

Run the shared demo verifier fixtures against the WebKitGTK installed in the
`verstehen-wails-build` image. The build command above creates the image. The
host also needs Docker and Xvfb.

```bash
bash experiments/wails/webkit-probe/run.sh
bash experiments/wails/webkit-probe/run.sh --verbose 'failed XHR'
```

Each fixture gets a fresh WebKit process, an ephemeral session, and an opaque
`data:` page. The WebKit extension applies the existing request scheme allowlist.
The report compares console messages, exception text, failed request URLs with
counts, HTTP status codes, and probe values. Browser-specific network error text
is omitted from the comparison. The verbose report shows the raw WebKit events.

Use the harness only with the checked-in fixtures. It disables WebKit's process
sandbox inside a disposable Docker container with external networking disabled,
a read-only filesystem, a separate Xvfb display, and no app data. JavaScript
reports from the page are diagnostics. The Wails app uses WebKit's default sandbox.

To run the same fixtures through a running Wails build in a test environment, pass
its private socket path to the harness. Run the command on the same machine and
network namespace as Wails so the temporary fixture server is reachable.

```bash
python3 experiments/wails/webkit-probe/check.py --socket "$wails_test_socket" \
  backend/tests/fixtures/workers/demo_runs.json
```
