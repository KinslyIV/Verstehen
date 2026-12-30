# dev short round 1

Commit e35fcf90, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total.

Slice pressure: {'before': {'slice_current_mb': 3482, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'after': {'slice_current_mb': 3498, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.0}. Load 2.5.

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | total peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 230.8 | 132.7 | 133.2 | 37.8 | 534.5 | 160.4 | 538.0 | 136.8 | 1645 | 1222 | 10.4 |
| lesson | 233.8 | 132.9 | 184.7 | 37.8 | 589.2 | 212.4 | 613.9 | 209.4 | 13202 | 12454 | 20.7 |
| side_chat | 235.8 | 132.9 | 176.6 | 37.8 | 583.2 | 230.2 | 583.3 | 176.7 | 15666 | 13821 | 28.4 |
| streamed | 239.1 | 137.0 | 179.5 | 37.8 | 593.4 | 227.7 | 674.0 | 259.9 | 16922 | 15717 | 25.0 |
| pdf_open | 240.4 | 137.0 | 223.9 | 37.8 | 639.2 | 281.7 | 643.2 | 226.0 | 17925 | 16645 | 27.4 |
| pdf_closed | 240.4 | 137.0 | 180.6 | 37.8 | 595.8 | 251.3 | 639.2 | 223.9 | 15935 | 14666 | 24.5 |
| after_forced_gc | 240.4 | 137.0 | 176.5 | 37.8 | 591.7 | 210.1 | 594.9 | 179.6 | 15935 | 14666 | 24.5 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2121003 | main | `-m verstehen.desktop` | 230.8 | 233.8 | 235.8 | 239.1 | 240.4 | 240.4 | 240.4 |
| 2121077 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 |
| 2121078 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.3 | 14.3 | 14.3 | 14.3 | 14.3 | 14.3 | 14.3 |
| 2121080 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 |
| 2121102 | backend | `-m verstehen.desktop.server 73 71` | 132.7 | 132.9 | 132.9 | 137.0 | 137.0 | 137.0 | 137.0 |
| 2121112 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 133.2 | 184.7 | 176.6 | 179.5 | 223.9 | 180.6 | 176.5 |

## Latency

- startup_ms: 3417
- lesson_open_ms: 583.5
- scroll_max_frame_gap_ms: 33.4
- first_text_ms: 279.7
- stream_max_frame_gap_ms: 50
- pdf_open_ms: 848.5
- typing_median_ms: 10
- typing_max_ms: 25.2
