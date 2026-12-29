# Arch laptop baseline, 29 December 2026

Today's app (`qt` variant, run from the repository, not the installed package). Memory, node and
heap figures are usable. **All latency and frame figures are provisional**: some harness steps
report success before the content is visible, and identifying a new renderer adds 40-80 ms of page
work. `compare qt split-qt` was skipped on the orchestrator's instruction.

## Machine

| | |
|---|---|
| CPU, RAM | Ryzen 5 4600H (12 threads), 14.9 GiB; about 5 GiB available, 6.5 GiB already in swap |
| GPU used | AMD Renoir iGPU (radeonsi, Mesa 26.3.3). A GTX 1650 is also present |
| OS | Arch, kernel 7.3.11-arch1-2, Python 3.14.10, QtWebEngine 6.140.0 (Chromium 140) |
| Power | AC, charging, **`power-saver` profile** (max 3.0 of 4.0 GHz), not changed by me |
| Display | invisible Hyprland 0.57.2, 1920x1080 at 60 Hz, scale 1 |
| Running for the user | Verstehen (holding port 28420), Zen browser, T3 Code, kitty, spotifast, serein, Claude and pi agents, Docker |

## Baseline (`qt`, 3 cycles, clean run)

| App processes, MB | idle | peak | closed | closed +10 s | closed +60 s | growth over 3 cycles |
|---|---:|---:|---:|---:|---:|---:|
| PSS | 547 | 1209 | 869 | 775 | 776 | 35 |
| PSS, all-in | 573 | 1236 | 897 | 803 | 803 | 35 |
| private | 436 | 1090 | 755 | 661 | 661 | 41 |
| cgroup | 361 | 1059 | 722 | 609 | 610 | 44 |
| SwapPss | 0 | 0 | 0 | 0 | 0 | 0 |

| By class, PSS MB | idle | closed +60 s, cycle 1 | cycle 2 | cycle 3 |
|---|---:|---:|---:|---:|
| main (browser, backend, in-process GPU) | 378 | 416 | 412 | 412 |
| renderer | 126 | 283 | 310 | 322 |
| 3 zygotes | 42 | 42 | 42 | 42 |
| launcher (`uv`) | 26 | 26 | 26 | 26 |

| Page | idle | peak seen | closed +10 s |
|---|---:|---:|---:|
| DOM nodes | 2 334 | 129 820 | 7 555 to 7 581 |
| JS heap, MB | 11.3 | 241 | 24.6 to 27.2 |

| Provisional timing | value | | Provisional timing | value |
|---|---:|---|---|---:|
| window shown | 820 ms | | lesson open (median of 3) | 557 ms |
| server healthy | 2.6 s | | session switch p50 / p95 (n=54) | 143 / 228 ms |
| interactive | 3.6 s | | first token | 921 ms |
| input to paint p50 / p95 | 13.5 / 30 ms | | PDF open / graph open | 551 / 315 ms |
| idle CPU | 1.8 % | | stream frame gap p95 / max | 67 / 683 ms |

`--long` (clean): 776 MB PSS after the 300 s trim against 779 MB at closed +60 s, so the periodic
trim released nothing measurable. The renderer stayed at 321 MB and main went from 418 to 414 MB.

## Memory ladder (5 runs each, 10 s settle)

| step | main PSS MB | tree PSS MB | tree RSS−shared MB |
|---|---:|---:|---:|
| python | 4 | 4 | 3 |
| backend imports | 120 | 120 | 109 |
| backend healthy | 128 | 128 | 115 |
| PySide6 import | 59 | 59 | 22 |
| Qt window | 47 | 47 | 15 |
| WebEngine, blank page | 196 (195-202) | 298 (297-303) | 125 |
| full app | 375 (373-375) | 539 (534-543) | 325 |

The steps are not additive: PSS divides shared library pages among whoever has them mapped.

## Renderer and main process by mapping (smaps PSS, MB)

