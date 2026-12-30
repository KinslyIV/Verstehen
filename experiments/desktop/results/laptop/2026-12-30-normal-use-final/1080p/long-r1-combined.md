# combined long round 1

Commit 94a7d2e0, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3447, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0, 'waited_s': 0}, 'after': {'slice_current_mb': 3363, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.14}. Load 1.9.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: ["the screens' drivers are ['amdgpu', 'nvidia']"].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 245.5 | 106.0 | 106.3 | 37.9 | 495.6 | 160.5 | 656.1 | 498.2 | 164.5 | 662.7 | 108.6 | 1651 | 1230 | 8.1 |
| checkpoint_0 | 248.3 | 106.4 | 143.9 | 37.9 | 536.4 | 163.7 | 700.2 | 600.5 | 183.2 | 783.7 | 207.6 | 13331 | 12585 | 20.0 |
| block_1_replies_side_chat | 251.7 | 111.2 | 170.3 | 37.9 | 571.0 | 153.7 | 724.8 | 662.6 | 281.5 | 941.4 | 261.5 | 20182 | 18102 | 28.5 |
| checkpoint_1 | 251.7 | 111.2 | 156.5 | 37.9 | 557.2 | 171.0 | 728.2 | 598.2 | 187.0 | 779.1 | 197.1 | 13781 | 12591 | 24.7 |
| block_2_second_lesson_note | 251.9 | 111.9 | 168.7 | 37.9 | 570.4 | 179.0 | 749.3 | 655.3 | 270.8 | 915.6 | 253.3 | 15582 | 14254 | 27.9 |
| checkpoint_2 | 251.9 | 111.9 | 160.4 | 37.9 | 562.0 | 182.9 | 745.0 | 601.0 | 191.0 | 788.0 | 199.0 | 15158 | 12591 | 26.8 |
| block_3_pdf | 253.5 | 112.0 | 298.0 | 37.9 | 701.3 | 247.8 | 949.1 | 705.6 | 253.9 | 959.5 | 300.0 | 21809 | 18380 | 31.5 |
| checkpoint_3 | 253.5 | 112.0 | 171.7 | 37.9 | 575.1 | 233.9 | 809.0 | 681.0 | 259.1 | 937.0 | 277.3 | 15217 | 12591 | 27.5 |
| block_4_third_lesson | 253.7 | 112.5 | 183.7 | 37.9 | 587.8 | 177.5 | 765.4 | 705.9 | 260.9 | 933.9 | 301.2 | 18243 | 16837 | 30.7 |
| checkpoint_4 | 253.7 | 112.5 | 174.5 | 37.9 | 578.6 | 172.7 | 751.3 | 617.3 | 190.7 | 799.9 | 212.8 | 15221 | 12591 | 28.7 |
| block_5_return | 253.7 | 111.7 | 186.7 | 37.9 | 589.9 | 162.7 | 752.7 | 684.5 | 194.2 | 878.6 | 279.9 | 21292 | 18614 | 31.5 |
| checkpoint_5 | 253.7 | 111.8 | 175.6 | 37.9 | 579.0 | 171.8 | 750.8 | 613.5 | 183.9 | 795.2 | 209.8 | 15221 | 12591 | 28.9 |
| final_quiet_30s | 253.7 | 111.8 | 175.3 | 37.9 | 578.7 | 149.2 | 727.9 | 579.0 | 171.8 | 750.9 | 175.6 | 15221 | 12591 | 28.9 |
| after_forced_gc | 253.7 | 111.8 | 172.8 | 37.9 | 576.2 | 149.2 | 725.4 | 578.7 | 149.2 | 727.9 | 175.3 | 15221 | 12591 | 28.9 |

## Settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2302696 | main | `-m verstehen.desktop` | 245.5 | 248.3 | 251.7 | 251.7 | 251.9 | 251.9 | 253.5 | 253.5 | 253.7 | 253.7 | 253.7 | 253.7 | 253.7 | 253.7 |
| 2302756 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 |
| 2302757 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 |
| 2302759 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 |
| 2302781 | backend | `-m verstehen.desktop.server 72 70` | 106.0 | 106.4 | 111.2 | 111.2 | 111.9 | 111.9 | 112.0 | 112.0 | 112.5 | 112.5 | 111.7 | 111.8 | 111.8 | 111.8 |
| 2302789 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 106.3 | 143.9 | 170.3 | 156.5 | 168.7 | 160.4 | 298.0 | 171.7 | 183.7 | 174.5 | 186.7 | 175.6 | 175.3 | 172.8 |

## GPU memory, settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2302696 | main | | 160.5 | 163.7 | 153.7 | 171.0 | 179.0 | 182.9 | 247.8 | 233.9 | 177.5 | 172.7 | 162.7 | 171.8 | 149.2 | 149.2 |

## Latency

- startup_ms: 3466
- lesson_open_ms: 522.9
- scroll_max_frame_gap_ms: 49.9
- first_text_ms: 277.8
- stream_max_frame_gap_ms: 66.6
- pdf_open_ms: 745.5
- typing_median_ms: 11.4
- typing_max_ms: 38.1
