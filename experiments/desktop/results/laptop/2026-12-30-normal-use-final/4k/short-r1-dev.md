# dev short round 1

Commit e35fcf90, screen 3840x2160 at 1.5, window 2560x1440. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3739, 'slice_some_avg10': 0.58, 'system_some_avg10': 0.56, 'waited_s': 0}, 'after': {'slice_current_mb': 3363, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.4}, 'worst_avg10': 0.38}. Load 5.4.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: [].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 271.2 | 132.5 | 133.3 | 37.9 | 574.9 | 399.2 | 974.1 | 578.2 | 401.2 | 979.4 | 136.4 | 1645 | 1222 | 10.4 |
| lesson | 273.3 | 132.8 | 184.5 | 37.9 | 628.4 | 546.7 | 1175.1 | 653.2 | 643.8 | 1295.1 | 208.9 | 13202 | 12454 | 20.7 |
| side_chat | 274.9 | 132.5 | 177.1 | 37.7 | 622.1 | 698.8 | 1321.0 | 622.9 | 710.9 | 1333.1 | 177.1 | 15666 | 13821 | 28.4 |
| streamed | 277.2 | 136.8 | 178.7 | 37.0 | 629.7 | 554.3 | 1184.0 | 713.4 | 698.8 | 1336.5 | 261.1 | 16925 | 15717 | 25.0 |
| pdf_open | 274.0 | 137.4 | 250.9 | 34.6 | 697.0 | 831.3 | 1528.3 | 714.5 | 886.5 | 1601.1 | 259.7 | 17928 | 16645 | 26.6 |
| pdf_closed | 274.1 | 137.4 | 179.7 | 34.6 | 625.8 | 552.5 | 1178.3 | 697.0 | 775.9 | 1467.1 | 250.9 | 15938 | 14666 | 24.5 |
| after_forced_gc | 274.1 | 137.4 | 176.7 | 34.6 | 622.9 | 494.5 | 1117.3 | 625.8 | 552.5 | 1178.3 | 179.7 | 15938 | 14666 | 24.5 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2293235 | main | `-m verstehen.desktop` | 271.2 | 273.3 | 274.9 | 277.2 | 274.0 | 274.1 | 274.1 |
| 2293277 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 20.0 | 19.9 | 19.8 | 19.5 | 18.4 | 18.4 | 18.4 |
| 2293278 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.2 | 14.2 | 14.1 | 13.8 | 12.6 | 12.6 | 12.6 |
| 2293280 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.6 | 3.6 | 3.6 |
| 2293302 | backend | `-m verstehen.desktop.server 84 82` | 132.5 | 132.8 | 132.5 | 136.8 | 137.4 | 137.4 | 137.4 |
| 2293312 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 133.3 | 184.5 | 177.1 | 178.7 | 250.9 | 179.7 | 176.7 |

## GPU memory, settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2293235 | main | | 399.2 | 546.7 | 698.8 | 554.3 | 831.3 | 552.5 | 494.5 |

## Latency

- startup_ms: 4764
- lesson_open_ms: 685.2
- scroll_max_frame_gap_ms: 99.9
- first_text_ms: 378.9
- stream_max_frame_gap_ms: 45.6
- pdf_open_ms: 900
- typing_median_ms: 10.6
- typing_max_ms: 57
