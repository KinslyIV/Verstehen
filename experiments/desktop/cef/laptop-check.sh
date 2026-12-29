#!/usr/bin/env bash
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
results=${1:-"$here/../results/laptop/$(date -u +%F-%H%M%S)-cef-shell"}
ulimit -c 0
exec timeout -k 25 110 "$here/../../../backend/.venv/bin/python" "$here/trial_check.py" laptop "$results"
