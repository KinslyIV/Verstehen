# qt · 2026-12-29T13:48:55+0100

## Headline

| metric | value |
| --- | --- |
| startup window ms | 820.0 |
| startup healthy ms | 2595.0 |
| startup navigated ms | 2675.0 |
| startup interactive ms | 3590.0 |
| idle PSS MB | 546.5 |
| peak PSS MB | 1208.7 |
| closed PSS MB | 868.8 |
| closed+10s PSS MB | 775.4 |
| closed+60s PSS MB | 775.6 |
| growth first→last cycle PSS MB | 35.3 |
| idle all-in PSS MB | 572.9 |
| peak all-in PSS MB | 1236.3 |
| closed all-in PSS MB | 896.5 |
| closed+10s all-in PSS MB | 803.1 |
| closed+60s all-in PSS MB | 803.2 |
| growth first→last cycle all-in PSS MB | 35.3 |
| idle private MB | 436.4 |
| peak private MB | 1090.4 |
| closed private MB | 754.5 |
| closed+10s private MB | 661.2 |
| closed+60s private MB | 661.3 |
| growth first→last cycle private MB | 41.4 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 327.1 |
| peak RSS−shared MB | 977.5 |
| closed RSS−shared MB | 642.7 |
| closed+10s RSS−shared MB | 549.5 |
| closed+60s RSS−shared MB | 549.6 |
| growth first→last cycle RSS−shared MB | 42.7 |
| idle cgroup MB | 360.6 |
| peak cgroup MB | 1058.8 |
| closed cgroup MB | 722.1 |
| closed+10s cgroup MB | 609.3 |
| closed+60s cgroup MB | 610.0 |
| growth first→last cycle cgroup MB | 43.9 |
| idle CPU % | 1.8 |
| app CPU s | 144.0 |
| input→paint p50 ms | 13.5 |
| input→paint p95 ms | 29.6 |
| demo_build median ms | 2487.7 |
| graph_open median ms | 315.3 |
| lesson_open median ms | 557.4 |
| pdf_open median ms | 550.7 |
| switch median ms | 145.3 |
| terminal_open median ms | 149.2 |
| terminal_print median ms | 151.8 |
| terminal_return median ms | 127.9 |
| ttft median ms | 920.6 |
| switch p95 ms | 228.1 |
| graph_pan_zoom frame gap p95 ms | 16.7 |
| graph_pan_zoom frame gap max ms | 116.7 |
| lesson_scroll frame gap p95 ms | 16.8 |
| lesson_scroll frame gap max ms | 166.7 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 250.1 |
| stream frame gap p95 ms | 66.7 |
| stream frame gap max ms | 683.4 |
| terminal_print frame gap p95 ms | 50.0 |
| terminal_print frame gap max ms | 66.7 |
| long tasks total ms | 15320.0 |
| JS heap after close MB | 27.2 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 60.0 | 546 | 554 | 436 | 0 | 573 | 327 | 364 | 1.1 | 11.3 | 2334 | 183 | 2 | 0.2 | 0 |
| lesson-open #0 | 4.0 | 757 | 757 | 644 | 0 | 783 | 535 | 576 | 6.8 | 93.7 | 91847 | 534 | 3 | 0.0 | 0 |
| lesson-scroll #0 | 3.7 | 692 | 772 | 579 | 0 | 719 | 468 | 515 | 4.2 | 65.8 | 88389 | 534 | 4 | 0.0 | 1 |
| stream #0 | 7.8 | 1042 | 1042 | 928 | 0 | 1068 | 817 | 881 | 11.2 | 62.2 | 93073 | 536 | 3 | 0.0 | 0 |
| switch #0 | 3.6 | 1038 | 1038 | 924 | 0 | 1064 | 813 | 878 | 5.0 | 143.8 | 129820 | 1766 | 2 | 0.0 | 0 |
| pdf #0 | 7.7 | 844 | 1102 | 726 | 0 | 871 | 615 | 685 | 8.1 | 30.8 | 94243 | 637 | 2 | 0.0 | 0 |
| graph #0 | 7.1 | 822 | 870 | 702 | 0 | 848 | 590 | 652 | 4.4 | 28.9 | 93816 | 556 | 2 | 0.0 | 0 |
| terminal #0 | 2.5 | 792 | 823 | 672 | 0 | 820 | 559 | 623 | 3.1 | 34.7 | 95704 | 709 | 2 | 0.0 | 0 |
| demo #0 | 6.3 | 829 | 829 | 709 | 0 | 857 | 596 | 674 | 4.7 | 51.5 | 102622 | 1099 | 8 | 0.1 | 0 |
| closed #0 | 0.4 | 838 | 838 | 717 | 0 | 865 | 604 | 683 | 0.5 | 56.7 | 106389 | 1224 | 8 | 1.4 | 1 |
| closed+10s #0 | 10.0 | 740 | 838 | 620 | 0 | 768 | 507 | 566 | 0.7 | 24.6 | 7555 | 293 | 2 | 0.2 | 0 |
| closed+60s #0 | 50.0 | 740 | 740 | 620 | 0 | 768 | 507 | 566 | 0.4 | 24.6 | 7555 | 293 | 2 | 0.1 | 0 |
| lesson-open #1 | 3.4 | 969 | 969 | 849 | 0 | 997 | 736 | 798 | 4.9 | 172.6 | 107557 | 596 | 2 | 0.0 | 0 |
| lesson-scroll #1 | 3.9 | 852 | 984 | 730 | 0 | 879 | 617 | 682 | 5.0 | 72.2 | 92380 | 603 | 4 | 0.0 | 0 |
| stream #1 | 7.9 | 1122 | 1122 | 1001 | 0 | 1150 | 888 | 966 | 10.6 | 240.9 | 95876 | 583 | 2 | 0.1 | 0 |
| switch #1 | 3.5 | 1132 | 1139 | 1011 | 0 | 1160 | 898 | 977 | 4.8 | 87.2 | 127841 | 1596 | 2 | 0.0 | 0 |
| pdf #1 | 7.4 | 891 | 1183 | 765 | 0 | 918 | 652 | 731 | 7.5 | 33.8 | 96596 | 685 | 2 | 0.0 | 0 |
| graph #1 | 6.9 | 869 | 897 | 749 | 0 | 897 | 636 | 701 | 3.8 | 31.4 | 96269 | 604 | 2 | 0.0 | 0 |
| terminal #1 | 2.2 | 833 | 873 | 712 | 0 | 861 | 599 | 666 | 2.8 | 35.2 | 97229 | 614 | 2 | 0.0 | 0 |
| demo #1 | 6.3 | 856 | 856 | 735 | 0 | 883 | 622 | 709 | 4.5 | 51.0 | 104080 | 1002 | 8 | 0.0 | 0 |
| closed #1 | 0.3 | 865 | 865 | 744 | 0 | 892 | 631 | 712 | 0.4 | 56.0 | 107866 | 1129 | 8 | 0.0 | 0 |
| closed+10s #1 | 10.0 | 771 | 865 | 651 | 0 | 799 | 538 | 599 | 0.8 | 26.2 | 7581 | 293 | 2 | 0.1 | 0 |
| closed+60s #1 | 50.0 | 764 | 771 | 650 | 0 | 791 | 537 | 598 | 0.4 | 26.2 | 7581 | 293 | 2 | 0.2 | 0 |
| lesson-open #2 | 3.4 | 996 | 996 | 882 | 0 | 1024 | 769 | 834 | 4.6 | 168.7 | 109315 | 598 | 2 | 0.1 | 0 |
| lesson-scroll #2 | 3.8 | 882 | 1014 | 767 | 0 | 909 | 655 | 719 | 4.2 | 72.5 | 94517 | 605 | 4 | 0.0 | 0 |
| stream #2 | 7.1 | 1096 | 1096 | 982 | 0 | 1124 | 869 | 949 | 9.7 | 211.6 | 98225 | 585 | 2 | 0.0 | 0 |
| switch #2 | 3.2 | 1158 | 1169 | 1043 | 0 | 1185 | 930 | 1011 | 4.5 | 49.2 | 110150 | 978 | 2 | 0.0 | 0 |
| pdf #2 | 7.3 | 899 | 1209 | 780 | 0 | 926 | 668 | 748 | 7.4 | 34.2 | 98628 | 687 | 2 | 0.0 | 0 |
| graph #2 | 6.9 | 877 | 904 | 763 | 0 | 904 | 650 | 718 | 3.5 | 38.2 | 99411 | 642 | 2 | 0.1 | 0 |
| terminal #2 | 2.4 | 838 | 879 | 724 | 0 | 866 | 611 | 679 | 3.1 | 33.4 | 98472 | 606 | 2 | 0.0 | 0 |
| demo #2 | 6.6 | 860 | 860 | 746 | 0 | 888 | 634 | 713 | 4.9 | 49.1 | 105342 | 996 | 8 | 0.0 | 0 |
| closed #2 | 0.4 | 869 | 869 | 754 | 0 | 897 | 643 | 722 | 0.5 | 54.0 | 109109 | 1121 | 8 | 0.0 | 0 |
| closed+10s #2 | 10.1 | 775 | 869 | 661 | 0 | 803 | 549 | 609 | 0.8 | 27.2 | 7581 | 293 | 2 | 0.2 | 0 |
| closed+60s #2 | 50.0 | 776 | 776 | 661 | 0 | 803 | 550 | 610 | 0.4 | 27.2 | 7581 | 293 | 2 | 0.1 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 | closed+60s #2 |
| --- | --- | --- | --- | --- |
| launcher | 26 (1) | 26 (1) | 26 (1) | 26 (1) |
| main | 378 (1) | 416 (1) | 412 (1) | 412 (1) |
| renderer | 126 (1) | 283 (1) | 310 (1) | 322 (1) |
| terminal | – | 1 (1) | 1 (1) | 1 (1) |
| zygote | 42 (3) | 42 (3) | 42 (3) | 42 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 109 | 18 | 53 | 154 |
| keydown → next paint | 252 | 13 | 23 | 60 |
| demo_build | 3 | 2488 | 2570 | 2570 |
| graph_open | 3 | 315 | 447 | 447 |
| lesson_open | 3 | 557 | 709 | 709 |
| pdf_open | 3 | 551 | 608 | 608 |
| switch | 54 | 143 | 228 | 292 |
| terminal_open | 3 | 149 | 358 | 358 |
| terminal_print | 3 | 152 | 186 | 186 |
| terminal_return | 3 | 128 | 222 | 222 |
| ttft | 3 | 921 | 936 | 936 |
| graph_pan_zoom frame gap | 695 | 17 | 17 | 117 |
| lesson_scroll frame gap | 604 | 17 | 17 | 167 |
| pdf_scroll frame gap | 486 | 17 | 33 | 250 |
| stream frame gap | 431 | 17 | 67 | 683 |
| terminal_print frame gap | 31 | 17 | 50 | 67 |
| long tasks | 139 | 71 | 397 | 699 |

## Renderers

- pid 1075179 (seccomp filter): http://127.0.0.1:36759/, http://127.0.0.1:36759/session/3d676b04b28a4adba55d2e998ce60ee3, http://127.0.0.1:36759/session/7c2fb89e07de4dda86049552bcfd7b07, http://127.0.0.1:36759/session/95a0d524704f45c4b860bef80ae73f9b
- pid 1076112 (seccomp filter): verstehen-demo:page
- pid 1077115 (seccomp filter): verstehen-demo:page
- pid 1078069 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.13, 'other_cores_mean': 0.1, 'cpu_pressure_percent': 0.3, 'load_max': 2.048828125}`

| fact | value |
| --- | --- |
| revision | `ee8c134453233d8cdc023e1bb94efa1c96f7a3b9` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 5149892, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5506180}` |
| load | `[1.32, 1.76, 1.34]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Charging', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.83 s; 0 survivors.


Sampler: 722 samples, 27.418 CPU s. Log errors: 0; page errors: 0.
