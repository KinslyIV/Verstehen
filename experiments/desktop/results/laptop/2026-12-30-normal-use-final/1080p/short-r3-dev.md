# dev short round 3

Commit e35fcf90, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 2964, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0, 'waited_s': 0}, 'after': {'slice_current_mb': 2981, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.0}. Load 2.6.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: [].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 251.1 | 132.4 | 124.8 | 37.8 | 546.1 | 164.5 | 710.5 | 549.8 | 164.5 | 714.3 | 128.6 | 1645 | 1222 | 10.4 |
| lesson | 254.0 | 132.8 | 175.8 | 37.7 | 600.3 | 219.8 | 820.1 | 620.0 | 252.4 | 866.4 | 195.5 | 13202 | 12454 | 20.7 |
| side_chat | 255.8 | 132.8 | 167.3 | 37.7 | 593.7 | 227.1 | 820.8 | 593.7 | 233.2 | 826.9 | 167.3 | 15666 | 13821 | 28.4 |
| streamed | 258.9 | 137.0 | 167.8 | 37.7 | 601.4 | 228.0 | 829.3 | 680.7 | 245.4 | 926.1 | 247.3 | 16922 | 15717 | 24.9 |
| pdf_open | 260.1 | 137.0 | 213.7 | 37.7 | 648.6 | 280.4 | 928.9 | 652.6 | 296.5 | 949.1 | 215.8 | 17925 | 16645 | 27.3 |
| pdf_closed | 260.1 | 137.0 | 170.2 | 37.7 | 605.1 | 253.0 | 858.0 | 648.6 | 289.4 | 924.5 | 213.8 | 15935 | 14666 | 24.5 |
| after_forced_gc | 260.1 | 137.0 | 167.4 | 37.7 | 602.2 | 207.9 | 810.1 | 605.2 | 207.9 | 813.1 | 170.4 | 15935 | 14666 | 24.5 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2337241 | main | `-m verstehen.desktop` | 251.1 | 254.0 | 255.8 | 258.9 | 260.1 | 260.1 | 260.1 |
| 2337279 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 |
| 2337280 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 |
| 2337282 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 |
| 2337303 | backend | `-m verstehen.desktop.server 71 69` | 132.4 | 132.8 | 132.8 | 137.0 | 137.0 | 137.0 | 137.0 |
| 2337313 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 124.8 | 175.8 | 167.3 | 167.8 | 213.7 | 170.2 | 167.4 |

## GPU memory, settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2337241 | main | | 164.5 | 219.8 | 227.1 | 228.0 | 280.4 | 253.0 | 207.9 |

## Latency

- startup_ms: 3361
- lesson_open_ms: 510.2
- scroll_max_frame_gap_ms: 33.4
- first_text_ms: 225.5
- stream_max_frame_gap_ms: 52.9
- pdf_open_ms: 788.7
- typing_median_ms: 10.2
- typing_max_ms: 23