| Kind | renderer idle | closed 1 | closed 3 | main idle | closed 1 | closed 3 |
|---|---:|---:|---:|---:|---:|---:|
| glibc main heap | 4.9 | 104.6 | 118.7 | 27.6 | 30.1 | 30.9 |
| Qt and Chromium libraries | 72.4 | 75.6 | 75.6 | 93.3 | 93.9 | 93.9 |
| other anonymous | 12.1 | 29.0 | 45.5 | 136.9 | 145.9 | 148.3 |
| V8 | 8.8 | 30.3 | 39.2 | 0 | 0 | 0 |
| glibc arenas (guessed by shape) | 23.3 | 24.1 | 24.1 | 48.5 | 68.3 | 68.9 |
| GPU driver libraries (Mesa, LLVM, NVIDIA) | 0.1 | 0.1 | 0.1 | 42.1 | 42.6 | 42.6 |
| PartitionAlloc | 8.9 | 17.1 | 17.8 | 0 | 0 | 0 |
| Python and extension modules | 0 | 0 | 0 | 12.6 | 12.8 | 12.8 |
| shared memory (memfd, shm; includes Skia/GPU buffers) | 0.1 | 4.6 | 4.7 | 8.2 | 11.7 | 11.8 |
| other libraries, data files, stacks, devices | 2.9 | 5.0 | 5.0 | 9.9 | 9.4 | 9.4 |
| **total** | 133.5 | 290.3 | 330.7 | 379.0 | 414.7 | 418.7 |

## Findings

### Retention of DOM nodes: not reproduced

Measured:
- 10 s after closing, 7 555 to 7 584 nodes remain (idle 2 334), flat between cycles, in the
  baseline, heap and long runs. Pixal kept about 95 000.
- 0.4 s after closing the count is often still about 110 000; the drop happens within 10 s.
- The heap snapshots (taken at closed +60 s) hold about 1 040 detached DOM nodes, 0.13 MB of their
  own size. No lesson-sized tree is retained.
- With Chromium's GPU off (`qt-softgl`, software GL, contended) the count also fell to 7 459-7 485
  within 8 s, so software rendering alone does not explain Pixal.

Inferred:
- The nodes are freed by the app's own cleanup: after 5 quiet seconds it runs a last-resort GC
  (`app/src/lib/layout/idle-cleanup.ts:15-27`), scheduled when the thread is not busy
  (`app/src/lib/components/session-thread.svelte:131-133`). Before that they are uncollected garbage.
- The extra ~5 000 nodes over idle are probably the light chat on screen, against the start view at
  idle.
- Why Pixal kept them is unknown. It needs a heap snapshot taken on Pixal.

The detached nodes' holders are minified names (`element`, `current`, a ResizeObserver WeakMap). I
did not map them to `app/src`: that needs a source-mapped build, and the size is negligible.

### What the heap does keep: terminal scrollback (deliberate)

Measured: the largest retained object is xterm's line buffer, `Terminal._core … buffer.lines._array`:
8.25 MB after one cycle (3 000 printed lines) and 24.65 MB after three (9 000). Heap snapshot totals
grew 47 to 65 MB over the same span.

It is a cache by design:
- `app/src/lib/code/live-terminals.svelte.ts:37` keeps `liveXterms` after the view is left.
- `:35-36` bound it to 2 sessions and 10 minutes idle (`:63-70`, `:72-78`).
- `app/src/lib/code/live-xterm.svelte.ts:47` sets `scrollback: 10_000`.

Inferred: a full scrollback at this width is about 27 MB per terminal, and a session with several
terminals keeps each one.

### The renderer's retained memory is mostly native heap

Measured: after the first cycle the renderer keeps about 157 MB more than at idle, of which 100 MB
is the glibc main heap (`[heap]`). It grows another 40 MB by the third cycle: heap +14, other
anonymous +16, V8 +9.

Inferred:
- QtWebEngine sends ordinary `malloc` to glibc, and freed memory stays in the fragmented heap. The
  Python process calls `malloc_trim`; nothing does so in the renderer.
