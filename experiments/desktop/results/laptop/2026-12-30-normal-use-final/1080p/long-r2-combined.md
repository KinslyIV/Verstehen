# combined long round 2

Commit 94a7d2e0, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3366, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0, 'waited_s': 0}, 'after': {'slice_current_mb': 3422, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.14}. Load 0.7.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: ["the screens' drivers are ['amdgpu', 'nvidia']"].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 245.4 | 105.8 | 105.7 | 37.9 | 494.8 | 154.8 | 649.6 | 497.4 | 158.8 | 656.3 | 108.1 | 1651 | 1230 | 8.1 |
| checkpoint_0 | 247.0 | 106.3 | 147.5 | 37.9 | 538.7 | 165.7 | 704.5 | 604.0 | 179.5 | 783.4 | 212.4 | 24744 | 12585 | 21.3 |
| block_1_replies_side_chat | 249.9 | 110.9 | 170.1 | 37.9 | 568.7 | 155.7 | 724.4 | 670.1 | 276.8 | 946.9 | 271.1 | 20182 | 18102 | 28.6 |
| checkpoint_1 | 249.9 | 110.9 | 164.4 | 37.9 | 563.1 | 171.0 | 734.0 | 604.9 | 187.0 | 788.4 | 205.9 | 29584 | 12591 | 26.3 |
| block_2_second_lesson_note | 250.0 | 111.7 | 177.9 | 37.9 | 577.5 | 179.0 | 756.5 | 667.3 | 275.0 | 931.5 | 267.4 | 31387 | 14254 | 29.7 |
| checkpoint_2 | 250.0 | 111.7 | 171.2 | 37.9 | 570.8 | 183.0 | 753.8 | 619.3 | 191.0 | 807.1 | 219.4 | 30964 | 12591 | 28.4 |
| block_3_pdf | 250.9 | 111.8 | 306.6 | 37.9 | 707.2 | 247.8 | 955.0 | 711.5 | 252.0 | 963.5 | 308.6 | 37615 | 18380 | 33.3 |
| checkpoint_3 | 251.0 | 111.8 | 182.2 | 37.9 | 582.8 | 230.8 | 813.6 | 702.8 | 259.2 | 955.0 | 301.9 | 31148 | 12591 | 29.2 |
| block_4_third_lesson | 251.5 | 112.0 | 196.2 | 37.9 | 597.5 | 183.3 | 780.8 | 738.6 | 264.6 | 956.3 | 336.9 | 35323 | 16837 | 32.8 |
| checkpoint_4 | 251.5 | 112.0 | 187.4 | 37.9 | 588.7 | 177.9 | 766.5 | 634.6 | 190.0 | 820.5 | 233.0 | 32301 | 12591 | 30.7 |
| block_5_return | 251.5 | 111.3 | 199.4 | 37.9 | 600.1 | 151.2 | 751.3 | 716.8 | 187.9 | 902.3 | 314.9 | 38372 | 18614 | 33.5 |
| checkpoint_5 | 251.5 | 111.4 | 187.5 | 37.9 | 588.3 | 167.8 | 756.1 | 631.5 | 183.9 | 813.3 | 230.5 | 32301 | 12591 | 30.9 |
| final_quiet_30s | 251.5 | 111.4 | 187.6 | 37.9 | 588.4 | 149.2 | 737.6 | 588.7 | 170.7 | 759.4 | 187.6 | 32301 | 12591 | 31.0 |
| after_forced_gc | 251.5 | 111.4 | 174.3 | 37.9 | 575.0 | 149.2 | 724.2 | 588.4 | 149.2 | 737.6 | 187.6 | 15221 | 12591 | 29.0 |

## Settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2306447 | main | `-m verstehen.desktop` | 245.4 | 247.0 | 249.9 | 249.9 | 250.0 | 250.0 | 250.9 | 251.0 | 251.5 | 251.5 | 251.5 | 251.5 | 251.5 | 251.5 |
| 2306484 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 | 20.0 |
| 2306485 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.3 | 14.3 | 14.3 | 14.3 | 14.3 | 14.3 | 14.3 | 14.3 | 14.3 | 14.3 | 14.3 | 14.3 | 14.3 | 14.3 |
| 2306487 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 |
| 2306511 | backend | `-m verstehen.desktop.server 77 74` | 105.8 | 106.3 | 110.9 | 110.9 | 111.7 | 111.7 | 111.8 | 111.8 | 112.0 | 112.0 | 111.3 | 111.4 | 111.4 | 111.4 |
| 2306517 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 105.7 | 147.5 | 170.1 | 164.4 | 177.9 | 171.2 | 306.6 | 182.2 | 196.2 | 187.4 | 199.4 | 187.5 | 187.6 | 174.3 |

## GPU memory, settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2306447 | main | | 154.8 | 165.7 | 155.7 | 171.0 | 179.0 | 183.0 | 247.8 | 230.8 | 183.3 | 177.9 | 151.2 | 167.8 | 149.2 | 149.2 |

## Latency

- startup_ms: 3249
- lesson_open_ms: 464.3
- scroll_max_frame_gap_ms: 33.4
- first_text_ms: 229.9
- stream_max_frame_gap_ms: 83.3
- pdf_open_ms: 798.9
- typing_median_ms: 10.8
- typing_max_ms: 32
