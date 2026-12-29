#!/bin/sh
# Usage: round3.sh COMPOSITOR_DIR. Three-way refresh, then the study session; commits between them.
here=$(dirname "$(realpath "$0")")
root=$1
cd "$here/../../../.." || exit 1
export BENCH_DISPLAY
BENCH_DISPLAY=$("$here/xwayland.sh" "$root") || exit 1
results=experiments/desktop/results/laptop
publish() {
    git add "$results"
    git commit -qm "$1

Co-Authored-By: Claude Sonnet 5.6 <noreply@anthropic.com>" && git push -q origin HEAD:exp/desktop-laptop-round2 2>&1 | tail -1
}
"$here/windows.sh" "$root" /tmp/verstehen-windows3.log &
watcher=$!
"$here/settings.sh" "$root" "$results/2026-12-29-three-way-2" \
    qt-nosandbox split-qt-nosandbox cef --pairs 2 --cycles 2 --idle 20 --settle 10 60
publish "Refresh the three-way comparison with the PDF worker merged"
echo THREEWAY-DONE
"$here/settings.sh" "$root" "$results/2026-12-29-study" \
    qt-nosandbox split-qt-nosandbox --pairs 3 --study
publish "Record the study session on Qt and split Qt"
kill $watcher
echo ROUND3-DONE
