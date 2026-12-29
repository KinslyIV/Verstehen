#!/bin/sh
# usage: [MEASURE_ARGS=--short] pair.sh <headless-hyprland-dir> <output-dir> <rounds> name=build-dir[,variant]...
# Alternates the sides in the invisible compositor, three tries per launch.
# A launch holds the heavy and the checks lock, and never waits while holding either.
set -u
here=$(dirname "$0")
headless=$here/../headless_hyprland
compositor=$1 output=$2 rounds=$3
shift 3
quiet() {
	until env PYTHONPATH=experiments/desktop backend/.venv/bin/python -c \
		'from bench.contention import cores_before; raise SystemExit(cores_before(5) > 4)'; do
		sleep 15
	done
}
for round in $(seq 1 "$rounds"); do
	for side in "$@"; do
		name=${side%%=*} build=${side#*=} variant=qt
		case $build in *,*) variant=${build#*,} build=${build%,*} ;; esac
		try=1
		while [ "$try" -le 3 ]; do
			quiet
			# shellcheck disable=SC2086
			flock -w 900 -E 75 /tmp/verstehen-heavy.lock flock -n -E 75 /tmp/verstehen-checks.lock \
				timeout -k 10 600 "$headless/on.sh" "$compositor" \
				env PYTHONPATH=experiments/desktop uv run --project backend --no-sync python \
				"$here/measure.py" --build "$build" --variant "$variant" ${MEASURE_ARGS:-} \
				--output "$output/$name.$round.json"
			case $? in
			0) break ;;
			75) sleep 10 ;;
			*)
				echo "$name round $round: try $try failed"
				try=$((try + 1))
				;;
			esac
		done
	done
	first=$1
	shift
	set -- "$@" "$first"
done
