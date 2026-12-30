# combined short round 1

Commit 94a7d2e0, screen 3840x2160 at 1.5, window 2560x1440. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3364, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.4, 'waited_s': 0}, 'after': {'slice_current_mb': 3286, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.07}, 'worst_avg10': 0.14}. Load 4.2.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: ["the screens' drivers are ['amdgpu', 'nvidia']"].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 270.1 | 105.8 | 105.9 | 38.4 | 520.2 | 399.1 | 919.3 | 523.0 | 401.1 | 924.1 | 108.4 | 1651 | 1230 | 8.1 |
| lesson | 271.8 | 106.2 | 156.5 | 38.4 | 572.8 | 455.8 | 1028.6 | 592.5 | 476.7 | 1063.1 | 175.9 | 13331 | 12585 | 19.6 |
| side_chat | 273.2 | 106.3 | 152.4 | 38.4 | 570.3 | 618.6 | 1188.9 | 570.6 | 624.6 | 1195.2 | 152.5 | 15525 | 13974 | 25.8 |
| streamed | 276.0 | 110.5 | 156.7 | 38.4 | 581.6 | 498.3 | 1079.9 | 665.7 | 618.6 | 1188.9 | 240.7 | 17700 | 15900 | 26.4 |
| pdf_open | 276.5 | 110.5 | 224.1 | 38.4 | 649.4 | 548.9 | 1198.4 | 706.8 | 710.1 | 1416.9 | 240.4 | 18703 | 16828 | 27.3 |
| pdf_closed | 276.5 | 110.5 | 159.9 | 38.1 | 585.0 | 414.7 | 999.7 | 649.5 | 617.7 | 1264.1 | 224.1 | 16102 | 14833 | 25.2 |
| after_forced_gc | 276.3 | 110.5 | 157.1 | 38.1 | 581.9 | 405.2 | 987.1 | 585.0 | 414.7 | 999.7 | 159.9 | 16102 | 14833 | 25.2 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2294180 | main | `-m verstehen.desktop` | 270.1 | 271.8 | 273.2 | 276.0 | 276.5 | 276.5 | 276.3 |
| 2294215 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 20.2 | 20.2 | 20.2 | 20.2 | 20.2 | 20.0 | 20.0 |
| 2294216 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 | 14.3 | 14.3 |
| 2294218 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 |
| 2294249 | backend | `-m verstehen.desktop.server 78 75` | 105.8 | 106.2 | 106.3 | 110.5 | 110.5 | 110.5 | 110.5 |
| 2294255 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 105.9 | 156.5 | 152.4 | 156.7 | 224.1 | 159.9 | 157.1 |

## GPU memory, settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2294180 | main | | 399.1 | 455.8 | 618.6 | 498.3 | 548.9 | 414.7 | 405.2 |

## Latency

- startup_ms: 4624
- lesson_open_ms: 613.9
- scroll_max_frame_gap_ms: 50.1
- first_text_ms: 373
- stream_max_frame_gap_ms: 50
- pdf_open_ms: 951
- typing_median_ms: 10.8
- typing_max_ms: 30.6
