#!/bin/sh
set -eu
: "${WAYLAND_DISPLAY:?Run this from a Wayland session}"
cd "$(dirname "$0")"
unset DISPLAY
exec "${CEF_PYTHON:-.venv/bin/python}" probe.py --ozone wayland --enable-sandbox --namespace-only
