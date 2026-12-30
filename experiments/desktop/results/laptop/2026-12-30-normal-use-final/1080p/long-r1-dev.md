# dev long round 1

Commit e35fcf90, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3360, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.26, 'waited_s': 0}, 'after': {'slice_current_mb': 3446, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.12}. Load 2.3.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: [].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 248.3 | 132.3 | 125.0 | 37.6 | 543.2 | 164.5 | 707.7 | 546.6 | 164.5 | 711.1 | 128.3 | 1645 | 1222 | 10.4 |
| checkpoint_0 | 251.1 | 132.5 | 169.8 | 37.6 | 591.1 | 199.4 | 790.6 | 653.3 | 242.8 | 896.0 | 232.0 | 24441 | 12454 | 22.1 |
| block_1_replies_side_chat | 256.1 | 137.5 | 185.4 | 37.6 | 616.6 | 200.8 | 817.4 | 706.2 | 267.7 | 939.0 | 274.8 | 19122 | 17889 | 27.3 |
| checkpoint_1 | 256.1 | 137.5 | 179.9 | 37.6 | 611.1 | 234.2 | 845.3 | 639.0 | 258.5 | 893.5 | 207.8 | 29264 | 12454 | 25.3 |
| block_2_second_lesson_note | 256.3 | 137.8 | 187.0 | 37.6 | 618.6 | 229.3 | 847.9 | 731.1 | 258.3 | 949.6 | 299.6 | 15433 | 14105 | 27.2 |
| checkpoint_2 | 256.3 | 137.8 | 184.3 | 37.6 | 616.0 | 241.1 | 857.1 | 644.0 | 263.1 | 903.4 | 212.3 | 26733 | 12454 | 27.0 |
| block_3_pdf | 258.1 | 137.8 | 318.3 | 37.6 | 751.9 | 270.4 | 1022.3 | 758.1 | 307.2 | 1028.4 | 322.6 | 33060 | 18171 | 30.9 |
| checkpoint_3 | 258.1 | 137.8 | 196.9 | 37.6 | 630.5 | 306.9 | 937.4 | 731.8 | 331.2 | 1061.6 | 298.2 | 41397 | 12454 | 28.5 |
| block_4_third_lesson | 257.9 | 138.1 | 203.0 | 37.6 | 636.6 | 204.8 | 841.4 | 790.3 | 339.0 | 1032.4 | 356.6 | 18064 | 16658 | 29.6 |
| checkpoint_4 | 257.8 | 138.1 | 199.9 | 37.6 | 633.4 | 223.5 | 856.9 | 668.9 | 255.7 | 914.6 | 235.2 | 29363 | 12454 | 28.9 |
| block_5_return | 257.9 | 136.8 | 215.3 | 37.6 | 647.6 | 183.0 | 830.6 | 746.5 | 247.1 | 977.0 | 312.7 | 46583 | 18387 | 32.1 |
| checkpoint_5 | 257.9 | 136.9 | 208.1 | 37.6 | 640.5 | 205.7 | 846.1 | 669.8 | 230.0 | 897.1 | 237.3 | 46535 | 12454 | 30.2 |
| final_quiet_30s | 257.6 | 136.8 | 207.8 | 37.6 | 639.8 | 167.8 | 807.6 | 640.5 | 205.7 | 846.2 | 208.1 | 46535 | 12454 | 30.3 |
| after_forced_gc | 257.6 | 136.8 | 204.0 | 37.6 | 636.0 | 167.8 | 803.8 | 639.8 | 167.8 | 807.6 | 207.8 | 46535 | 12454 | 30.3 |

## Settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2298889 | main | `-m verstehen.desktop` | 248.3 | 251.1 | 256.1 | 256.1 | 256.3 | 256.3 | 258.1 | 258.1 | 257.9 | 257.8 | 257.9 | 257.9 | 257.6 | 257.6 |
| 2298928 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 |
| 2298929 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 | 14.1 |
| 2298931 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 |
| 2298953 | backend | `-m verstehen.desktop.server 71 69` | 132.3 | 132.5 | 137.5 | 137.5 | 137.8 | 137.8 | 137.8 | 137.8 | 138.1 | 138.1 | 136.8 | 136.9 | 136.8 | 136.8 |
| 2298960 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 125.0 | 169.8 | 185.4 | 179.9 | 187.0 | 184.3 | 318.3 | 196.9 | 203.0 | 199.9 | 215.3 | 208.1 | 207.8 | 204.0 |

## GPU memory, settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2298889 | main | | 164.5 | 199.4 | 200.8 | 234.2 | 229.3 | 241.1 | 270.4 | 306.9 | 204.8 | 223.5 | 183.0 | 205.7 | 167.8 | 167.8 |

## Latency

- startup_ms: 4158
- lesson_open_ms: 572.6
- scroll_max_frame_gap_ms: 50.0
- first_text_ms: 263.8
- stream_max_frame_gap_ms: 100.1
- pdf_open_ms: 834.7
- typing_median_ms: 11.55
- typing_max_ms: 36.5
