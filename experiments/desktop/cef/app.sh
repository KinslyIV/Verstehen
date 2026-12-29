#!/usr/bin/env bash
set -euo pipefail
umask 077
mode=${1:-cef}
case "$mode" in
  cef|qt) ;;
  *) echo "Usage: $0 [cef|qt]" >&2; exit 2 ;;
esac
probe=$(cd "$(dirname "$0")" && pwd)
cd "$probe/../../.."
python="$PWD/backend/.venv/bin/python"
mkdir -p "$probe/.venv/probe"
scratch=$(mktemp -d "$probe/.venv/probe/$mode-app-XXXXXXXX")
echo "$scratch"
export HOME="$scratch/home" SHELL=/bin/bash
export XDG_CONFIG_HOME="$scratch/config" XDG_DATA_HOME="$scratch/home-data" XDG_CACHE_HOME="$scratch/cache"
export VERSTEHEN_DATA_DIR="$scratch/data" VERSTEHEN_SPA_DIR="${VERSTEHEN_SPA_DIR:-$PWD/app/build}"
export VERSTEHEN_FAKE_MODEL_SCRIPT="$PWD/app/verify/scripts/question-probe-answer.json"
export PYDANTIC_AI_NO_BANNER=1
unset VERSTEHEN_SERVER QTWEBENGINE_DISABLE_SANDBOX QTWEBENGINE_CHROMIUM_FLAGS
mkdir -p "$HOME" "$VERSTEHEN_DATA_DIR"
pids=()
cleanup() {
  rm -f -- "$scratch/bootstrap.json"
  kill -TERM "${pids[@]}" 2>/dev/null || true
  wait "${pids[@]}" || true
}
trap cleanup EXIT
if [[ $mode == cef ]]; then
  port=${QTWEBENGINE_REMOTE_DEBUGGING:-29480}
  "$python" "$probe/serve.py" "$scratch/bootstrap.json" > "$scratch/backend.log" 2>&1 &
  pids+=("$!")
  QTWEBENGINE_REMOTE_DEBUGGING="$port" "$probe/.venv/bin/python" "$probe/probe.py" \
    --enable-sandbox --hold > "$scratch/cef.log" 2>&1 &
  browser_pid=$!
  pids+=("$browser_pid")
  for unused in {1..100}; do
    if grep -qx 'You are adequately sandboxed\.' "$scratch/cef.log" && [[ -s $scratch/bootstrap.json ]]; then
      break
    fi
    sleep .2
  done
  grep -qx 'You are adequately sandboxed\.' "$scratch/cef.log"
else
  port=${QTWEBENGINE_REMOTE_DEBUGGING:-29479}
  QTWEBENGINE_REMOTE_DEBUGGING="127.0.0.1:$port" "$python" -m verstehen.desktop \
    > "$scratch/qt.log" 2>&1 &
  browser_pid=$!
  pids+=("$browser_pid")
fi
"$python" "$probe/app_smoke.py" "$browser_pid" "$port" "$scratch" "$mode"
