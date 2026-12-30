# GPU memory, Arch laptop (AMD Renoir iGPU), 30 December 2026

Branch `exp/gpu-memory` from `exp/memory-combined` (ba47b22e). The normal-use harness is
`exp/normal-use-bench` (524ed114), put on `PYTHONPATH`; the scripts are in [`../../../gpu`](../../../gpu).
4K is the headless screen 3840x2160 at scale 1.5 (window 2560x1440). MB = MiB.

## 1. Is the measurement real? (`baseline-4k/`)

Yes. The app's GPU memory is real system RAM that no PSS figure contains.

- **One client holds it all.** The window process has four amdgpu clients; one holds everything
  (Chromium's GPU thread and Qt run there), the other three 2 MB each. A client listed under several
  descriptors is counted once.
- **Nothing is counted twice inside the app.** Only that one client has shared buffers: 128-160 MB,
  4-5 window-sized buffers of 31.6 MiB that the compositor imports. The compositor's fdinfo lists them
  again, so adding compositor and app figures would double count them.
- **The device agrees.** With a fresh compositor (run r1), the change in `mem_info_vram_used +
  gtt_used` from app closed to open equals the app's resident figure plus what the compositor and
  other programs allocated for themselves, within 4-10 MB at every stage. Run r2 reused the
  compositor, which still held the first run's imports at "closed", so its column is off by those
  64 MB; restart the compositor for each run to use that column.
- **It is not in PSS.** PSS of the app's `/dev/dri` and dma-buf mappings is 0.
- **It is RAM.** 93-99% is GTT: ordinary system pages the GPU driver allocates on demand. The rest is
  in the 512 MiB "VRAM" the firmware takes from RAM at boot, which the desktop already mostly fills.

So the RAM the app occupies is PSS + this figure. At 4K (r1): idle 493 + 401 = 894, lesson
545 + 539 = 1084, side chat 546 + 722 = 1268, PDF 633 + 802 = 1435, after forced GC 559 + 466 = 1025.
This reproduces the benchmark's 401 / 746 / 820 / 453. Tables per run are the `.md` files.

## 2. Where it goes at 4K (`attribution-4k/`)

[`bo_trace.so`](../../../gpu/bo_trace.c) is preloaded (`--trace-bos`) and logs every GPU buffer with
the stack that asked for it; the buffers live at each stage add up to the fdinfo figure
(`buffers.txt`, from [`buffers.py`](../../../gpu/buffers.py)). Chromium's memory-infra dump and layer
tree (`--inspect`) name what is inside Chromium's part.

| live MB | idle | lesson | side chat | after forced GC |
|---|---:|---:|---:|---:|
| Qt: window swapchain, 3-5 buffers of 32 | 128 | 98 | 130 | 130 |
| Qt: `QQuickWidget` framebuffer, colour 32 + depth/stencil 41 | 73 | 73 | 73 | 73 |
| Qt: other | 12 | 12 | 12 | 12 |
| Chromium: two output frames of 32 | 64 | 64 | 64 | 64 |
| Chromium: raster tiles, layers, 2 MB slabs | 118 | 288 | 435 | 314 |
| total | 395 | 535 | 714 | 593 |

- **About half of idle is the widget path**: `QWebEngineView` is a `QQuickWidget` that renders into
  a framebuffer, which the widget window then draws into its own swapchain. A QML window has neither
  copy (experiment C on `exp/window-memory` measured 64 MB less at 4K).
- **The growth with content is Chromium's tiles.** Composited layers in a lesson: the page
  (3840x2160), the thread's scroller and its content (3460 wide, 15000-19000 tall, tiled only near
  the view), the sidebar (384x2160), the composer dock's overlay (3456x236), the turn minimap and the
  scrollbar. No video, no WebGL. The PDF viewer adds its scroller, 34 MB of canvases
  (`canvas/ResourceProvider`) and 26 MB of images in the GPU transfer cache.
- **A side chat** adds no new kind of layer. Opening it makes the lesson narrower, so the lesson is
  rastered again at the new width while the old tiles are still held: the renderer's
  `cc/tile_memory` was 181 MB with the chat open against 84 MB before. Some is freed seconds later,
  so settled and peak differ, and settled values vary between runs (460-670 MB after GC) with what
  Chromium happens to have reclaimed.

## 3. Levers

In file names `base` is the unchanged build; `mask` (or `nomask`) is the build with the painted fade,
`maskmem` adds the 256 MB budget and `maskpdf` the PDF limits.

Each was screened with one 4K run with the smoothness check (`screen-4k/`), against two unchanged
runs: idle 401, lesson 513/566, side chat 630/628, PDF 834/833, after GC 665/673 MB. Unchanged runs
reported missing content in 5-6 flick frames, 2-4 PDF flick frames and no zoom frames.

