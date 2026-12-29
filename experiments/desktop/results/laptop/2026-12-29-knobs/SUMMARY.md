# Settings-only memory screen, Arch laptop, 29 December 2026

Each setting is a variant of `qt` that only adds environment or Chromium flags. Same machine,
invisible compositor and `power-saver` profile as the baseline, `--cycles 2 --idle 20 --settle 10 60`.
**Repeats are incomplete**: measuring stopped at 14:37 UTC because the user was about to use the
laptop. Nothing here has 3 alternating pairs yet, so no result is confirmed.

## Change against `qt`, app PSS in MB (negative is better)

`qt` median of 3 clean runs: idle 546, sampled peak 1176, closed +60 s 768. Its own spread is
13, 19 and 16 MB; treat smaller differences as noise.

| Variant | runs | idle | peak | closed +60 s | main idle / closed | renderer idle / closed |
|---|---:|---:|---:|---:|---:|---:|
| `qt-mesa-egl-mmap-16k` (combined) | 1 | -50 | -40 | -45 | -34 / -35 | -14 / -10 |
| `qt-mesa-egl` | 2 | -27 | -6 | -10 | -27 / -31 | +3 / +22 |
| `qt-mmap-16k` | 1 | -26 | -27 | -22 | -10 / -14 | -14 / -7 |
| `qt-mmap-64k` | 1 | -4 | -33 | -18 | -7 / -8 | +5 / -9 |
| `qt-mimalloc` | 1 | +65 | +70 | +5 | +46 / +56 | +9 / -64 |
| `qt-jemalloc` | 1 | +136 | +117 | +87 | +118 / +111 | +13 / -32 |

Base per class (median): main 377 idle, 418 closed; renderer 125 idle, 308 closed. A positive number
is worse. Rows are medians when there are 2 runs.

## Latency guard (provisional)

No clear movement. Across the three `qt` runs against all variants: input p95 29-32 against 28-34 ms,
lesson open 628-669 against 602-660 ms, stream frame gap p95 50-67 against 50-83 ms, app CPU 100-101
against 97-103 s. PDF scroll p95 was 33 ms everywhere.

## Verified before measuring ([`probe/`](probe))

- WebGL stayed on the AMD GPU at 59-60 fps and every renderer kept its seccomp filter (`Seccomp: 2`).
- `qt-mesa-egl`: NVIDIA libraries mapped in the main process went from 11 to 0.
- mimalloc 3.7.3 and jemalloc 5.4.0 were mapped in the main, zygote and renderer processes, with no
  `[heap]` left, so they really served `malloc`. The combined variant was not probed.
- `/proc/<pid>/environ` of Chromium children is overwritten by process titles. Logged at exec instead
  (`exec-environment.txt`): zygotes receive `MALLOC_ARENA_MAX=4` and `MALLOC_TRIM_THRESHOLD_=131072`,
  and renderers fork from them.

## Recommendation

1. **Worth confirming: Mesa EGL plus `MALLOC_MMAP_THRESHOLD_=16384`.** The only result well outside
   the noise, from one run.
2. **Drop jemalloc and mimalloc.** Both cost main-process memory. mimalloc does cut the renderer's
   retained memory by 64 MB, so it would only be interesting if it could be limited to the renderer;
   not tried.

## What shipping would take

**Mesa EGL**
- Set it only when the display runs on a Mesa driver. On an NVIDIA-only machine, or with the screen
  wired to the NVIDIA GPU, hiding NVIDIA's EGL vendor would mean software rendering or no window.
- The vendor file path differs between distributions; check that it exists.
- Strip the variable from child processes. Terminals, provider CLIs and notebooks would otherwise
  inherit it, and the user's own GPU programs started there would not see NVIDIA's EGL.
- Not tested: real session, external monitor, PRIME offload.

**mmap threshold**
- One `setdefault` beside `MALLOC_TRIM_THRESHOLD_` in `configure_heap_limits`, plus
  `mallopt(M_MMAP_THRESHOLD)` for the main process. Linux and glibc only.
- Children inherit it too. The app's existing `MALLOC_ARENA_MAX` and `MALLOC_TRIM_THRESHOLD_` are
  set in the same way, so they probably reach terminals already (not checked).
- A low threshold trades memory for more `mmap` calls and page faults. Check it on long streaming
  turns and large PDFs once latency figures are trustworthy.

**A preloaded allocator** would also need a package dependency, the preload set before the process
starts, and the same stripping from children.

## What did not work

- jemalloc with `background_thread:true`: Chromium's zygote failed its start check and the app exited
  with code 133. It was measured with `dirty_decay_ms:1000,muzzy_decay_ms:0` and no thread.

## Left to run

- 3 alternating pairs for the combined variant (1 run), Mesa EGL (2 runs) and 16 KiB (1 run).
- Not measured: `qt-arena-2`, `qt-raster-1`, `qt-raster-2` (variants exist and passed the probe).

```sh
cd experiments/desktop/scripts
r=$(mktemp -d /tmp/bh.XXXX); headless_hyprland/up.sh "$r"
knobs/screen.sh "$r" /some/dir qt=qt combo=qt-mesa-egl-mmap-16k   # or make desktop-bench ARGS="compare ..."
headless_hyprland/down.sh "$r"
```

mimalloc was taken from `mimalloc-3.7.3-2` on `geo.mirror.pkgbuild.com`: SHA-256 matched the local
pacman database and the packager signature was good. Only `libmimalloc.so` was extracted, to
`/tmp/verstehen-knobs-lib/`; a reboot removes it. Nothing was installed.

## Runs that do not count

`screen/qt-rejected-1`: 0.7 cores busy before start.
