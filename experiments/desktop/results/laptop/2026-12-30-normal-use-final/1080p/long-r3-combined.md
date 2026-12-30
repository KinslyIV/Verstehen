# combined long round 3

Commit 94a7d2e0, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. Each peak is that column's own highest sample.

Slice pressure: {'before': {'slice_current_mb': 3012, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0, 'waited_s': 0}, 'after': {'slice_current_mb': 3068, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.14}. Load 0.6.

Connected screens: ['HDMI-A-1 (nvidia)', 'eDP-1 (amdgpu)']. EGL log: ["the screens' drivers are ['amdgpu', 'nvidia']"].

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | ram settled | total peak | gpu peak | ram peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 245.7 | 105.4 | 106.1 | 38.3 | 495.5 | 162.5 | 658.0 | 498.3 | 164.5 | 662.8 | 108.6 | 1651 | 1230 | 8.1 |
| checkpoint_0 | 247.8 | 105.8 | 144.9 | 38.3 | 536.9 | 165.7 | 702.6 | 599.7 | 176.6 | 776.3 | 207.4 | 13331 | 12585 | 20.0 |
| block_1_replies_side_chat | 251.0 | 110.8 | 171.4 | 38.4 | 571.5 | 153.7 | 725.3 | 664.6 | 297.9 | 962.6 | 264.1 | 20182 | 18102 | 28.5 |
| checkpoint_1 | 251.0 | 110.8 | 157.7 | 38.4 | 557.8 | 173.8 | 731.6 | 598.0 | 183.9 | 777.8 | 197.5 | 13781 | 12591 | 24.7 |
| block_2_second_lesson_note | 251.1 | 111.5 | 170.0 | 38.4 | 571.0 | 179.0 | 750.0 | 655.2 | 280.7 | 925.9 | 253.9 | 15582 | 14254 | 27.7 |
| checkpoint_2 | 251.1 | 111.6 | 162.2 | 38.4 | 563.2 | 181.8 | 745.0 | 600.5 | 190.2 | 786.3 | 199.2 | 15158 | 12591 | 26.8 |
| block_3_pdf | 252.7 | 111.6 | 300.7 | 38.4 | 703.4 | 247.7 | 951.2 | 715.8 | 253.9 | 969.7 | 306.7 | 21809 | 18380 | 31.4 |
| checkpoint_3 | 252.7 | 111.6 | 172.9 | 38.4 | 575.6 | 231.9 | 807.5 | 683.8 | 262.2 | 944.1 | 280.8 | 15217 | 12591 | 27.5 |
| block_4_third_lesson | 252.8 | 111.9 | 183.2 | 38.4 | 586.3 | 178.7 | 764.9 | 685.0 | 259.3 | 932.1 | 281.6 | 18243 | 16837 | 30.4 |
| checkpoint_4 | 252.8 | 111.9 | 174.6 | 38.4 | 577.7 | 171.8 | 749.5 | 614.6 | 191.9 | 798.4 | 211.2 | 15221 | 12591 | 28.7 |
| block_5_return | 252.8 | 111.3 | 186.9 | 38.4 | 589.3 | 161.5 | 750.8 | 685.1 | 191.0 | 876.1 | 281.6 | 21292 | 18614 | 31.5 |
| checkpoint_5 | 252.8 | 111.3 | 176.5 | 38.4 | 578.9 | 173.5 | 752.5 | 613.5 | 185.6 | 796.3 | 210.8 | 15221 | 12591 | 28.9 |
| final_quiet_30s | 252.8 | 111.3 | 176.3 | 38.4 | 578.7 | 149.2 | 727.9 | 579.0 | 173.5 | 752.5 | 176.5 | 15221 | 12591 | 28.9 |
| after_forced_gc | 252.8 | 111.3 | 173.7 | 38.4 | 576.1 | 149.2 | 725.3 | 578.7 | 149.2 | 727.9 | 176.3 | 15221 | 12591 | 28.9 |

## Settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2327200 | main | `-m verstehen.desktop` | 245.7 | 247.8 | 251.0 | 251.0 | 251.1 | 251.1 | 252.7 | 252.7 | 252.8 | 252.8 | 252.8 | 252.8 | 252.8 | 252.8 |
| 2327237 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 20.1 | 20.1 | 20.1 | 20.1 | 20.1 | 20.1 | 20.1 | 20.1 | 20.1 | 20.1 | 20.1 | 20.1 | 20.1 | 20.1 |
| 2327238 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 | 14.5 |
| 2327240 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 | 3.7 |
| 2327263 | backend | `-m verstehen.desktop.server 67 65` | 105.4 | 105.8 | 110.8 | 110.8 | 111.5 | 111.6 | 111.6 | 111.6 | 111.9 | 111.9 | 111.3 | 111.3 | 111.3 | 111.3 |
| 2327272 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 106.1 | 144.9 | 171.4 | 157.7 | 170.0 | 162.2 | 300.7 | 172.9 | 183.2 | 174.6 | 186.9 | 176.5 | 176.3 | 173.7 |

## GPU memory, settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2327200 | main | | 162.5 | 165.7 | 153.7 | 173.8 | 179.0 | 181.8 | 247.7 | 231.9 | 178.7 | 171.8 | 161.5 | 173.5 | 149.2 | 149.2 |

## Latency

- startup_ms: 3757
- lesson_open_ms: 509.2
- scroll_max_frame_gap_ms: 33.4
- first_text_ms: 242.6
- stream_max_frame_gap_ms: 83.3
- pdf_open_ms: 798.2
- typing_median_ms: 10.75
- typing_max_ms: 50.6
