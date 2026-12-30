# dev short round 1

Commit e35fcf90, screen 3840x2160 at 1.5, window 2560x1440. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total.

Slice pressure: {'before': {'slice_current_mb': 3043, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'after': {'slice_current_mb': 2927, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.21}, 'worst_avg10': 0.0}. Load 0.7.

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | total peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 254.2 | 132.1 | 133.5 | 38.0 | 557.7 | 401.1 | 561.5 | 137.2 | 1645 | 1222 | 10.4 |
| lesson | 256.9 | 132.4 | 178.3 | 38.0 | 605.5 | 541.2 | 624.5 | 197.2 | 13202 | 12454 | 20.7 |
| side_chat | 259.0 | 132.5 | 171.1 | 38.0 | 600.6 | 745.5 | 600.6 | 171.2 | 15666 | 13821 | 28.4 |
| streamed | 261.4 | 136.7 | 171.2 | 37.4 | 606.7 | 618.5 | 689.8 | 254.3 | 16922 | 15717 | 24.9 |
| pdf_open | 260.5 | 136.8 | 246.4 | 32.5 | 676.1 | 819.7 | 725.3 | 255.1 | 17925 | 16645 | 26.2 |
| pdf_closed | 260.4 | 136.8 | 178.9 | 32.0 | 608.1 | 520.4 | 676.2 | 246.4 | 15935 | 14666 | 24.2 |
| after_forced_gc | 260.4 | 136.8 | 176.0 | 32.0 | 605.2 | 452.9 | 608.1 | 178.9 | 15935 | 14666 | 24.2 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2134676 | main | `-m verstehen.desktop` | 254.2 | 256.9 | 259.0 | 261.4 | 260.5 | 260.4 | 260.4 |
| 2134710 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 20.0 | 20.0 | 20.0 | 19.7 | 17.3 | 17.1 | 17.1 |
| 2134711 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.2 | 14.2 | 14.2 | 13.9 | 11.6 | 11.3 | 11.3 |
| 2134713 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.8 | 3.8 | 3.8 | 3.8 | 3.6 | 3.6 | 3.6 |
| 2134735 | backend | `-m verstehen.desktop.server 78 76` | 132.1 | 132.4 | 132.5 | 136.7 | 136.8 | 136.8 | 136.8 |
| 2134742 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 133.5 | 178.3 | 171.1 | 171.2 | 246.4 | 178.9 | 176.0 |

## Latency

- startup_ms: 3600
- lesson_open_ms: 528.3
- scroll_max_frame_gap_ms: 83.3
- first_text_ms: 334.4
- stream_max_frame_gap_ms: 33.4
- pdf_open_ms: 1015.1
- typing_median_ms: 11.6
- typing_max_ms: 27.3
