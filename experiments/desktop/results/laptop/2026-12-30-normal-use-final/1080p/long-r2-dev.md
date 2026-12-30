# dev long round 2

Commit e35fcf90, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3423, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0, 'waited_s': 0}, 'after': {'slice_current_mb': 3035, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.0}. Load 0.6.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: [].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 248.5 | 132.2 | 133.3 | 37.6 | 551.5 | 156.0 | 707.4 | 554.8 | 156.0 | 710.7 | 136.6 | 1645 | 1222 | 10.4 |
| checkpoint_0 | 251.6 | 132.5 | 174.1 | 37.6 | 595.7 | 201.3 | 797.0 | 656.1 | 234.3 | 890.4 | 234.4 | 24441 | 12454 | 22.1 |
| block_1_replies_side_chat | 256.0 | 137.4 | 190.1 | 37.5 | 620.9 | 202.2 | 823.2 | 711.1 | 278.2 | 944.1 | 280.0 | 19125 | 17889 | 27.3 |
| checkpoint_1 | 256.0 | 137.4 | 184.8 | 37.4 | 615.6 | 238.8 | 854.4 | 642.8 | 261.1 | 901.4 | 212.0 | 29267 | 12454 | 25.3 |
| block_2_second_lesson_note | 255.2 | 138.1 | 192.2 | 37.2 | 622.7 | 231.9 | 854.6 | 735.1 | 256.4 | 950.2 | 304.5 | 15433 | 14105 | 27.2 |
| checkpoint_2 | 255.2 | 138.1 | 189.7 | 37.2 | 620.2 | 240.8 | 861.0 | 648.7 | 261.0 | 909.8 | 218.2 | 26733 | 12454 | 27.0 |
| block_3_pdf | 256.6 | 138.2 | 321.7 | 37.1 | 753.5 | 267.4 | 1020.9 | 758.2 | 309.3 | 1031.1 | 324.4 | 33312 | 18171 | 31.6 |
| checkpoint_3 | 256.6 | 138.2 | 200.9 | 37.1 | 632.8 | 310.0 | 942.7 | 733.4 | 330.2 | 1063.0 | 301.4 | 41397 | 12454 | 28.5 |
| block_4_third_lesson | 255.5 | 138.8 | 205.9 | 36.7 | 636.9 | 207.3 | 844.2 | 790.7 | 346.8 | 1042.0 | 359.6 | 18064 | 16658 | 29.6 |
| checkpoint_4 | 255.6 | 138.8 | 202.2 | 36.7 | 633.3 | 227.2 | 860.6 | 668.4 | 263.5 | 927.4 | 237.2 | 29363 | 12454 | 28.9 |
| block_5_return | 254.8 | 137.5 | 218.0 | 36.7 | 647.0 | 185.2 | 832.2 | 745.7 | 254.0 | 987.2 | 314.6 | 46583 | 18387 | 32.1 |
| checkpoint_5 | 255.1 | 137.8 | 210.4 | 36.7 | 640.0 | 203.9 | 843.9 | 669.3 | 228.2 | 891.4 | 240.2 | 46535 | 12454 | 30.3 |
| final_quiet_30s | 255.1 | 137.8 | 210.2 | 36.7 | 639.8 | 168.0 | 807.8 | 640.1 | 203.9 | 843.9 | 210.5 | 46535 | 12454 | 30.3 |
| after_forced_gc | 255.1 | 137.8 | 206.3 | 36.7 | 635.9 | 168.0 | 803.9 | 640.2 | 168.0 | 808.2 | 210.6 | 46535 | 12454 | 30.3 |

## Settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2313174 | main | `-m verstehen.desktop` | 248.5 | 251.6 | 256.0 | 256.0 | 255.2 | 255.2 | 256.6 | 256.6 | 255.5 | 255.6 | 254.8 | 255.1 | 255.1 | 255.1 |
| 2313209 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 19.8 | 19.8 | 19.7 | 19.7 | 19.6 | 19.6 | 19.6 | 19.6 | 19.3 | 19.3 | 19.3 | 19.3 | 19.3 | 19.3 |
| 2313210 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.1 | 14.1 | 14.1 | 14.0 | 13.9 | 13.9 | 13.9 | 13.9 | 13.7 | 13.7 | 13.7 | 13.7 | 13.7 | 13.7 |
| 2313213 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 |
| 2313235 | backend | `-m verstehen.desktop.server 82 76` | 132.2 | 132.5 | 137.4 | 137.4 | 138.1 | 138.1 | 138.2 | 138.2 | 138.8 | 138.8 | 137.5 | 137.8 | 137.8 | 137.8 |
| 2313243 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 133.3 | 174.1 | 190.1 | 184.8 | 192.2 | 189.7 | 321.7 | 200.9 | 205.9 | 202.2 | 218.0 | 210.4 | 210.2 | 206.3 |

## GPU memory, settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2313174 | main | | 156.0 | 201.3 | 202.2 | 238.8 | 231.9 | 240.8 | 267.4 | 310.0 | 207.3 | 227.2 | 185.2 | 203.9 | 168.0 | 168.0 |

## Latency

- startup_ms: 3797
- lesson_open_ms: 511.8
- scroll_max_frame_gap_ms: 33.4
- first_text_ms: 230
- stream_max_frame_gap_ms: 116.7
- pdf_open_ms: 803.7
- typing_median_ms: 11.2
- typing_max_ms: 38
