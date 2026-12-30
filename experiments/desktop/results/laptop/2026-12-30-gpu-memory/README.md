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
