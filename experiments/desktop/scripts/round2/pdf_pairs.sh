#!/bin/sh
# Usage: pdf_pairs.sh COMPOSITOR_DIR OUTPUT_DIR AFTER_CHECKOUT. Three alternating before/after pairs.
here=$(dirname "$(realpath "$0")")
root=$1 output=$(realpath -m "$2") after=$(realpath "$3")
before=$(realpath "$here/../../../..")
on="$here/../headless_hyprland/on.sh $root"
for entry in 1:before 1:after 2:after 2:before 3:before 3:after; do
    pair=${entry%:*} side=${entry#*:}
    [ "$side" = before ] && checkout=$before || checkout=$after
    target=$output/$side/$pair
    for attempt in 1 2 3; do
        $on timeout -k 10 3600 "$checkout/backend/.venv/bin/python" "$here/guard.py" "$checkout" pdf "$target"
        python3 -I -c 'import json,sys; r=json.load(open(sys.argv[1])); c=r["contention"]; print("RESULT", sys.argv[2], r["failed"], c["contended"], c["reasons"]); sys.exit(bool(r["failed"]) or c["contended"])' "$target/run.json" "$entry" && break
        rm -rf "$target-rejected-$attempt"
        mv "$target" "$target-rejected-$attempt"
    done
done
echo FINISHED
