# dev long round 3

Commit e35fcf90, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3036, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0, 'waited_s': 0}, 'after': {'slice_current_mb': 3008, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.0}. Load 1.3.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: [].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 246.1 | 132.3 | 124.1 | 37.7 | 540.2 | 160.4 | 700.7 | 543.8 | 164.5 | 708.3 | 127.7 | 1645 | 1222 | 10.4 |
| checkpoint_0 | 249.5 | 132.6 | 164.9 | 37.7 | 584.8 | 214.7 | 799.4 | 645.9 | 255.8 | 901.7 | 226.0 | 24441 | 12454 | 22.1 |
| block_1_replies_side_chat | 254.8 | 137.4 | 181.1 | 37.7 | 611.0 | 198.9 | 809.9 | 702.0 | 275.0 | 932.7 | 272.1 | 19125 | 17889 | 27.3 |
| checkpoint_1 | 254.8 | 137.4 | 176.0 | 37.7 | 605.9 | 232.6 | 838.4 | 633.7 | 256.8 | 887.0 | 203.6 | 29267 | 12454 | 25.3 |
| block_2_second_lesson_note | 255.0 | 138.1 | 183.6 | 37.7 | 614.5 | 225.2 | 839.6 | 725.8 | 268.5 | 946.5 | 295.0 | 16000 | 14105 | 27.2 |
| checkpoint_2 | 255.0 | 138.1 | 189.0 | 37.7 | 619.9 | 240.3 | 860.2 | 641.2 | 264.1 | 901.7 | 210.3 | 27440 | 12454 | 27.1 |
| block_3_pdf | 256.7 | 138.3 | 324.0 | 37.7 | 756.7 | 268.8 | 1025.5 | 763.1 | 324.4 | 1045.3 | 329.2 | 34019 | 18171 | 31.7 |
| checkpoint_3 | 256.7 | 138.3 | 205.2 | 37.7 | 637.9 | 307.2 | 945.2 | 736.1 | 329.6 | 1064.6 | 303.2 | 42104 | 12454 | 28.6 |
| block_4_third_lesson | 256.8 | 139.2 | 217.3 | 37.5 | 650.7 | 211.5 | 862.2 | 792.8 | 339.8 | 1038.7 | 359.4 | 31762 | 16658 | 30.9 |
| checkpoint_4 | 256.7 | 139.2 | 214.9 | 37.5 | 648.2 | 201.7 | 849.9 | 681.9 | 259.1 | 936.1 | 248.2 | 43061 | 12454 | 30.3 |
| block_5_return | 256.7 | 137.7 | 229.0 | 37.5 | 660.9 | 216.9 | 877.7 | 762.6 | 248.0 | 994.7 | 328.7 | 60281 | 18387 | 33.5 |
| checkpoint_5 | 257.0 | 137.8 | 222.1 | 37.5 | 654.3 | 203.7 | 858.0 | 691.0 | 228.0 | 907.4 | 258.8 | 60233 | 12454 | 31.6 |
| final_quiet_30s | 256.9 | 137.7 | 221.8 | 37.4 | 653.9 | 166.2 | 820.0 | 654.4 | 203.7 | 858.0 | 222.2 | 60233 | 12454 | 31.7 |
| after_forced_gc | 256.9 | 137.7 | 204.9 | 37.4 | 636.9 | 166.2 | 803.1 | 653.9 | 166.2 | 820.0 | 221.8 | 46535 | 12454 | 30.3 |

## Settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2320542 | main | `-m verstehen.desktop` | 246.1 | 249.5 | 254.8 | 254.8 | 255.0 | 255.0 | 256.7 | 256.7 | 256.8 | 256.7 | 256.7 | 257.0 | 256.9 | 256.9 |
| 2320578 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.8 | 19.8 | 19.8 | 19.8 | 19.7 | 19.7 |
| 2320579 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.1 | 14.1 | 14.1 | 14.1 | 14.0 | 14.0 |
| 2320581 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 |
| 2320608 | backend | `-m verstehen.desktop.server 71 69` | 132.3 | 132.6 | 137.4 | 137.4 | 138.1 | 138.1 | 138.3 | 138.3 | 139.2 | 139.2 | 137.7 | 137.8 | 137.7 | 137.7 |
| 2320619 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 124.1 | 164.9 | 181.1 | 176.0 | 183.6 | 189.0 | 324.0 | 205.2 | 217.3 | 214.9 | 229.0 | 222.1 | 221.8 | 204.9 |

## GPU memory, settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2320542 | main | | 160.4 | 214.7 | 198.9 | 232.6 | 225.2 | 240.3 | 268.8 | 307.2 | 211.5 | 201.7 | 216.9 | 203.7 | 166.2 | 166.2 |

## Latency

- startup_ms: 3812
- lesson_open_ms: 564.9
- scroll_max_frame_gap_ms: 33.4
- first_text_ms: 229.4
- stream_max_frame_gap_ms: 133.3
- pdf_open_ms: 761.1
- typing_median_ms: 10.8
- typing_max_ms: 33.6
