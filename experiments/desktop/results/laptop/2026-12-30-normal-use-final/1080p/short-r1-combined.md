# combined short round 1

Commit 94a7d2e0, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3107, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.08, 'waited_s': 0}, 'after': {'slice_current_mb': 3134, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.0}. Load 3.5.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: ["the screens' drivers are ['amdgpu', 'nvidia']"].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 242.8 | 105.6 | 106.7 | 38.4 | 493.5 | 162.5 | 656.0 | 496.3 | 162.5 | 658.8 | 109.2 | 1651 | 1230 | 8.1 |
| lesson | 244.5 | 106.0 | 156.2 | 38.4 | 545.1 | 162.0 | 707.1 | 563.9 | 180.6 | 738.3 | 174.7 | 13331 | 12585 | 19.6 |
| side_chat | 245.5 | 106.1 | 152.6 | 38.4 | 542.6 | 195.4 | 738.1 | 548.4 | 203.5 | 746.5 | 159.3 | 15511 | 13974 | 25.8 |
| streamed | 248.5 | 110.3 | 156.7 | 38.4 | 554.0 | 172.9 | 726.9 | 636.8 | 259.8 | 896.5 | 239.5 | 17703 | 15900 | 26.4 |
| pdf_open | 249.3 | 110.3 | 198.7 | 38.4 | 596.7 | 183.3 | 780.0 | 607.6 | 195.3 | 803.0 | 206.3 | 18706 | 16828 | 27.4 |
| pdf_closed | 249.3 | 110.3 | 162.1 | 38.4 | 560.1 | 178.5 | 738.6 | 596.7 | 205.0 | 790.7 | 198.7 | 16105 | 14833 | 25.2 |
| after_forced_gc | 249.3 | 110.3 | 158.1 | 38.4 | 556.1 | 163.3 | 719.4 | 559.5 | 172.8 | 732.2 | 161.2 | 16105 | 14833 | 25.2 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2333827 | main | `-m verstehen.desktop` | 242.8 | 244.5 | 245.5 | 248.5 | 249.3 | 249.3 | 249.3 |
| 2333863 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 20.2 | 20.2 | 20.2 | 20.2 | 20.2 | 20.2 | 20.2 |
| 2333864 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 |
| 2333866 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 |
| 2333889 | backend | `-m verstehen.desktop.server 71 69` | 105.6 | 106.0 | 106.1 | 110.3 | 110.3 | 110.3 | 110.3 |
| 2333898 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 106.7 | 156.2 | 152.6 | 156.7 | 198.7 | 162.1 | 158.1 |

## GPU memory, settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2333827 | main | | 162.5 | 162.0 | 195.4 | 172.9 | 183.3 | 178.5 | 163.3 |

## Latency

- startup_ms: 3475
- lesson_open_ms: 530.5
- scroll_max_frame_gap_ms: 33.4
- first_text_ms: 296.7
- stream_max_frame_gap_ms: 66.7
- pdf_open_ms: 784
- typing_median_ms: 10.1
- typing_max_ms: 22.8
