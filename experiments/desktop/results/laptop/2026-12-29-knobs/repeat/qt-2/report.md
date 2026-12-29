# qt · 2026-12-29T15:28:42+0100

## Headline

| metric | value |
| --- | --- |
| startup window ms | 826.0 |
| startup healthy ms | 2671.0 |
| startup navigated ms | 2755.0 |
| startup interactive ms | 3669.0 |
| idle PSS MB | 546.1 |
| peak PSS MB | 1187.6 |
| closed PSS MB | 864.6 |
| closed+10s PSS MB | 767.8 |
| closed+60s PSS MB | 767.5 |
| growth first→last cycle PSS MB | 32.2 |
| idle all-in PSS MB | 572.2 |
| peak all-in PSS MB | 1215.0 |
| closed all-in PSS MB | 892.0 |
| closed+10s all-in PSS MB | 795.2 |
| closed+60s all-in PSS MB | 794.9 |
| growth first→last cycle all-in PSS MB | 32.2 |
| idle private MB | 436.5 |
| peak private MB | 1062.8 |
| closed private MB | 744.6 |
| closed+10s private MB | 647.9 |
| closed+60s private MB | 647.7 |
| growth first→last cycle private MB | 32.1 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 326.9 |
| peak RSS−shared MB | 949.5 |
| closed RSS−shared MB | 631.4 |
| closed+10s RSS−shared MB | 534.7 |
| closed+60s RSS−shared MB | 534.4 |
| growth first→last cycle RSS−shared MB | 32.1 |
| idle cgroup MB | 365.1 |
| peak cgroup MB | 1031.5 |
| closed cgroup MB | 714.8 |
| closed+10s cgroup MB | 599.0 |
| closed+60s cgroup MB | 598.2 |
| growth first→last cycle cgroup MB | 33.8 |
| idle CPU % | 4.1 |
| app CPU s | 100.3 |
| input→paint p50 ms | 13.9 |
| input→paint p95 ms | 31.6 |
| demo_build median ms | 2338.9 |
| graph_open median ms | 343.6 |
| lesson_open median ms | 628.1 |
| pdf_open median ms | 570.8 |
| switch median ms | 146.1 |
| terminal_open median ms | 222.3 |
| terminal_print median ms | 177.8 |
| terminal_return median ms | 124.7 |
| ttft median ms | 922.3 |
| switch p95 ms | 250.0 |
| graph_pan_zoom frame gap p95 ms | 16.7 |
| graph_pan_zoom frame gap max ms | 116.6 |
| lesson_scroll frame gap p95 ms | 16.8 |
| lesson_scroll frame gap max ms | 150.0 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 216.7 |
| stream frame gap p95 ms | 66.7 |
| stream frame gap max ms | 716.7 |
| terminal_print frame gap p95 ms | 50.0 |
| terminal_print frame gap max ms | 66.7 |
| long tasks total ms | 9886.0 |
| JS heap after close MB | 26.2 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 20.0 | 546 | 554 | 437 | 0 | 572 | 327 | 365 | 0.8 | 11.1 | 2235 | 177 | 2 | 0.1 | 0 |
| lesson-open #0 | 3.8 | 763 | 763 | 651 | 0 | 789 | 541 | 586 | 6.2 | 93.4 | 91553 | 528 | 3 | 0.0 | 0 |
| lesson-scroll #0 | 3.8 | 692 | 785 | 578 | 0 | 718 | 467 | 516 | 4.4 | 65.7 | 88281 | 528 | 4 | 0.0 | 0 |
| stream #0 | 7.9 | 1036 | 1036 | 923 | 0 | 1062 | 811 | 876 | 11.0 | 229.8 | 92985 | 530 | 3 | 0.0 | 0 |
| switch #0 | 3.4 | 1030 | 1041 | 916 | 0 | 1056 | 805 | 869 | 5.2 | 115.1 | 129224 | 1758 | 2 | 0.0 | 0 |
| pdf #0 | 7.9 | 833 | 1089 | 715 | 0 | 859 | 603 | 672 | 8.5 | 30.9 | 94270 | 631 | 2 | 0.0 | 0 |
| graph #0 | 7.1 | 819 | 854 | 700 | 0 | 845 | 587 | 652 | 4.4 | 28.9 | 93756 | 550 | 2 | 0.0 | 0 |
| terminal #0 | 2.4 | 793 | 824 | 673 | 0 | 820 | 560 | 626 | 3.1 | 39.3 | 99190 | 849 | 2 | 0.0 | 1 |
| demo #0 | 6.2 | 829 | 829 | 709 | 0 | 857 | 596 | 682 | 4.6 | 55.8 | 106092 | 1237 | 8 | 0.0 | 0 |
| closed #0 | 0.3 | 838 | 838 | 718 | 0 | 865 | 605 | 686 | 0.4 | 61.0 | 109875 | 1364 | 8 | n/a | n/a |
| closed+10s #0 | 10.0 | 736 | 838 | 616 | 0 | 763 | 503 | 565 | 0.7 | 24.5 | 7456 | 287 | 2 | 0.1 | 0 |
| closed+60s #0 | 50.0 | 735 | 736 | 616 | 0 | 763 | 502 | 564 | 0.4 | 24.6 | 7456 | 287 | 2 | 0.2 | 0 |
| lesson-open #1 | 3.3 | 963 | 963 | 843 | 0 | 990 | 730 | 796 | 4.9 | 172.3 | 107472 | 590 | 2 | 0.0 | 0 |
| lesson-scroll #1 | 3.8 | 840 | 977 | 719 | 0 | 867 | 605 | 672 | 4.6 | 71.0 | 92257 | 597 | 4 | 0.0 | 0 |
| stream #1 | 7.8 | 1110 | 1110 | 989 | 0 | 1137 | 876 | 957 | 10.7 | 231.6 | 95932 | 577 | 2 | 0.0 | 0 |
| switch #1 | 3.7 | 1135 | 1146 | 1014 | 0 | 1163 | 901 | 983 | 5.1 | 77.3 | 123594 | 1466 | 2 | 0.0 | 0 |
| pdf #1 | 7.4 | 888 | 1188 | 763 | 0 | 915 | 650 | 732 | 7.6 | 33.5 | 96498 | 679 | 2 | 0.0 | 0 |
| graph #1 | 7.0 | 866 | 893 | 746 | 0 | 893 | 633 | 701 | 3.9 | 31.2 | 96166 | 598 | 2 | 0.2 | 0 |
| terminal #1 | 2.3 | 827 | 869 | 707 | 0 | 854 | 594 | 663 | 2.9 | 36.1 | 97801 | 705 | 2 | 0.0 | 0 |
| demo #1 | 6.4 | 856 | 856 | 736 | 0 | 883 | 623 | 706 | 4.6 | 52.1 | 104671 | 1095 | 8 | 0.0 | 0 |
| closed #1 | 0.4 | 865 | 865 | 745 | 0 | 892 | 631 | 715 | 0.4 | 57.1 | 108438 | 1220 | 8 | n/a | n/a |
| closed+10s #1 | 10.1 | 768 | 865 | 648 | 0 | 795 | 535 | 599 | 0.6 | 26.1 | 7485 | 287 | 2 | 0.1 | 0 |
| closed+60s #1 | 50.0 | 768 | 768 | 648 | 0 | 795 | 534 | 598 | 0.4 | 26.2 | 7485 | 287 | 2 | 0.2 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 |
| --- | --- | --- | --- |
| launcher | 26 (1) | 26 (1) | 26 (1) |
| main | 379 (1) | 415 (1) | 418 (1) |
| renderer | 125 (1) | 278 (1) | 308 (1) |
| terminal | – | 1 (1) | 1 (1) |
| zygote | 42 (3) | 42 (3) | 42 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 73 | 18 | 55 | 94 |
| keydown → next paint | 168 | 13 | 22 | 72 |
| demo_build | 2 | 2299 | 2379 | 2379 |
| graph_open | 2 | 234 | 453 | 453 |
| lesson_open | 2 | 491 | 766 | 766 |
| pdf_open | 2 | 553 | 589 | 589 |
| switch | 36 | 144 | 250 | 332 |
| terminal_open | 2 | 104 | 341 | 341 |
| terminal_print | 2 | 160 | 196 | 196 |
| terminal_return | 2 | 105 | 144 | 144 |
| ttft | 2 | 885 | 960 | 960 |
| graph_pan_zoom frame gap | 469 | 17 | 17 | 117 |
| lesson_scroll frame gap | 404 | 17 | 17 | 150 |
| pdf_scroll frame gap | 326 | 17 | 33 | 217 |
| stream frame gap | 283 | 17 | 67 | 717 |
| terminal_print frame gap | 21 | 17 | 50 | 67 |
| long tasks | 84 | 69 | 410 | 717 |

