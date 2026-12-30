# Window memory experiments, Arch laptop, 30 December 2026

Baseline: `cc96913a` (`perf/normal-use-memory`), run from an exported copy of its `backend/src`
with the same virtualenv and built frontend. Memory is PSS+SwapPss over every process of the app, in
MB, on the invisible Hyprland (AMD Renoir), scripted model, temporary data directory. Negative is
better. Every run started with the T3 slice under 4 GiB; the highest `some avg10` in any run was
0.81 and the longest total stall 52 ms. Raw pairs are in the `.txt` and `.json` files.

## A. Mesa's EGL driver only (`a-egl*`)

| | total | window | renderer | zygotes | server |
|---|---:|---:|---:|---:|---:|
| idle | -23.9 | -24.7 | +0.1 | +0.2 | +0.1 |
| side chat | -22.0 | -24.3 | +1.2 | +0.2 | +0.1 |
| closed + 10 s | -22.5 | -24.7 | +1.2 | +0.2 | +0.1 |

Median of 3 alternating pairs. Scrolling (16.7 ms p95), lesson open and GPU features are unchanged,
WebGL reads back the same pixel on the AMD GPU. Startup is slower by about 0.1 s: +116 ms over 8
pairs, and +105 ms over 6 pairs with only the variable set on the baseline, so it comes from
Mesa-only EGL itself. The cause is not known.

Measured with a fake `/sys` that has the laptop's AMD screen only. With the real one, where the 4K
screen is on the NVIDIA HDMI port, the app keeps every driver and saves nothing. The real and the
headless compositor both report their main GPU as 226:129 (AMD).

## B. mimalloc in Chromium's processes (`b-*`)

Three pairs with the launcher's settings (`PURGE_DELAY=0`, `ARENA_EAGER_COMMIT=0`,
`ARENA_RESERVE=65536`, `ALLOW_THP=0`): **total +7.8 MB** (renderer +9.2, zygotes -2.2, window and
server 0). One pair with a 150-exchange lesson: +7.7 MB; it mostly draws the newest messages, so it
does not reproduce a session that retains a lot.

Screen, single runs, total at closed + 10 s against glibc's 540-543:

| Variant | total | file |
|---|---:|---|
| mimalloc, its defaults | 613 | `b-smoke-b` |
| mimalloc, `PURGE_DELAY=0` | 583 | `b-screen-mimalloc_now-*` |
| mimalloc, `ARENA_EAGER_COMMIT=0` | 573 | `b-screen-mimalloc_now-*` |
| mimalloc, both and `ARENA_RESERVE=65536` | 550 | `b-screen-mimalloc_small-*` |
| the same with `ALLOW_THP=0` | 546 | `b-screen-nothp` |
| jemalloc 5.4.0 | 552 | `b-screen-mimalloc_small-*` |
| jemalloc, `dirty_decay_ms:0,muzzy_decay_ms:0,narenas:2` | 554 | `b-screen-jemalloc_now-*` |
| the same with `thp:never,tcache:false` | 549 | `b-screen-nothp` |

The screen ran with a launcher that set no options, so each variant's variables applied as named.
`/proc/*/maps`: mimalloc is mapped in the three zygotes and the renderer only; the renderer keeps
`Seccomp: 2`. mimalloc 3.7.3 came from Arch's package (signature good), unpacked outside the system.

## C. QML WebEngineView against QWebEngineView (`c-*`)

A static page in one maximised window; 3 alternating pairs; medians.

| Screen | total PSS+SwapPss | GPU memory (not in PSS) | `memfd:wayland-shm` |
|---|---:|---:|---:|
| 1920x1080, scale 1 | -0.7 | -17 | 7.9 MiB -> none |
| 3840x2160, scale 1.5 | -27.7 | -64 | 31.6 MiB -> none |

GPU memory is `drm-resident-vram` + `-gtt` from `fdinfo`; on this APU it is system RAM. Scrolling
smoothness, startup and the app itself were not measured in the Quick view.

## Running it again

`memory_bench.py` and `quick_view_spike.py` run under `headless_hyprland/on.sh` with `PYTHONPATH`
naming the harness folder that holds `bench` (from the `exp/session-window` branch). They also
expect `~/bench-artifacts`: `scripts/gate.sh` (waits for memory), `baseline/backend/src`, `fake-sys`
and, for B, `mimalloc-pkg`. The 4K runs used
`hyprctl eval 'hl.monitor({ output = "BENCH", mode = "3840x2160@60", scale = 1.5 })'`.
