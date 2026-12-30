# combined short round 2

Commit 94a7d2e0, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3134, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0, 'waited_s': 0}, 'after': {'slice_current_mb': 2990, 'slice_some_avg10': 0.0, 'system_some_avg10': 1.29}, 'worst_avg10': 0.0}. Load 2.2.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: ["the screens' drivers are ['amdgpu', 'nvidia']"].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 244.1 | 105.6 | 106.8 | 38.5 | 495.0 | 158.4 | 653.4 | 498.2 | 164.5 | 662.7 | 109.7 | 1651 | 1230 | 8.1 |
| lesson | 245.6 | 106.0 | 155.8 | 38.5 | 545.9 | 164.3 | 710.2 | 563.5 | 183.5 | 742.4 | 173.4 | 13331 | 12585 | 19.6 |
| side_chat | 246.7 | 106.0 | 153.1 | 38.5 | 544.4 | 197.4 | 741.9 | 544.6 | 205.5 | 750.2 | 153.2 | 15505 | 13974 | 25.7 |
| streamed | 246.0 | 110.2 | 155.1 | 36.7 | 548.0 | 174.9 | 723.0 | 613.2 | 265.5 | 878.7 | 215.5 | 17703 | 15900 | 26.4 |
| pdf_open | 247.7 | 110.2 | 195.3 | 36.7 | 589.9 | 183.6 | 773.5 | 600.9 | 197.7 | 798.6 | 204.1 | 18706 | 16828 | 27.4 |
| pdf_closed | 247.4 | 110.2 | 158.2 | 36.7 | 552.6 | 183.6 | 736.2 | 589.9 | 208.1 | 786.7 | 195.3 | 16105 | 14833 | 25.2 |
| after_forced_gc | 247.3 | 110.2 | 154.1 | 36.7 | 548.4 | 177.9 | 726.3 | 552.0 | 177.9 | 729.9 | 157.4 | 16105 | 14833 | 25.2 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2334730 | main | `-m verstehen.desktop` | 244.1 | 245.6 | 246.7 | 246.0 | 247.7 | 247.4 | 247.3 |
| 2334766 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 20.2 | 20.2 | 20.2 | 19.4 | 19.4 | 19.4 | 19.4 |
| 2334767 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.5 | 14.5 | 14.5 | 13.7 | 13.7 | 13.6 | 13.6 |
| 2334769 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 |
| 2334791 | backend | `-m verstehen.desktop.server 77 74` | 105.6 | 106.0 | 106.0 | 110.2 | 110.2 | 110.2 | 110.2 |
| 2334798 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 106.8 | 155.8 | 153.1 | 155.1 | 195.3 | 158.2 | 154.1 |

## GPU memory, settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2334730 | main | | 158.4 | 164.3 | 197.4 | 174.9 | 183.6 | 183.6 | 177.9 |

## Latency

- startup_ms: 2841
- lesson_open_ms: 476.9
- scroll_max_frame_gap_ms: 33.4
- first_text_ms: 285.7
- stream_max_frame_gap_ms: 33.4
- pdf_open_ms: 828.4
- typing_median_ms: 9.3
- typing_max_ms: 22.6