| lever | GPU memory at 4K | verdict |
|---|---|---|
| lesson scroller: painted fade instead of `scroll-fade-b`'s mask | -60 to -125 (pairs below) | **keep** |
| `--force-gpu-mem-available-mb=96` | PDF 543, after GC 473 | drop: checkerboards (17/91/97 missing), 250 ms gaps |
| same, `=128` | PDF 554, after GC 528 | drop: checkerboards on zoom (33 missing) |
| same, `=192` | PDF 657, after GC 626 | drop: checkerboards on zoom (14 missing) |
| same, `=256` | PDF about -100 (pairs below), nothing else | drop: adds nothing to the fade fix (658 vs 664, one run) |
| `--skia-resource-cache-limit-mb=32`, discardable limit 32 | no change | drop |
| `--gpu-rasterization-msaa-sample-count=0`, no `UseDMSAAForTiles` | no change | drop |
| 512 px tiles | no change | drop (unproven: the switch was not captured) |
| `ReclaimOldPrepaintTiles`, `ReclaimPrepaintTilesWhenIdle` | PDF 763-808, others unchanged | drop: within noise |
| `PruneOldTransferCacheEntries`, canvas 2D reclaim features | after GC 517, others unchanged | drop: within noise |
| `SmallerInterestArea` (default size) | after GC 537, lesson 491 | drop: marginal, 9 missing flick frames |
| `QSurfaceFormat` without depth, stencil, samples | no change | drop: `QQuickWidget` still takes 73 MB |

Features with parameters (`Name:param/value`) never reach Chromium through Qt, so no interest-area or
reclaim-delay size was actually tried. The discardable limit is not on the renderer's command line
either, so only the Skia limit beside it is proven.

**Fade fix, six alternating pairs at 4K; memory budget 256, three** (`pairs-4k/`). Settled MB, median
difference from the same round's unchanged run, with each pair's difference:

| stage | fade fix | budget 256 |
|---|---:|---:|
| idle | -2 [+15, -4, 0, -4, -11, 0] | +4 [+4, +32, 0] |
| lesson | **-60** [-83, -46, -58, -27, -62, -70] | +24 [-9, +40, +24] |
| side chat | **-85** [-112, -125, -85, -85, -80, -80] | -2 [-6, -2, +33] |
| streamed | **-51** [-51, -59, -49, -52, -41, -143] | +2 [+5, +2, -4] |
| PDF open | **-119** [-174, -101, -101, -138, -84, -138] | -101 [-161, -73, -101] |
| PDF closed | **-125** [-140, -101, -122, -150, -128, -119] | +2 [+2, -26, +25] |
| after forced GC | **-125** [-140, -101, -122, -150, -128, -119] | +2 [+2, -26, +25] |

Peaks fall by 85-131 MB with the fade fix (idle none). PSS is unchanged by both (within 8 MB).

Smoothness at 4K, median of six runs, unchanged → fade fix (worst frame gap, ms): lesson scroll
50 → 50, streaming 50 → 50, lesson flick 50 → 50, PDF flick 75 → 100, zoom 183 → 183, tabs 50 → 42.
Frames missing content: lesson flick 3.5 → 4.5, PDF flick 4 → 6.5 (ranges 2-12 and 0-11). No blank
PDF pages, and fast-scroll screenshots at the same position look the same.

The PDF flick gap was one outlier per run, so `fadeab-4k/` switches the fix on and off inside one
window, 16 flicks each, recording every gap: worst gap (median) 133 ms with the mask and 117 ms with
the painted fade, 99th percentile 100 → 66 ms, gaps over 50 ms 41 → 31. The fade is not slower.

**Fade fix at 1080p, three alternating pairs** (`pairs-1080p/`):

| stage | difference |
|---|---:|
| idle | -2 [-2, -2, 0] |
| lesson | **-42** [-32, -42, -44] |
| side chat | **-34** [-34, -35, -34] |
| streamed | **-33** [-32, -33, -41] |
| PDF open | **-101** [-98, -101, -102] |
| PDF closed and after GC | **-70** [-68, -70, -70] |

PSS unchanged, frame gaps and missing frames as before. One figure got worse: the peak while a
reply streams is 19 MB higher at 1080p (at 4K it is 85 MB lower).

**PDF render limits** (`RENDER_BUFFER` 2→1, `UNLOAD_DISTANCE` 3→1, `rootMargin` 50%→15%,
`screen2-4k/` and two pairs in `pdfdeep-4k/`): no GPU memory saved, at opening (663 vs 664, 663 vs
620, 661 vs 628) or scrolled deep (620 vs 612, 620 vs 611), with the limits first in each. Deep in a PDF 5 canvases stay instead of 8 and PSS falls
28 MB. One of 60 fast-flick steps showed a blank page (0 without the limits). Dropped.

**Nothing to do for:**

- A hidden PDF tab: 496-499 MB against 443-494 MB with the tab showing, so hiding it frees nothing;
  both are under the 538-540 MB after the PDF was last closed, so there is nothing large to release.
- The knowledge graph: after leaving it memory is 461-477 MB, under the 539 before, so its canvases
  are not retained.
- A hidden window: on Hyprland a window on a hidden workspace still reports
  `visibilityState: visible`, so Chromium releases nothing by itself. A forced memory-pressure purge
  freed 134 MB (557→423) and hiding a further 35; Qt WebEngine offers no API to ask for that purge.
