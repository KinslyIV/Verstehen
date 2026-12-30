# Session window measurements (`exp/session-window`)

Both scripts launch the app once on the harness's long lesson (150 exchanges) with the fake model
and a temporary data directory. Build each side into its own directory first, because the backend
serves whatever `VERSTEHEN_SPA_DIR` names; one backend serves every side.

On the laptop, run from the repository root inside the
[invisible compositor](../headless_hyprland/README.md). A side is `name=build-dir[,variant]`:

```sh
out=$(mktemp -d) r=$(mktemp -d /tmp/bh.XXXX)
experiments/desktop/scripts/headless_hyprland/up.sh "$r"
experiments/desktop/scripts/window/pair.sh "$r" "$out" 3 before=$b/fix after=$b/windowed
experiments/desktop/scripts/headless_hyprland/down.sh "$r"
python3 experiments/desktop/scripts/window/summary.py "$out" before after
```

Headless on Pixal, replace the compositor with `xvfb-run -a -s "-screen 0 1920x1080x24"` (and put
`libxcb-cursor` on `LD_LIBRARY_PATH` if it is not installed).

- `probe.py` attributes memory: Chromium's allocator dumps before and after a forced collection, the
  entries request's size and parse time, and the stream sampled twice a second. `--allocations`
  records allocation sites while streaming (use an unminified build for readable names).
- `measure.py` is one measured launch. A run the machine slept through fails and is repeated.
  `--short` stops after open, scroll and stream, and does not poll memory during the stream.
  `--trace` records the renderer's garbage collections and places each long frame gap among them.
- `pair.sh` holds `/tmp/verstehen-heavy.lock` and `/tmp/verstehen-checks.lock` for each launch, so
  no build or test runs beside it. Pass `measure.py` options in `MEASURE_ARGS`.
- A visible row with no element in it counts as blank, in the frame about to paint.

## "Load previous messages"

`load_previous.sh <compositor-dir> <out-dir> <builds-dir> [rounds]` runs `load_previous.py` on the
builds `<builds-dir>/A` and `B` in alternating order; `MODES` picks from `full all jump short`.
Results: [2026-12-30](../../results/laptop/2026-12-30-load-previous/README.md).
Modes `fill`, `plan` and `screens` came with the reworked fill; `SIDES="A C"` picks the builds.
