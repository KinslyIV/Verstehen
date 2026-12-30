# dev short round 3

Commit e35fcf90, screen 3840x2160 at 1.5, window 2560x1440. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 2979, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.12, 'waited_s': 0}, 'after': {'slice_current_mb': 3051, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.34}, 'worst_avg10': 0.14}. Load 2.7.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: [].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 271.8 | 132.9 | 123.4 | 37.6 | 565.6 | 397.1 | 962.7 | 569.1 | 401.1 | 970.1 | 126.8 | 1645 | 1222 | 10.4 |
| lesson | 274.0 | 133.1 | 174.3 | 37.6 | 619.0 | 541.1 | 1160.1 | 644.3 | 634.8 | 1277.7 | 199.6 | 13202 | 12454 | 20.7 |
| side_chat | 275.9 | 133.1 | 166.9 | 37.6 | 613.6 | 686.1 | 1299.6 | 613.6 | 704.6 | 1318.3 | 167.0 | 15666 | 13821 | 28.4 |
| streamed | 278.8 | 137.3 | 170.0 | 37.6 | 623.7 | 538.2 | 1161.8 | 706.4 | 686.1 | 1299.6 | 252.6 | 16925 | 15717 | 25.0 |
| pdf_open | 279.6 | 137.3 | 242.2 | 37.6 | 696.7 | 862.1 | 1558.8 | 746.4 | 917.3 | 1663.7 | 251.0 | 17928 | 16645 | 26.6 |
| pdf_closed | 279.6 | 137.3 | 171.4 | 37.6 | 625.9 | 552.3 | 1178.2 | 696.7 | 790.5 | 1481.4 | 242.2 | 15938 | 14666 | 24.5 |
| after_forced_gc | 279.6 | 137.3 | 168.3 | 37.6 | 622.8 | 494.4 | 1117.1 | 625.9 | 552.3 | 1178.2 | 171.4 | 15938 | 14666 | 24.5 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2296789 | main | `-m verstehen.desktop` | 271.8 | 274.0 | 275.9 | 278.8 | 279.6 | 279.6 | 279.6 |
| 2296825 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 |
| 2296826 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 |
| 2296828 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 |
| 2296849 | backend | `-m verstehen.desktop.server 72 70` | 132.9 | 133.1 | 133.1 | 137.3 | 137.3 | 137.3 | 137.3 |
| 2296855 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 123.4 | 174.3 | 166.9 | 170.0 | 242.2 | 171.4 | 168.3 |

## GPU memory, settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2296789 | main | | 397.1 | 541.1 | 686.1 | 538.2 | 862.1 | 552.3 | 494.4 |

## Latency

- startup_ms: 4294
- lesson_open_ms: 627.7
- scroll_max_frame_gap_ms: 66.6
- first_text_ms: 344.7
- stream_max_frame_gap_ms: 50
- pdf_open_ms: 998.4
- typing_median_ms: 11.1
- typing_max_ms: 34.4
