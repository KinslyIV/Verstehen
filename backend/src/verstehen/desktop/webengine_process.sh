#!/bin/sh
# Qt runs this in place of QtWebEngineProcess, so only Chromium's child processes get mimalloc.
# It is told to purge freed pages at once, reserve 64 MB at a time and use no huge pages.
export MIMALLOC_PURGE_DELAY=0 MIMALLOC_ARENA_EAGER_COMMIT=0
export MIMALLOC_ARENA_RESERVE=65536 MIMALLOC_ALLOW_THP=0
LD_PRELOAD="$VERSTEHEN_WEBENGINE_PRELOAD" exec "$VERSTEHEN_WEBENGINE_PROCESS" "$@"