- The growth in other anonymous memory matches the +16 MB of terminal buffers.

### Other observations

- The NVIDIA libraries (`libnvidia-gpucomp`, `eglcore`, `glvkspirv`, about 23 MB PSS) are mapped
  into the main process although rendering runs on the AMD GPU (measured). The invisible compositor
  may not behave exactly like the real session here.
- The main process keeps 36 to 40 MB after use, about 20 MB of it in glibc arenas.
- With port 28420 taken by the running Verstehen, the test app chose another port and the harness
  followed (measured in `probe.json`).

## Runs that do not count, and limits

| Run | Why |
|---|---|
| `qt-contended-1` | 0.8 cores busy before start, 0.7 on average during the run. Repeated after a 110 s wait; the repeat was clean |
| smaps run | contended (0.7 cores before start). Used for memory by mapping only |
| `qt-softgl` | contended (1.2 cores in two phases). Used for node counts only |

- The ladder has no contention check; load was 0.7 to 1.5 during it. Its spread is under 2 %.
- Latency and CPU time were taken under `power-saver`. Compare them only with runs under the same
  profile.
- The invisible compositor has no real input, no vblank from a panel and no other windows. GPU and
  compositor memory are in no figure.
- One launch per run, so startup is n=1 and cold versus warm is not separated.
- `qt-screenshots`, `qt-heap`, the smaps run and `qt-softgl` are diagnostic; ignore their timings.
- The installed package (`qt-installed`) was not measured.

## How the compositor was started

Scripts in [`scripts/headless_hyprland`](../../../scripts/headless_hyprland/README.md):

```sh
cd experiments/desktop/scripts/headless_hyprland
r=$(mktemp -d /tmp/bh.XXXX)
./up.sh "$r"                                   # Hyprland, the 1920x1080@60 output, private D-Bus
./on.sh "$r" make desktop-bench VARIANT=qt     # any command; runs from the repository root
./down.sh "$r"
```

- A second Hyprland with no seat (`LIBSEAT_BACKEND=none`), no Xwayland, and its own `HOME` and
  `XDG_RUNTIME_DIR`. `systemctl` and `dbus-update-activation-environment` are stubbed.
- `render_node.cpp` is preloaded into it so aquamarine's headless backend has `/dev/dri/renderD129`.
- The app gets `WAYLAND_DISPLAY=$r/runtime/wayland-1`, no `DISPLAY`, and a D-Bus that activates no
  services, so no portal or dialog can reach the real session.
- [`probe.json`](probe.json) confirms a native Wayland window, scale 1, hardware WebGL and
  59-60 frames per second.

## Command lines

Full argument lists of the browser and every child process are in [`probe.json`](probe.json).

- Browser (inside the Python process): `--allow-sandbox-debugging --disable-back-forward-cache
  --renderer-process-limit=1 --disable-background-networking --disable-component-update
  --disable-extensions --disable-sync --js-flags=--expose-gc --in-process-gpu --use-gl=angle
  --render-node-override=/dev/dri/renderD129
  --enable-features=NetworkServiceInProcess2,TracingServiceInProcess`
- Renderer: `--type=renderer --disable-back-forward-cache --js-flags=--expose-gc
  --num-raster-threads=4 --enable-main-frame-before-activation`, same features.
- Zygotes: three, one with `--no-zygote-sandbox`.

`--renderer-process-limit=1` is set, yet each demo ran in its own extra renderer (measured in the
run's renderer list).

## Files

- In this directory: `qt`, `qt-long`, `ladder`, `probe.json`, `selftest.txt` (all 9 checks passed),
  `heap-analysis.json`, `smaps-kinds.json`, and the diagnostic runs.
- On the laptop only, not in git: `~/bench-artifacts/desktop-2026-12-29/` with `qt-heap/*.heapsnapshot`,
  `qt-softgl/*.heapsnapshot`, the raw `smaps/` and `screenshots/`.
