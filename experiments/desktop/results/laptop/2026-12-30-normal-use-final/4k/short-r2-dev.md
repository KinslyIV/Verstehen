# dev short round 2

Commit e35fcf90, screen 3840x2160 at 1.5, window 2560x1440. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3089, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0, 'waited_s': 0}, 'after': {'slice_current_mb': 2978, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.12}, 'worst_avg10': 0.14}. Load 3.0.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: [].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 273.7 | 132.7 | 133.1 | 37.9 | 577.4 | 413.8 | 991.2 | 580.7 | 415.8 | 996.5 | 136.4 | 1645 | 1222 | 10.4 |
| lesson | 275.7 | 133.1 | 178.0 | 37.9 | 624.6 | 544.6 | 1169.2 | 643.3 | 636.2 | 1274.9 | 196.6 | 13202 | 12454 | 20.7 |
| side_chat | 277.5 | 132.9 | 171.0 | 37.9 | 619.3 | 678.1 | 1297.4 | 619.6 | 686.1 | 1305.7 | 171.1 | 15666 | 13821 | 28.4 |
| streamed | 280.0 | 137.1 | 172.7 | 37.9 | 627.7 | 558.7 | 1186.4 | 710.6 | 678.1 | 1297.4 | 255.3 | 16922 | 15717 | 25.0 |
| pdf_open | 280.4 | 137.2 | 245.2 | 37.5 | 700.2 | 801.7 | 1501.9 | 750.0 | 854.8 | 1604.8 | 253.9 | 17925 | 16645 | 26.8 |
| pdf_closed | 279.5 | 137.2 | 174.6 | 36.1 | 627.5 | 552.4 | 1179.8 | 700.2 | 776.2 | 1469.7 | 245.2 | 15935 | 14666 | 24.4 |
| after_forced_gc | 279.5 | 137.2 | 171.6 | 36.1 | 624.4 | 494.4 | 1118.8 | 627.4 | 552.4 | 1179.8 | 174.6 | 15935 | 14666 | 24.4 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2295919 | main | `-m verstehen.desktop` | 273.7 | 275.7 | 277.5 | 280.0 | 280.4 | 279.5 | 279.5 |
| 2295971 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 19.9 | 19.9 | 19.9 | 19.9 | 19.7 | 19.1 | 19.1 |
| 2295972 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.3 | 14.3 | 14.3 | 14.3 | 14.1 | 13.4 | 13.4 |
| 2295978 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.6 | 3.6 | 3.6 |
| 2296000 | backend | `-m verstehen.desktop.server 71 69` | 132.7 | 133.1 | 132.9 | 137.1 | 137.2 | 137.2 | 137.2 |
| 2296006 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 133.1 | 178.0 | 171.0 | 172.7 | 245.2 | 174.6 | 171.6 |

## GPU memory, settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2295919 | main | | 413.8 | 544.6 | 678.1 | 558.7 | 801.7 | 552.4 | 494.4 |

## Latency

- startup_ms: 4113
- lesson_open_ms: 743.3
- scroll_max_frame_gap_ms: 50
- first_text_ms: 298.1
- stream_max_frame_gap_ms: 50
- pdf_open_ms: 956.5
- typing_median_ms: 9.8
- typing_max_ms: 44
