#!/bin/sh
# Usage: settings.sh COMPOSITOR_DIR OUTPUT_DIR BENCH_ARGS... A guarded `bench compare`, resumed twice.
here=$(dirname "$(realpath "$0")")
root=$1 output=$(realpath -m "$2")
repository=$(realpath "$here/../../../..")
shift 2
for pass in 1 2 3; do
    "$here/../headless_hyprland/on.sh" "$root" timeout -k 10 5400 \
        backend/.venv/bin/python "$here/guard.py" "$repository" bench \
        compare "$@" --machine laptop --output "$output" && break
done
echo FINISHED
