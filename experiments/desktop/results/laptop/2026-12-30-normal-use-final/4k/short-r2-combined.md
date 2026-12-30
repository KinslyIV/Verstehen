# combined short round 2

Commit 94a7d2e0, screen 3840x2160 at 1.5, window 2560x1440. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3287, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.07, 'waited_s': 0}, 'after': {'slice_current_mb': 3088, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.14}. Load 3.7.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: ["the screens' drivers are ['amdgpu', 'nvidia']"].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 271.2 | 105.7 | 105.9 | 38.4 | 521.3 | 401.1 | 922.4 | 524.1 | 401.1 | 925.2 | 108.4 | 1651 | 1230 | 8.1 |
| lesson | 273.0 | 106.2 | 154.6 | 38.4 | 572.2 | 472.9 | 1045.0 | 590.6 | 515.7 | 1106.3 | 172.7 | 13331 | 12585 | 19.6 |
| side_chat | 273.8 | 106.4 | 152.0 | 38.2 | 570.4 | 600.8 | 1171.2 | 570.7 | 608.8 | 1179.5 | 152.1 | 15510 | 13974 | 25.8 |
| streamed | 276.4 | 110.5 | 156.7 | 38.2 | 581.8 | 491.3 | 1073.1 | 666.2 | 600.8 | 1182.8 | 241.0 | 17700 | 15900 | 26.4 |
| pdf_open | 276.9 | 110.5 | 223.3 | 38.2 | 648.9 | 548.7 | 1197.6 | 673.5 | 713.6 | 1387.1 | 239.0 | 18703 | 16828 | 27.3 |
| pdf_closed | 277.2 | 110.5 | 159.0 | 38.2 | 584.9 | 420.0 | 1004.9 | 648.9 | 609.9 | 1255.6 | 223.3 | 16102 | 14833 | 25.2 |
| after_forced_gc | 276.9 | 110.5 | 156.2 | 38.2 | 581.8 | 398.6 | 980.3 | 584.6 | 420.0 | 1004.6 | 159.0 | 16102 | 14833 | 25.2 |

## Settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2295150 | main | `-m verstehen.desktop` | 271.2 | 273.0 | 273.8 | 276.4 | 276.9 | 277.2 | 276.9 |
| 2295186 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 20.2 | 20.2 | 20.1 | 20.1 | 20.1 | 20.1 | 20.1 |
| 2295187 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.5 | 14.5 | 14.4 | 14.4 | 14.4 | 14.4 | 14.4 |
| 2295189 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 |
| 2295212 | backend | `-m verstehen.desktop.server 71 69` | 105.7 | 106.2 | 106.4 | 110.5 | 110.5 | 110.5 | 110.5 |
| 2295220 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 105.9 | 154.6 | 152.0 | 156.7 | 223.3 | 159.0 | 156.2 |

## GPU memory, settled, per process

| pid | class | command | idle | lesson | side_chat | streamed | pdf_open | pdf_closed | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|
| 2295150 | main | | 401.1 | 472.9 | 600.8 | 491.3 | 548.7 | 420.0 | 398.6 |

## Latency

- startup_ms: 3572
- lesson_open_ms: 590.5
- scroll_max_frame_gap_ms: 50
- first_text_ms: 319.5
- stream_max_frame_gap_ms: 49.9
- pdf_open_ms: 985.6
- typing_median_ms: 10.6
- typing_max_ms: 32.7
