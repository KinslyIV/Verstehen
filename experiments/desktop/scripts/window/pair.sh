#!/bin/sh
# usage: pair.sh <headless-hyprland-dir> <builds-dir with before/ and after/> <output-dir> <rounds>
# Alternates the two builds in the invisible compositor, one launch per lock.
set -eu
here=$(dirname "$0")
headless=$here/../headless_hyprland
for round in $(seq 1 "$4"); do
	for side in before after; do
		flock /tmp/verstehen-heavy.lock timeout -k 10 600 "$headless/on.sh" "$1" \
			env PYTHONPATH=experiments/desktop uv run --project backend --no-sync python \
			"$here/measure.py" --build "$2/$side" --output "$3/$side-$round.json"
	done
done
