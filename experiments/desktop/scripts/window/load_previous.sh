#!/bin/sh
# usage: load_previous.sh <headless-hyprland-dir> <output-dir> <builds-dir> [rounds]
# SIDES names the two builds in <builds-dir> (default "A B"), MODES the runs.
# Run from the checkout whose backend serves both builds. A launch holds the heavy and checks locks,
# nothing is held while waiting, and the third identical failure stops everything.
set -u
here=$(dirname "$0")
headless=$here/../headless_hyprland
compositor=$1 output=$2 builds=$3 rounds=${4:-3}
mkdir -p "$output"
: >"$output/failures.txt"
quiet() {
	waited=0
	until env PYTHONPATH=experiments/desktop backend/.venv/bin/python -c \
		'from bench.contention import cores_before; raise SystemExit(cores_before(5) > 4)'; do
		[ "$waited" -ge 300 ] && break
		sleep 15
		waited=$((waited + 20))
	done
}
one() {
	side=$1 mode=$2 round=$3
	file=$output/$mode.$side.$round.json
	while [ ! -f "$file" ]; do
		quiet
		flock -w 900 -E 75 /tmp/verstehen-heavy.lock flock -n -E 75 /tmp/verstehen-checks.lock \
			timeout -k 10 900 "$headless/on.sh" "$compositor" \
			env PYTHONPATH=experiments/desktop:experiments/desktop/scripts/window \
			backend/.venv/bin/python "$here/load_previous.py" --mode "$mode" \
			--build "$builds/$side" --output "$file" >"$output/last.log" 2>&1
		code=$?
		[ "$code" = 0 ] && break
		[ "$code" = 75 ] && { sleep 10; continue; }
		reason=$(grep -E '^[A-Za-z_.]*(Error|Failed|Exit|contended|Exception)|StepFailed|slept|contended' "$output/last.log" | tail -1 | cut -c1-200)
		echo "$mode $side round $round failed: ${reason:-exit $code}"
		cp "$output/last.log" "$output/$mode.$side.$round.failed.log"
		echo "${reason:-exit $code}" >>"$output/failures.txt"
		if [ "$(sort "$output/failures.txt" | uniq -c | sort -rn | awk 'NR==1{print $1}')" -ge 3 ]; then
			echo "STOPPED: three identical failures"
			exit 3
		fi
	done
	echo "done $mode $side $round"
}
set -- ${SIDES:-A B}
for round in $(seq 1 "$rounds"); do
	if [ $((round % 2)) = 1 ]; then order="$1 $2"; else order="$2 $1"; fi
	for mode in ${MODES:-full all jump short}; do
		for side in $order; do
			one "$side" "$mode" "$round"
		done
	done
done
echo LOADPREV-DONE
