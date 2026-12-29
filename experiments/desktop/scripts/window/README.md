# Session window measurements (`exp/session-window`)

Both scripts launch the app once on the harness's long lesson (150 exchanges) with the fake model
and a temporary data directory. Build each side into its own directory first, because the backend
serves whatever `VERSTEHEN_SPA_DIR` names.

On the laptop, run from the repository root inside the
[invisible compositor](../headless_hyprland/README.md). "Before" is the branch point, `54b6290e`;
only `app/` differs, so one backend serves both.

```sh
b=$(mktemp -d) out=$(mktemp -d) r=$(mktemp -d /tmp/bh.XXXX)
git worktree add "$b/base" 54b6290e   # then npm ci and npm run build in $b/base/app
cp -r "$b/base/app/build" "$b/before"
npm run build --prefix app && cp -r app/build "$b/after"
experiments/desktop/scripts/headless_hyprland/up.sh "$r"
experiments/desktop/scripts/window/pair.sh "$r" "$b" "$out" 3
experiments/desktop/scripts/headless_hyprland/down.sh "$r"
python3 experiments/desktop/scripts/window/summary.py "$out"
```

Headless on Pixal, replace the compositor with `xvfb-run -a -s "-screen 0 1920x1080x24"` (and put
`libxcb-cursor` on `LD_LIBRARY_PATH` if it is not installed).

- `probe.py` attributes memory: Chromium's allocator dumps before and after a forced collection, the
  entries request's size and parse time, and the stream sampled twice a second. `--allocations`
  records allocation sites while streaming (use an unminified build for readable names).
- `measure.py` is the before/after run. Alternate the two builds, three launches each.
- A visible row with no element in it counts as blank, in the frame about to paint.
