#!/bin/sh
# Usage: screen.sh COMPOSITOR_DIR OUTPUT_DIR NAME=VARIANT... One clean run each, committed after each.
# STOP_AT (epoch seconds) starts no run after that time.
here=$(dirname "$(realpath "$0")")
root=$1 output=$(realpath -m "$2")
shift 2
cd "$here/../../../.." || exit 1
on="experiments/desktop/scripts/headless_hyprland/on.sh $root"
for entry in "$@"; do
    name=${entry%%=*} variant=${entry#*=}
    for attempt in 1 2 3; do
        [ "${STOP_AT:-0}" -gt 0 ] && [ "$(date +%s)" -ge "$STOP_AT" ] && break 2
        PYTHONPATH=experiments/desktop uv run --project backend --no-sync python "$here/quiet.py"
        $on make desktop-bench VARIANT="$variant" \
            ARGS="--cycles 2 --idle 20 --settle 10 60 --machine laptop --output $output/$name" > /dev/null
        if python3 -I -c 'import json,sys; r=json.load(open(sys.argv[1])); print("RESULT", sys.argv[2], r["failed"], r["contention"]["contended"], r["contention"]["reasons"]); sys.exit(bool(r["failed"]) or r["contention"]["contended"])' "$output/$name/run.json" "$name"; then
            break
        fi
        rm -rf "$output/$name-rejected-$attempt"
        mv "$output/$name" "$output/$name-rejected-$attempt"
    done
    git add "$output"
    git commit -qm "Screen the $name desktop setting on the laptop

Co-Authored-By: Claude Sonnet 5.6 <noreply@anthropic.com>" && git push -q 2>&1 | tail -1
done
echo FINISHED
