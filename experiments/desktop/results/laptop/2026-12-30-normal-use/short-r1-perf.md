# perf short round 1

Commit cc96913a, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total.

Slice pressure: {'before': {'slice_current_mb': 3498, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'after': {'slice_current_mb': 3504, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.32}. Load 2.5.

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | total peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 227.2 | 105.7 | 106.7 | 37.7 | 477.2 | 158.4 | 480.1 | 109.3 | 1651 | 1230 | 8.0 |
| lesson | 230.0 | 106.0 | 153.7 | 37.7 | 527.4 | 214.0 | 542.8 | 169.1 | 13210 | 12465 | 18.1 |
| side_chat | 231.3 | 106.2 | 153.0 | 37.7 | 528.1 | 230.4 | 528.5 | 153.1 | 15399 | 13846 | 24.3 |
| streamed | 235.1 | 110.4 | 156.9 | 37.7 | 540.1 | 233.2 | 618.7 | 235.5 | 16949 | 15742 | 24.6 |
| pdf_open | 235.6 | 110.4 | 203.8 | 37.7 | 587.4 | 285.0 | 599.9 | 205.8 | 17952 | 16670 | 27.0 |
| pdf_closed | 235.6 | 110.4 | 159.8 | 37.7 | 543.4 | 251.3 | 587.4 | 203.8 | 15954 | 14683 | 24.0 |
| after_forced_gc | 235.6 | 110.4 | 156.7 | 37.7 | 540.4 | 199.6 | 543.8 | 159.9 | 15954 | 14683 | 24.0 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2121904 | main | `-m verstehen.desktop` | 227.2 | 230.0 | 231.3 | 235.1 | 235.6 | 235.6 | 235.6 |
| 2121941 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 |
| 2121942 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 |
| 2121944 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 |
| 2121967 | backend | `-m verstehen.desktop.server 71 69` | 105.7 | 106.0 | 106.2 | 110.4 | 110.4 | 110.4 | 110.4 |
| 2121973 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 106.7 | 153.7 | 153.0 | 156.9 | 203.8 | 159.8 | 156.7 |

## Latency

- startup_ms: 3032
- lesson_open_ms: 553.6
- scroll_max_frame_gap_ms: 33.4
- first_text_ms: 441.1
- stream_max_frame_gap_ms: 50.1
- pdf_open_ms: 884
- typing_median_ms: 10.2
- typing_max_ms: 35