## Renderers

- pid 1141137 (seccomp filter): http://127.0.0.1:36445/, http://127.0.0.1:36445/session/86b701b1842a48f6a69af301e0d6a14c, http://127.0.0.1:36445/session/994c921bedc14a55869fa8791f751abe
- pid 1141701 (seccomp filter): verstehen-demo:page
- pid 1142671 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.2, 'other_cores_mean': 0.1, 'cpu_pressure_percent': 0.3, 'load_max': 1.6884765625}`

| fact | value |
| --- | --- |
| revision | `4e8143aaa71b809ed41381935d4641ecfc0c40da` |
| dirty | `False` |
| python | `3.14.10` |
| engine | `Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) QtWebEngine/6.140.0 Chrome/140.0.0.0 Safari/537.36` |
| compositor | `wayland` |
| gpu_renderer | `ANGLE (AMD, AMD Radeon Graphics (radeonsi renoir ACO DRM 3.64 7.3.11-arch1-2), OpenGL ES 3.2 Mesa 26.3.3-arch1.1)` |
| gpu_accelerated | `True` |
| width | `1920` |
| height | `1080` |
| scale | `1` |
| cpus | `12` |
| kernel | `7.3.11-arch1-2` |
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 4775432, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5146504}` |
| load | `[1.42, 1.59, 1.34]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Full', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.83 s; 0 survivors.


Sampler: 452 samples, 15.888 CPU s. Log errors: 0; page errors: 0.
