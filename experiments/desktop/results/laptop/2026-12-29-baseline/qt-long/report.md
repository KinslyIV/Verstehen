# qt · 2026-12-29T14:19:25+0100

## Headline

| metric | value |
| --- | --- |
| startup window ms | 812.0 |
| startup healthy ms | 2578.0 |
| startup navigated ms | 2655.0 |
| startup interactive ms | 3613.0 |
| idle PSS MB | 545.4 |
| peak PSS MB | 1217.0 |
| closed PSS MB | 869.3 |
| closed+10s PSS MB | 779.5 |
| closed+60s PSS MB | 779.2 |
| growth first→last cycle PSS MB | 40.2 |
| idle all-in PSS MB | 571.9 |
| peak all-in PSS MB | 1244.6 |
| closed all-in PSS MB | 896.9 |
| closed+10s all-in PSS MB | 807.1 |
| closed+60s all-in PSS MB | 806.9 |
| growth first→last cycle all-in PSS MB | 40.2 |
| idle private MB | 435.4 |
| peak private MB | 1092.4 |
| closed private MB | 748.6 |
| closed+10s private MB | 659.0 |
| closed+60s private MB | 658.7 |
| growth first→last cycle private MB | 40.1 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 326.1 |
| peak RSS−shared MB | 979.6 |
| closed RSS−shared MB | 636.8 |
| closed+10s RSS−shared MB | 547.2 |
| closed+60s RSS−shared MB | 546.9 |
| growth first→last cycle RSS−shared MB | 41.1 |
| idle cgroup MB | 365.6 |
| peak cgroup MB | 1070.4 |
| closed cgroup MB | 726.1 |
| closed+10s cgroup MB | 617.3 |
| closed+60s cgroup MB | 617.1 |
| growth first→last cycle cgroup MB | 42.2 |
| idle CPU % | 1.6 |
| app CPU s | 142.3 |
| input→paint p50 ms | 14.4 |
| input→paint p95 ms | 30.0 |
| demo_build median ms | 2434.0 |
| graph_open median ms | 332.3 |
| lesson_open median ms | 643.7 |
| pdf_open median ms | 556.3 |
| switch median ms | 149.2 |
| terminal_open median ms | 129.7 |
| terminal_print median ms | 159.1 |
| terminal_return median ms | 105.4 |
| ttft median ms | 919.6 |
| switch p95 ms | 239.6 |
| graph_pan_zoom frame gap p95 ms | 16.8 |
| graph_pan_zoom frame gap max ms | 116.7 |
| lesson_scroll frame gap p95 ms | 16.8 |
| lesson_scroll frame gap max ms | 166.7 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 216.7 |
| stream frame gap p95 ms | 83.3 |
| stream frame gap max ms | 749.9 |
| terminal_print frame gap p95 ms | 50.0 |
| terminal_print frame gap max ms | 66.6 |
| long tasks total ms | 14892.0 |
| JS heap after close MB | 27.2 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 60.0 | 544 | 553 | 434 | 0 | 571 | 325 | 369 | 1.0 | 11.3 | 2334 | 183 | 2 | 0.4 | 0 |
| lesson-open #0 | 3.9 | 766 | 766 | 653 | 0 | 793 | 544 | 591 | 6.3 | 90.7 | 91343 | 534 | 3 | 0.4 | 1 |
| lesson-scroll #0 | 3.7 | 701 | 785 | 587 | 0 | 727 | 476 | 528 | 4.3 | 65.8 | 88386 | 534 | 4 | 0.2 | 0 |
| stream #0 | 7.2 | 1016 | 1016 | 902 | 0 | 1042 | 791 | 859 | 10.1 | 222.2 | 93074 | 536 | 3 | 0.2 | 0 |
| switch #0 | 3.6 | 1019 | 1030 | 905 | 0 | 1046 | 794 | 863 | 4.9 | 95.0 | 128605 | 1666 | 2 | 0.2 | 0 |
| pdf #0 | 7.7 | 836 | 1071 | 717 | 0 | 862 | 606 | 679 | 7.9 | 30.8 | 94366 | 637 | 2 | 0.3 | 1 |
| graph #0 | 7.2 | 823 | 854 | 703 | 0 | 850 | 591 | 660 | 4.4 | 28.9 | 93855 | 556 | 2 | 0.7 | 1 |
| terminal #0 | 2.7 | 793 | 825 | 673 | 0 | 821 | 560 | 633 | 3.2 | 39.9 | 99431 | 855 | 2 | 0.4 | 1 |
| demo #0 | 6.3 | 833 | 833 | 712 | 0 | 861 | 600 | 690 | 4.4 | 56.5 | 106349 | 1245 | 8 | 0.3 | 0 |
| closed #0 | 0.4 | 842 | 842 | 721 | 0 | 869 | 608 | 697 | 0.5 | 61.7 | 110116 | 1370 | 8 | n/a | n/a |
| closed+10s #0 | 10.1 | 739 | 842 | 618 | 0 | 766 | 506 | 575 | 0.7 | 24.6 | 7555 | 293 | 2 | 0.2 | 0 |
| closed+60s #0 | 50.0 | 739 | 739 | 619 | 0 | 767 | 506 | 575 | 0.4 | 24.6 | 7555 | 293 | 2 | 0.5 | 0 |
| lesson-open #1 | 3.5 | 964 | 964 | 844 | 0 | 992 | 731 | 803 | 4.8 | 172.3 | 107569 | 596 | 2 | 0.6 | 0 |
| lesson-scroll #1 | 3.9 | 844 | 979 | 722 | 0 | 872 | 610 | 683 | 4.7 | 71.7 | 92347 | 603 | 4 | 0.3 | 0 |
| stream #1 | 7.0 | 1090 | 1090 | 969 | 0 | 1118 | 856 | 944 | 9.5 | 231.3 | 95951 | 583 | 2 | 0.3 | 0 |
| switch #1 | 3.6 | 1117 | 1122 | 996 | 0 | 1145 | 883 | 972 | 4.5 | 77.2 | 123617 | 1472 | 2 | 0.1 | 0 |
| pdf #1 | 6.9 | 885 | 1170 | 759 | 0 | 912 | 646 | 735 | 6.5 | 32.9 | 96221 | 685 | 2 | 0.5 | 1 |
| graph #1 | 6.8 | 867 | 891 | 746 | 0 | 894 | 633 | 708 | 3.8 | 31.3 | 96272 | 604 | 2 | 0.2 | 0 |
| terminal #1 | 2.4 | 832 | 869 | 711 | 0 | 859 | 598 | 675 | 2.9 | 35.1 | 97222 | 614 | 2 | 0.2 | 1 |
| demo #1 | 6.4 | 855 | 855 | 734 | 0 | 883 | 621 | 712 | 4.7 | 51.2 | 104092 | 1004 | 8 | 0.2 | 0 |
| closed #1 | 0.3 | 864 | 864 | 743 | 0 | 891 | 630 | 721 | 0.4 | 56.2 | 107859 | 1129 | 8 | 0.2 | 0 |
| closed+10s #1 | 10.0 | 770 | 864 | 649 | 0 | 797 | 536 | 607 | 0.7 | 26.2 | 7584 | 293 | 2 | 0.4 | 0 |
| closed+60s #1 | 50.0 | 770 | 770 | 649 | 0 | 797 | 536 | 608 | 0.3 | 26.2 | 7584 | 293 | 2 | 0.4 | 0 |
| lesson-open #2 | 3.6 | 1001 | 1001 | 880 | 0 | 1028 | 767 | 842 | 4.8 | 169.0 | 109392 | 598 | 2 | 0.3 | 1 |
| lesson-scroll #2 | 3.9 | 885 | 1016 | 764 | 0 | 913 | 652 | 725 | 4.1 | 72.8 | 94520 | 612 | 5 | 0.3 | 0 |
| stream #2 | 7.9 | 1134 | 1134 | 1013 | 0 | 1161 | 900 | 990 | 10.6 | 225.4 | 97988 | 585 | 2 | 0.3 | 0 |
| switch #2 | 3.6 | 1171 | 1184 | 1050 | 0 | 1199 | 938 | 1028 | 4.8 | 62.6 | 118077 | 1226 | 2 | 0.0 | 0 |
| pdf #2 | 7.4 | 906 | 1217 | 782 | 0 | 934 | 669 | 759 | 7.6 | 34.6 | 98755 | 687 | 2 | 0.0 | 0 |
| graph #2 | 7.0 | 879 | 913 | 759 | 0 | 907 | 646 | 724 | 3.7 | 38.3 | 99414 | 642 | 2 | 0.0 | 0 |
| terminal #2 | 2.2 | 845 | 884 | 724 | 0 | 872 | 612 | 687 | 2.8 | 44.1 | 104522 | 905 | 2 | 0.0 | 0 |
| demo #2 | 6.4 | 866 | 871 | 745 | 0 | 893 | 633 | 723 | 4.8 | 39.5 | 10245 | 536 | 8 | 0.0 | 0 |
| closed #2 | 0.4 | 869 | 869 | 749 | 0 | 897 | 637 | 726 | 0.5 | 44.5 | 14012 | 661 | 8 | 0.0 | 0 |
| closed+10s #2 | 10.1 | 779 | 869 | 659 | 0 | 807 | 547 | 617 | 0.8 | 27.1 | 7584 | 293 | 2 | 0.2 | 0 |
| closed+60s #2 | 50.1 | 779 | 780 | 659 | 0 | 807 | 547 | 617 | 0.4 | 27.2 | 7584 | 293 | 2 | 0.5 | 0 |
| after-trim #0 | 242.5 | 776 | 780 | 656 | 0 | 804 | 544 | 614 | 1.7 | 27.3 | 7584 | 293 | 2 | 0.5 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 | closed+60s #2 |
| --- | --- | --- | --- | --- |
| launcher | 26 (1) | 26 (1) | 26 (1) | 26 (1) |
| main | 380 (1) | 416 (1) | 420 (1) | 418 (1) |
| renderer | 123 (1) | 281 (1) | 308 (1) | 320 (1) |
| terminal | – | 1 (1) | 1 (1) | 1 (1) |
| zygote | 42 (3) | 42 (3) | 42 (3) | 42 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 109 | 18 | 55 | 177 |
| keydown → next paint | 252 | 13 | 24 | 72 |
| demo_build | 3 | 2434 | 2487 | 2487 |
| graph_open | 3 | 332 | 502 | 502 |
| lesson_open | 3 | 644 | 716 | 716 |
| pdf_open | 3 | 556 | 760 | 760 |
| switch | 54 | 149 | 240 | 366 |
| terminal_open | 3 | 130 | 397 | 397 |
| terminal_print | 3 | 159 | 186 | 186 |
| terminal_return | 3 | 105 | 106 | 106 |
| ttft | 3 | 920 | 998 | 998 |
| graph_pan_zoom frame gap | 698 | 17 | 17 | 117 |
| lesson_scroll frame gap | 612 | 17 | 17 | 167 |
| pdf_scroll frame gap | 475 | 17 | 33 | 217 |
| stream frame gap | 411 | 17 | 83 | 750 |
| terminal_print frame gap | 37 | 17 | 50 | 67 |
| long tasks | 140 | 69 | 332 | 738 |

## Renderers

- pid 1095266 (seccomp filter): http://127.0.0.1:40047/, http://127.0.0.1:40047/session/0fbf1047f88c476fb901c478f208b864, http://127.0.0.1:40047/session/53b28d8a976a4b44ad6e5e837148987e, http://127.0.0.1:40047/session/a94eaeb7b45c4d8788b5d435c7107f17
- pid 1096245 (seccomp filter): verstehen-demo:page
- pid 1097293 (seccomp filter): verstehen-demo:page
- pid 1098200 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.44, 'other_cores_mean': 0.4, 'cpu_pressure_percent': 0.4, 'load_max': 2.61474609375}`

| fact | value |
| --- | --- |
| revision | `ef3ba70239928e20389004dcfcde8cc0b3b4967c` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 5061220, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5509292}` |
| load | `[1.32, 1.3, 1.37]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Charging', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.83 s; 0 survivors.


Sampler: 1171 samples, 46.291 CPU s. Log errors: 0; page errors: 0.
