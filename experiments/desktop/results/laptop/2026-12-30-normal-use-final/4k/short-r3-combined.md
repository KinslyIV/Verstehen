# combined short round 3

Commit 94a7d2e0, screen 3840x2160 at 1.5, window 2560x1440. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3053, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.34, 'waited_s': 0}, 'after': {'slice_current_mb': 3094, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.35}, 'worst_avg10': 0.14}. Load 1.7.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: ["the screens' drivers are ['amdgpu', 'nvidia']"].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 269.8 | 105.9 | 101.2 | 38.1 | 515.0 | 401.1 | 916.1 | 517.8 | 432.8 | 950.6 | 103.8 | 1651 | 1230 | 8.1 |
| lesson | 271.2 | 106.4 | 155.2 | 38.1 | 570.9 | 474.8 | 1045.7 | 589.9 | 493.5 | 1081.8 | 174.0 | 13331 | 12585 | 19.6 |
| side_chat | 271.9 | 106.4 | 151.7 | 37.5 | 567.6 | 612.3 | 1179.9 | 568.9 | 630.8 | 1199.7 | 152.2 | 15510 | 13974 | 25.8 |
| streamed | 274.5 | 110.6 | 155.9 | 37.4 | 578.4 | 484.6 | 1063.1 | 662.7 | 612.3 | 1180.0 | 240.0 | 17700 | 15900 | 26.4 |
| pdf_open | 274.2 | 110.5 | 222.8 | 36.4 | 643.9 | 580.9 | 1224.8 | 701.0 | 745.7 | 1446.7 | 239.0 | 18703 | 16828 | 27.3 |
| pdf_closed | 275.2 | 110.5 | 158.6 | 36.4 | 580.7 | 429.4 | 1010.1 | 644.0 | 638.2 | 1280.4 | 222.9 | 16102 | 14833 | 25.2 |
| after_forced_gc | 274.9 | 110.5 | 155.7 | 36.4 | 577.6 | 398.5 | 976.1 | 580.4 | 429.4 | 1009.8 | 158.6 | 16102 | 14833 | 25.2 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2297570 | main | `-m verstehen.desktop` | 269.8 | 271.2 | 271.9 | 274.5 | 274.2 | 275.2 | 274.9 |
| 2297609 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 20.0 | 20.0 | 19.8 | 19.8 | 19.2 | 19.2 | 19.2 |
| 2297610 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.3 | 14.3 | 14.0 | 14.0 | 13.5 | 13.5 | 13.5 |
| 2297612 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 |
| 2297633 | backend | `-m verstehen.desktop.server 72 63` | 105.9 | 106.4 | 106.4 | 110.6 | 110.5 | 110.5 | 110.5 |
| 2297639 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 101.2 | 155.2 | 151.7 | 155.9 | 222.8 | 158.6 | 155.7 |

## GPU memory, settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2297570 | main | | 401.1 | 474.8 | 612.3 | 484.6 | 580.9 | 429.4 | 398.5 |

## Latency

- startup_ms: 3636
- lesson_open_ms: 606.8
- scroll_max_frame_gap_ms: 66.7
- first_text_ms: 409
- stream_max_frame_gap_ms: 116.6
- pdf_open_ms: 1052.1
- typing_median_ms: 10.4
- typing_max_ms: 27.7
