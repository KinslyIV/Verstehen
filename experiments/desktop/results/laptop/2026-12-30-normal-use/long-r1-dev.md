# dev long round 1

Commit e35fcf90, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total.

Slice pressure: {'before': {'slice_current_mb': 3480, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'after': {'slice_current_mb': 3531, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.14}. Load 2.5.

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | total peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 232.5 | 132.4 | 133.9 | 37.8 | 536.6 | 156.0 | 540.2 | 137.6 | 1645 | 1222 | 10.4 |
| checkpoint_0 | 235.3 | 132.7 | 174.4 | 37.8 | 580.3 | 201.4 | 641.5 | 235.6 | 24441 | 12454 | 22.1 |
| block_1_replies_side_chat | 239.9 | 137.7 | 192.4 | 37.8 | 607.8 | 199.9 | 697.3 | 281.9 | 19122 | 17889 | 27.3 |
| checkpoint_1 | 239.9 | 137.7 | 186.8 | 37.8 | 602.2 | 236.4 | 630.2 | 214.7 | 29264 | 12454 | 25.3 |
| block_2_second_lesson_note | 240.0 | 138.3 | 192.8 | 37.8 | 608.9 | 230.3 | 715.1 | 298.8 | 15433 | 14105 | 27.2 |
| checkpoint_2 | 240.3 | 138.3 | 190.3 | 37.8 | 606.7 | 237.8 | 634.2 | 217.7 | 26733 | 12454 | 27.0 |
| block_3_pdf | 242.0 | 138.5 | 323.6 | 37.8 | 741.9 | 267.9 | 748.2 | 327.9 | 33312 | 18171 | 31.6 |
| checkpoint_3 | 242.0 | 138.5 | 203.3 | 37.8 | 621.7 | 308.4 | 722.4 | 304.0 | 41397 | 12454 | 28.5 |
| block_4_third_lesson | 242.3 | 139.2 | 209.7 | 37.8 | 629.0 | 207.1 | 783.3 | 364.1 | 18064 | 16658 | 29.6 |
| checkpoint_4 | 242.2 | 139.2 | 206.7 | 37.8 | 625.9 | 227.5 | 660.8 | 241.5 | 29366 | 12454 | 28.9 |
| block_5_return | 242.3 | 138.1 | 221.7 | 37.8 | 639.8 | 217.2 | 739.3 | 319.9 | 46583 | 18387 | 32.1 |
| checkpoint_5 | 242.3 | 138.1 | 213.9 | 37.8 | 632.1 | 205.0 | 662.7 | 244.5 | 46535 | 12454 | 30.2 |
| final_quiet_30s | 242.3 | 138.1 | 213.7 | 37.8 | 631.9 | 168.2 | 632.2 | 214.0 | 46535 | 12454 | 30.3 |
| after_forced_gc | 242.3 | 138.1 | 209.8 | 37.8 | 628.0 | 168.2 | 643.6 | 225.5 | 46535 | 12454 | 30.3 |

## Settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2122877 | main | `-m verstehen.desktop` | 232.5 | 235.3 | 239.9 | 239.9 | 240.0 | 240.3 | 242.0 | 242.0 | 242.3 | 242.2 | 242.3 | 242.3 | 242.3 | 242.3 |
| 2122929 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 |
| 2122930 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 |
| 2122932 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 |
| 2122977 | backend | `-m verstehen.desktop.server 71 69` | 132.4 | 132.7 | 137.7 | 137.7 | 138.3 | 138.3 | 138.5 | 138.5 | 139.2 | 139.2 | 138.1 | 138.1 | 138.1 | 138.1 |
| 2122986 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 133.9 | 174.4 | 192.4 | 186.8 | 192.8 | 190.3 | 323.6 | 203.3 | 209.7 | 206.7 | 221.7 | 213.9 | 213.7 | 209.8 |

## Latency

- startup_ms: 3379
- lesson_open_ms: 587.7
- scroll_max_frame_gap_ms: 33.4
- first_text_ms: 280.4
- stream_max_frame_gap_ms: 100
- pdf_open_ms: 833.7
- typing_median_ms: 11.55
- typing_max_ms: 37.2
