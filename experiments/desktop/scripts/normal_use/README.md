# Memory and latency in normal use

Runs builds of the app through two scripted sessions on the invisible compositor of
[`headless_hyprland`](../headless_hyprland/README.md), with a temporary data dir and the scripted
model, and writes raw JSON and per-process tables after every run.

## Build each side in its own checkout

```sh
git worktree add --detach ../bench-dev e35fcf90
cd ../bench-dev
python3 path/to/normal_use/gate.py uv sync --project backend --locked
python3 path/to/normal_use/gate.py npm ci --prefix app
python3 path/to/normal_use/gate.py npm run build --prefix app
```

## Run

```sh
cd experiments/desktop/scripts/headless_hyprland
r=$(mktemp -d /tmp/bh.XXXX)   # sockets need a short path; keeps a few MB
./up.sh "$r"                # for 4K: BENCH_MODE=3840x2160@60 BENCH_SCALE=1.5 ./up.sh "$r"
./on.sh "$r" /path/to/bench-dev/backend/.venv/bin/python \
    experiments/desktop/scripts/normal_use/run.py \
    --out experiments/desktop/results/laptop/NAME \
    dev=/path/to/bench-dev perf=/path/to/bench-perf
./down.sh "$r"
```

- Any number of `name=checkout` builds. Their order rotates each round.
- `--rounds 3`, `--scenarios short long`, `--screen 1080p|4k` (checked against what the app sees).
- Each launch waits for `app-t3code.slice` to hold under 4 GiB with `some avg10` under 10, then
  takes `/tmp/verstehen-heavy.lock` on its own. After 10 minutes of waiting the batch stops. A run
  that saw pressure goes to `rejected/` and is repeated. Data dirs and logs are under
  `~/bench-artifacts/tmp`, because `/tmp` is RAM.
- A run that fails is retried; three identical failures stop the batch.
- A run whose `raw/*.json` exists is skipped, so the same command resumes a batch.

## Scenarios

- **short** (about a minute): idle, open a 20-exchange lesson and scroll it, side chat tab, type and
  stream one reply, open a 24-page PDF, close it.
- **long** (about five minutes): eight replies, side chats in two lessons, three lessons and the
  panel tabs, two edits of a note, a PDF opened, scrolled and closed. `checkpoint_N` returns to the
  same view (a lesson that never gets a reply, panel closed), so the difference between checkpoints
  is what the app retained. The first lesson itself gains three replies.

## Reading the numbers

- **gpu** is the app's resident DRM memory from `fdinfo`, each client once. On the AMD APU it is
  system RAM that PSS leaves out, so add it to the total for the RAM the app really uses.
- Memory is PSS + SwapPss. **window** is the Qt process, **server** its server child
  (`-m verstehen.desktop.server` from a checkout; a packaged build shows
  `--desktop-server-child`), **renderer** the page, **helpers** everything else (zygotes, utility
  processes, anything the server starts).
- **settled** is the median of four samples after a quiet wait. **peak** is the highest total
  sampled during the stage, so it does not depend on when garbage was collected.
  `after_forced_gc`, always last, shows what stays once garbage is gone.
- Every stage checks that each process in the app's cgroup is in the sample with readable PSS.
- A PDF counts as on screen only when its visible canvases hold more than one colour; the
  screenshots are in `shots/`.
- Latency guards: startup (launch to composer), lesson open, first streamed text, PDF open, longest
  frame gap while streaming and while scrolling, and key press to paint. They are guards against a
  large regression, not a benchmark: the laptop's load is in the summary.

## Differences from the installed app

Run from a checkout, not the frozen package, so there is no PyInstaller bootloader and the server
child is started as a module. `shim/sitecustomize.py` streams the scripted model's text in 16
character chunks (the builds send three). `--allow-sandbox-debugging` keeps the sandboxed
processes' memory readable.
