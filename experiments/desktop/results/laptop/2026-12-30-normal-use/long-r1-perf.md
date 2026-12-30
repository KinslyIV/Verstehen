# perf long round 1

Commit cc96913a, screen 1920x1080 at 1, window 1920x1080. PSS + SwapPss in MB; GPU memory (DRM fdinfo) is separate from the total.

Slice pressure: {'before': {'slice_current_mb': 3531, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'after': {'slice_current_mb': 2923, 'slice_some_avg10': 0.0, 'system_some_avg10': 0.0}, 'worst_avg10': 0.14}. Load 2.8.

| stage | window settled | server settled | renderer settled | helpers settled | total settled | gpu settled | total peak | renderer peak | nodes | attached nodes | JS heap |
|---|---|---|---|---|---|---|---|---|---|---|---|
| idle | 230.1 | 105.7 | 101.4 | 37.7 | 475.0 | 164.5 | 477.8 | 104.0 | 1651 | 1230 | 8.0 |
| checkpoint_0 | 232.4 | 106.2 | 148.2 | 37.7 | 524.5 | 191.8 | 582.7 | 206.0 | 24449 | 12465 | 19.7 |
| block_1_replies_side_chat | 236.0 | 111.1 | 169.5 | 37.7 | 554.4 | 197.7 | 633.1 | 248.0 | 19149 | 17914 | 26.5 |
| checkpoint_1 | 236.1 | 110.9 | 163.6 | 37.7 | 548.3 | 234.0 | 584.6 | 199.4 | 29283 | 12471 | 24.8 |
| block_2_second_lesson_note | 235.1 | 111.6 | 171.4 | 37.7 | 555.9 | 228.3 | 666.9 | 282.4 | 15457 | 14130 | 26.0 |
| checkpoint_2 | 235.1 | 111.6 | 169.4 | 37.7 | 553.9 | 240.1 | 590.8 | 206.1 | 26757 | 12471 | 26.2 |
| block_3_pdf | 236.7 | 111.6 | 309.8 | 37.6 | 695.8 | 271.7 | 708.1 | 311.8 | 33344 | 18196 | 31.0 |
| checkpoint_3 | 236.8 | 111.7 | 188.6 | 37.6 | 574.7 | 303.7 | 677.3 | 291.0 | 41421 | 12471 | 28.5 |
| block_4_third_lesson | 236.9 | 112.1 | 188.9 | 37.6 | 575.5 | 216.0 | 723.7 | 337.0 | 18088 | 16683 | 28.7 |
| checkpoint_4 | 236.9 | 112.1 | 186.2 | 37.6 | 572.8 | 224.0 | 609.6 | 222.7 | 29387 | 12471 | 28.1 |
| block_5_return | 236.9 | 111.2 | 202.2 | 37.6 | 588.0 | 219.4 | 682.0 | 295.3 | 46607 | 18404 | 32.1 |
| checkpoint_5 | 236.9 | 111.3 | 195.5 | 37.6 | 581.3 | 205.7 | 617.8 | 231.6 | 46559 | 12471 | 30.0 |
| final_quiet_30s | 236.9 | 111.3 | 195.6 | 37.6 | 581.5 | 169.8 | 581.7 | 195.6 | 46559 | 12471 | 30.1 |
| after_forced_gc | 236.9 | 111.3 | 191.7 | 37.6 | 577.6 | 169.8 | 581.5 | 195.6 | 46559 | 12471 | 30.1 |

## Settled, per process

| pid | class | command | idle | checkpoint_0 | block_1_replies_side_chat | checkpoint_1 | block_2_second_lesson_note | checkpoint_2 | block_3_pdf | checkpoint_3 | block_4_third_lesson | checkpoint_4 | block_5_return | checkpoint_5 | final_quiet_30s | after_forced_gc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2126751 | main | `-m verstehen.desktop` | 230.1 | 232.4 | 236.0 | 236.1 | 235.1 | 235.1 | 236.7 | 236.8 | 236.9 | 236.9 | 236.9 | 236.9 | 236.9 | 236.9 |
| 2126789 | zygote | `--type=zygote --no-zygote-sandbox --allow-sandbox-debugging ` | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.9 | 19.8 | 19.8 | 19.8 | 19.8 | 19.8 | 19.8 | 19.8 | 19.8 |
| 2126790 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 | 14.2 |
| 2126792 | zygote | `--type=zygote --allow-sandbox-debugging --application-name=V` | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 | 3.6 |
| 2126814 | backend | `-m verstehen.desktop.server 76 74` | 105.7 | 106.2 | 111.1 | 110.9 | 111.6 | 111.6 | 111.6 | 111.7 | 112.1 | 112.1 | 111.2 | 111.3 | 111.3 | 111.3 |
| 2126826 | renderer | `--type=renderer --webengine-schemes=verstehen-demo:N;qrc:lV ` | 101.4 | 148.2 | 169.5 | 163.6 | 171.4 | 169.4 | 309.8 | 188.6 | 188.9 | 186.2 | 202.2 | 195.5 | 195.6 | 191.7 |

## Latency

- startup_ms: 3301
- lesson_open_ms: 546.9
- scroll_max_frame_gap_ms: 66.6
- first_text_ms: 331.6
- stream_max_frame_gap_ms: 116.6
- pdf_open_ms: 850.6
- typing_median_ms: 11.850000000000001
- typing_max_ms: 37.5
