#!/bin/sh
# usage: pair.sh <headless-hyprland-dir> <output-dir> <rounds> name=build-dir[,variant]...
# Alternates the sides in the invisible compositor, one launch per lock, three tries per launch.
set -u
here=$(dirname "$0")
headless=$here/../headless_hyprland
compositor=$1 output=$2 rounds=$3
shift 3
for round in $(seq 1 "$rounds"); do
	for side in "$@"; do
		name=${side%%=*} build=${side#*=} variant=qt
		case $build in *,*) variant=${build#*,} build=${build%,*} ;; esac
		for try in 1 2 3; do
			flock /tmp/verstehen-heavy.lock timeout -k 10 600 "$headless/on.sh" "$compositor" \
				env PYTHONPATH=experiments/desktop uv run --project backend --no-sync python \
				"$here/measure.py" --build "$build" --variant "$variant" \
				--output "$output/$name.$round.json" && break
			echo "$name round $round: try $try failed"
		done
	done
	first=$1
	shift
	set -- "$@" "$first"
done
