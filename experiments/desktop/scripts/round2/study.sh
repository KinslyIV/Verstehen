#!/bin/sh
# Usage: study.sh COMPOSITOR_DIR OUTPUT_DIR. One passing qt study run, then it starts 3 alternating pairs.
here=$(dirname "$(realpath "$0")")
root=$1 output=$(realpath -m "$2")
repository=$(realpath "$here/../../../..")
first=$output/round-0-0-qt-nosandbox
guard() {
    "$here/../headless_hyprland/on.sh" "$root" timeout -k 10 10800 \
        backend/.venv/bin/python "$here/guard.py" "$repository" bench "$@"
}
for attempt in 1 2 3; do
    guard run qt-nosandbox --study --machine laptop --output "$first"
    python3 -I -c 'import json,sys; r=json.load(open(sys.argv[1])); c=r["contention"]; print("FIRST", r["failed"], r.get("failed_at"), c["reasons"]); sys.exit(bool(r["failed"]) or c["contended"])' "$first/run.json" && break
    mkdir -p "$output/rejected"
    command cp "$first/run.json" "$output/rejected/first-$attempt.json"
    [ "$attempt" = 3 ] && { echo FINISHED-without-a-passing-run; exit 1; }
done
guard compare qt-nosandbox split-qt-nosandbox --study --pairs 3 --machine laptop --output "$output"
echo FINISHED
