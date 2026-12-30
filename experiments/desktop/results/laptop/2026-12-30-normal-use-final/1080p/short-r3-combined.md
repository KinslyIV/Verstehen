# combined short round 3

Commit 94a7d2e0, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 2981, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0, 'waited_s': 0}, 'after': {'slice_current_mb': 3022, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.04}, 'worst_avg10': 0.0}. Load 2.1.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: ["the screens' drivers are ['amdgpu', 'nvidia']"].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 246.8 | 105.7 | 101.8 | 37.8 | 492.1 | 152.0 | 644.1 | 495.7 | 156.0 | 651.7 | 104.4 | 1651 | 1230 | 8.1 |
| lesson | 248.6 | 106.1 | 154.3 | 37.8 | 546.9 | 173.0 | 719.9 | 565.7 | 199.5 | 758.1 | 173.1 | 13331 | 12585 | 19.6 |
| side_chat | 249.7 | 106.2 | 150.5 | 37.8 | 544.2 | 193.1 | 737.3 | 544.6 | 203.2 | 747.7 | 150.6 | 15505 | 13974 | 25.7 |
| streamed | 252.0 | 110.2 | 155.2 | 37.4 | 554.8 | 177.0 | 731.8 | 623.9 | 265.7 | 889.6 | 223.3 | 17700 | 15900 | 26.4 |
| pdf_open | 252.9 | 110.2 | 196.3 | 37.4 | 596.9 | 183.4 | 780.2 | 609.3 | 197.4 | 806.7 | 206.4 | 18703 | 16828 | 27.4 |
| pdf_closed | 253.0 | 110.2 | 159.7 | 37.4 | 560.3 | 181.4 | 741.8 | 596.9 | 207.9 | 793.4 | 196.3 | 16102 | 14833 | 25.2 |
| after_forced_gc | 253.0 | 110.2 | 156.9 | 37.4 | 557.5 | 172.8 | 730.3 | 560.7 | 172.8 | 733.5 | 159.8 | 16102 | 14833 | 25.2 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2345531 | main | `-m verstehen.desktop` | 246.8 | 248.6 | 249.7 | 252.0 | 252.9 | 253.0 | 253.0 |
| 2345579 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 19.9 | 19.9 | 19.9 | 19.8 | 19.8 | 19.8 | 19.8 |
| 2345580 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.2 | 14.2 | 14.2 | 14.0 | 14.0 | 14.0 | 14.0 |
| 2345582 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.6 | 3.6 | 3.6 | 3.6 |
| 2345605 | backend | `-m verstehen.desktop.server 79 70` | 105.7 | 106.1 | 106.2 | 110.2 | 110.2 | 110.2 | 110.2 |
| 2345611 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 101.8 | 154.3 | 150.5 | 155.2 | 196.3 | 159.7 | 156.9 |

## GPU memory, settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2345531 | main | | 152.0 | 173.0 | 193.1 | 177.0 | 183.4 | 181.4 | 172.8 |

## Latency

- startup_ms: 3475
- lesson_open_ms: 463.2
- scroll_max_frame_gap_ms: 50
- first_text_ms: 226.7
- stream_max_frame_gap_ms: 33.4
- pdf_open_ms: 775.8
- typing_median_ms: 9
- typing_max_ms: 28.7
