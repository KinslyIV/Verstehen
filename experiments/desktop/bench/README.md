# Desktop benchmark harness

Launches a [variant](../variants), drives it over the Chrome DevTools Protocol, samples its whole
process tree every 500 ms, and saves JSON plus a Markdown report under
`experiments/desktop/results/<machine>/<date>-<label>/`. Linux only.

## Setup

```sh
uv sync --project backend --locked
npm ci --prefix app && npm run build --prefix app
```

Close other heavy programs and keep the machine on AC power. On a real desktop the window opens
natively; do not cover or minimise it (a hidden window stops animation frames and the run fails).

## Commands

```sh
make desktop-bench ARGS="selftest qt"                 # first, on every new machine
make desktop-bench VARIANT=qt                         # 3 cycles, 60 s idle, settle 10 and 60 s
make desktop-bench ARGS="ladder"                      # memory attribution, 5 rounds
make desktop-bench ARGS="compare qt OTHER --output /some/dir"      # 5 interleaved pairs
make desktop-bench ARGS="report /some/dir"
```

`run` also takes `--cycles`, `--idle`, `--settle`, `--long` (waits for the backend's 300 s trim),
and the diagnostic `--screenshots` and `--heap-snapshots`, which perturb the numbers and belong in
separate runs. Keep `--heap-snapshots` and `--long` apart too: a snapshot inflates what follows it. `compare` and `ladder` write every finished run at once: run the same command again
with the same `--output` to continue after sleep or a lost connection; they refuse results from
another revision. Under SSH, use `tmux`.

Without a display: `xvfb-run -a -s "-screen 0 1920x1080x24" make desktop-bench VARIANT=qt`.
The `-s` matters, because xvfb-run defaults to 640x480 in 8-bit color.

## Reading the numbers

- **PSS** (from `smaps_rollup`) is the figure to compare. App totals leave out the launcher wrapper
  (`uv`) and terminal tools; **all-in PSS** counts every process. **private** and **SwapPss** are
  shown separately: PSS leaves swapped pages out, so keep the machine from swapping.
- **RSS−shared** (from `statm`) is readable for every process but is not PSS. **cgroup** is
  `memory.current` of the run's systemd user scope: it needs no per-process access, but page cache
  is charged to whoever touched it first, so it is usually well below PSS. Compare like with like.
- Chromium's sandboxed processes are non-dumpable and their PSS cannot be read. The variants pass
  `--allow-sandbox-debugging`, which keeps the seccomp and namespace sandbox but leaves them
  readable. Any process still unreadable is named in the report; above 8 MB, PSS is withheld.
- A run is **failed** when a step did not happen or the machine slept, and **contended** when other
  processes used significant CPU. `compare` counts neither (`--allow-contended` to override).
- `compare` says `differs` when the two ranges do not overlap, `within noise` when they cover half
  of the narrower range, `unclear` in between.

## Limits

- Input is injected through CDP, inside Chromium. Toolkit and compositor input delivery before it,
  and compositor presentation after the frame, are not measured.
- Latency is event timestamp to the first task after the next animation frame.
- GPU driver and compositor memory are not in any figure.
- The sampler costs about 5% of one core and holds each process's memory map lock while reading it.
- CPU time of processes that start and exit between two samples is lost.
- Renderer identification keeps each new page busy for 40 ms once, and may report "not identified".
- Shared-library pages are split with other programs using them, so PSS depends a little on what
  else is running.
