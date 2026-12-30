# dev short round 2

Commit e35fcf90, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 2992, 'slice_some_avg10': 0.0, 'system_some_avg10': 1.29, 'waited_s': 0}, 'after': {'slice_current_mb': 2960, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.0}. Load 3.7.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: [].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 249.6 | 132.6 | 123.6 | 37.5 | 543.2 | 152.0 | 695.2 | 546.7 | 156.0 | 702.7 | 126.8 | 1645 | 1222 | 10.4 |
| lesson | 252.5 | 132.8 | 175.2 | 37.5 | 597.9 | 209.6 | 807.5 | 617.7 | 239.9 | 850.8 | 194.9 | 13202 | 12454 | 20.7 |
| side_chat | 254.4 | 132.8 | 166.7 | 37.5 | 591.5 | 221.6 | 813.1 | 591.5 | 223.7 | 815.2 | 166.8 | 15666 | 13821 | 28.4 |
| streamed | 257.8 | 136.9 | 169.6 | 37.5 | 601.9 | 227.0 | 828.9 | 682.5 | 242.4 | 924.8 | 250.2 | 16922 | 15717 | 25.0 |
| pdf_open | 259.0 | 136.9 | 215.2 | 37.5 | 648.6 | 279.7 | 928.3 | 652.7 | 295.7 | 948.4 | 217.2 | 17925 | 16645 | 27.3 |
| pdf_closed | 259.1 | 136.9 | 171.2 | 37.5 | 604.8 | 252.6 | 857.4 | 648.7 | 289.1 | 923.9 | 215.2 | 15935 | 14666 | 24.5 |
| after_forced_gc | 259.1 | 136.9 | 167.4 | 37.5 | 600.9 | 207.5 | 808.4 | 603.8 | 207.5 | 811.4 | 170.3 | 15935 | 14666 | 24.5 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2336254 | main | `-m verstehen.desktop` | 249.6 | 252.5 | 254.4 | 257.8 | 259.0 | 259.1 | 259.1 |
| 2336296 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 19.8 | 19.8 | 19.8 | 19.8 | 19.8 | 19.8 | 19.8 |
| 2336297 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 |
| 2336299 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 |
| 2336321 | backend | `-m verstehen.desktop.server 79 69` | 132.6 | 132.8 | 132.8 | 136.9 | 136.9 | 136.9 | 136.9 |
| 2336329 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 123.6 | 175.2 | 166.7 | 169.6 | 215.2 | 171.2 | 167.4 |

## GPU memory, settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2336254 | main | | 152.0 | 209.6 | 221.6 | 227.0 | 279.7 | 252.6 | 207.5 |

## Latency

- startup_ms: 4981
- lesson_open_ms: 663.8
- scroll_max_frame_gap_ms: 50.0
- first_text_ms: 279.9
- stream_max_frame_gap_ms: 33.4
- pdf_open_ms: 781.1
- typing_median_ms: 8.7
- typing_max_ms: 21.1
