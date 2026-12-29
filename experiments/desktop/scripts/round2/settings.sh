#!/bin/sh
# Usage: settings.sh COMPOSITOR_DIR OUTPUT_DIR. Three guarded qt / combined-settings pairs.
here=$(dirname "$(realpath "$0")")
root=$1 output=$(realpath -m "$2")
repository=$(realpath "$here/../../../..")
for pass in 1 2 3; do
    "$here/../headless_hyprland/on.sh" "$root" timeout -k 10 5400 \
        backend/.venv/bin/python "$here/guard.py" "$repository" bench \
        compare qt qt-mesa-egl-mmap-16k --pairs 3 --cycles 2 --idle 20 --settle 10 60 \
        --machine laptop --output "$output" && break
done
echo FINISHED
