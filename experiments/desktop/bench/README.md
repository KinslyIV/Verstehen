# Desktop benchmark harness

Launches a [variant](../variants), drives it over the Chrome DevTools Protocol, samples its whole
process tree every 500 ms, and saves JSON plus a Markdown report under
`experiments/desktop/results/<machine>/<date>-<label>/`. Linux only.

## Setup

```sh
uv sync --project backend --locked
npm ci --prefix app && npm run build --prefix app
experiments/desktop/cef/setup.sh                      # only for the cef variant
```

Close other heavy programs and keep the machine on AC power. On a real desktop the window opens
natively; do not cover or minimise it (a hidden window stops animation frames and the run fails).

## Commands

```sh
make desktop-bench ARGS="selftest qt"                 # first, on every new machine
make desktop-bench VARIANT=qt                         # 2 cycles, 20 s idle, settle 10 and 30 s
make desktop-bench ARGS="ladder"                      # memory attribution, 5 rounds
make desktop-bench ARGS="compare qt split-qt --output /some/dir"   # 5 rounds
make desktop-bench ARGS="compare qt-nosandbox split-qt-nosandbox cef --output /some/dir"
make desktop-bench ARGS="report /some/dir"
```

`run` also takes `--cycles`, `--idle`, `--settle`, `--long` (waits for the backend's 300 s trim),
`--demo-build` (a model-built demo; not on CEF, which has no verifier),
and the diagnostic `--screenshots` and `--heap-snapshots`, which perturb the numbers and belong in
separate runs. Keep `--heap-snapshots` and `--long` apart too: a snapshot inflates what follows it. `compare` and `ladder` write every finished run at once: run the same command again
with the same `--output` to continue after sleep or a lost connection; they refuse results from
another revision, frontend build, variant file or display. Under SSH, use `tmux`.

Each round runs every variant once, rotating who goes first, and each later variant is compared
with the first. On a shared machine `--lock FILE` holds that lock for one launch at a time; do not
also wrap the whole command in it. Put the baseline first; CEF has no sandbox, so compare it with `qt-nosandbox`.

Without a display: `xvfb-run -a -s "-screen 0 1920x1080x24" make desktop-bench VARIANT=qt`.
The `-s` matters, because xvfb-run defaults to 640x480 in 8-bit color.

## Study session

`run qt --study` (or `compare ... --study`) replaces the phases with one long lesson where features
overlap. Every action is first done alone, then the session repeats `--repeats` times (3) in one app
process: the PDF is scrolled and selected while the teacher streams, a side question runs beside a
second reply, a note is typed while the PDF job runs, the question is answered with the job's result
card on screen, the demo card is zoomed, the panel tabs and graph are switched, then `--quiet`
seconds (60) of reading and notes, everything closed and `--settle` (60 s). The report compares
each overlapped step with the same action alone. A step that did not happen, or an overlap that
ended early, fails the run. A job result is not delivered while a question waits for an answer, so
the job finishes first and its wake turn asks the question.

The harness presses the thread's "scroll to end" arrow where a learner would: before typing the
next message, and after the second streamed reply starts, because the app can leave that reply below
the fold. That reply's first visible text is therefore not timed; its stream gaps are.
While a reply's first text streams, the side panel has no input, so the side question is asked on
the previous teacher message with its own side button, opened just before the next one is sent.

## Live runs

`live claude_code|antigravity|codex [variant]` runs real models once through the app: one question
and answer, one side question, one PDF job on [fixtures/live.pdf](fixtures/live.pdf) and one demo.
`--pdf` reads another file, copied into the temporary folder, instead of the fixture. It uses the
provider's subscription, never retries and saves numbers only. Codex uses the data
directory `~/bench-artifacts/live-codex`, signed in there beforehand; the others use a temporary one.
Provider CLIs and what they start are the `provider` class, outside the app totals.

## Reading the numbers

- **footprint** is PSS + SwapPss (from `smaps_rollup`), the headline memory figure. App totals leave
  out a launcher wrapper and terminal tools; **all-in** counts every process. PSS, SwapPss,
  private, RSS−shared and **cgroup** (`memory.current`; page cache makes it lower) are listed too.
- Peaks are **sampled** every 500 ms, so a shorter spike is missed.
- Chromium's sandboxed processes are non-dumpable and their PSS cannot be read. The variants pass
  `--allow-sandbox-debugging`, which keeps the sandbox but leaves them readable. An unreadable
  process is bounded by its full RSS; above 8 MB, PSS figures are withheld.
- **Startup:** `lifespan_log` (the backend logged startup), `server_answers` (first HTTP response),
  `navigated` (the page is on the app's origin) and `interactive` (the composer is shown).
- A step counts when the learner could see it: text inside the viewport, PDF pages painted.
  **click to visible text** splits into the backend sending the text and the page showing it.
- **backend-pdf** has the app's PDF reader extract and render scanned pages while the page is typed
  in and scrolled. It reports the Python processes' and app's memory before, at peak and after.
- Overall input delay, long tasks and CPU leave out backend-pdf, which types until its job ends.
- A run is **failed** when a step did not happen or the machine slept, and **contended** when other
  processes used significant CPU. `compare` counts neither (`--allow-contended` to override).
- `compare` judges paired differences: `differs` needs three or more pairs that all agree in sign
  and a median above the metric's floor; else `unclear` or `no difference seen`. Memory is not
  judged when more than 16 MB was swapped.

## Limits

- Input is injected through CDP, inside Chromium. Toolkit and compositor input delivery before it,
  and compositor presentation after the frame, are not measured.
- Latency is event timestamp to the first task after the next animation frame.
- GPU driver and compositor memory are not in any figure.
- The sampler costs about 5% of one core and holds each process's memory map lock while reading it.
- CPU time of processes that start and exit between two samples is lost.
- Renderer identification (between phases) keeps each new page busy for 40 ms once, and may report
  "not identified".
- Shared-library pages are split with other programs using them, so PSS depends a little on what
  else is running.
