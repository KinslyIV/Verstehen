# dev short round 1

Commit e35fcf90, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3127, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0, 'waited_s': 0}, 'after': {'slice_current_mb': 3107, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.08}, 'worst_avg10': 0.0}. Load 1.1.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: [].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 246.3 | 132.3 | 129.9 | 37.4 | 545.9 | 162.5 | 708.5 | 549.8 | 164.5 | 714.4 | 133.8 | 1645 | 1222 | 10.4 |
| lesson | 249.2 | 132.5 | 184.4 | 37.4 | 603.6 | 206.0 | 809.6 | 623.1 | 237.5 | 852.7 | 203.9 | 13202 | 12454 | 20.7 |
| side_chat | 251.1 | 132.5 | 176.3 | 37.4 | 597.3 | 219.5 | 816.7 | 597.3 | 233.6 | 830.9 | 176.3 | 15666 | 13821 | 28.4 |
| streamed | 254.4 | 136.7 | 178.5 | 37.4 | 607.1 | 226.6 | 833.7 | 688.3 | 249.5 | 937.8 | 259.6 | 16922 | 15717 | 25.0 |
| pdf_open | 255.7 | 136.7 | 223.8 | 37.4 | 653.8 | 283.8 | 937.6 | 655.9 | 295.8 | 951.7 | 224.9 | 17925 | 16645 | 27.1 |
| pdf_closed | 255.8 | 136.7 | 179.8 | 37.4 | 609.7 | 254.9 | 864.6 | 653.8 | 291.4 | 931.3 | 223.8 | 15935 | 14666 | 24.5 |
| after_forced_gc | 255.7 | 136.7 | 175.9 | 37.4 | 605.8 | 209.9 | 815.7 | 608.8 | 209.9 | 818.6 | 178.9 | 15935 | 14666 | 24.5 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2332769 | main | `-m verstehen.desktop` | 246.3 | 249.2 | 251.1 | 254.4 | 255.7 | 255.8 | 255.7 |
| 2332875 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 19.7 | 19.7 | 19.7 | 19.7 | 19.7 | 19.7 | 19.7 |
| 2332876 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.0 | 14.0 | 14.0 | 14.0 | 14.0 | 14.0 | 14.0 |
| 2332878 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 |
| 2332900 | backend | `-m verstehen.desktop.server 72 70` | 132.3 | 132.5 | 132.5 | 136.7 | 136.7 | 136.7 | 136.7 |
| 2332908 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 129.9 | 184.4 | 176.3 | 178.5 | 223.8 | 179.8 | 175.9 |

## GPU memory, settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2332769 | main | | 162.5 | 206.0 | 219.5 | 226.6 | 283.8 | 254.9 | 209.9 |

## Latency

- startup_ms: 4241
- lesson_open_ms: 531.2
- scroll_max_frame_gap_ms: 33.4
- first_text_ms: 266.7
- stream_max_frame_gap_ms: 33.3
- pdf_open_ms: 831.4
- typing_median_ms: 9.4
- typing_max_ms: 30.2
