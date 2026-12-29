# qt-mmap-16k · 2026-12-29T15:12:28+0100

## Headline

| metric | value |
| --- | --- |
| startup window ms | 890.0 |
| startup healthy ms | 3089.0 |
| startup navigated ms | 3141.0 |
| startup interactive ms | 4167.0 |
| idle PSS MB | 520.4 |
| peak PSS MB | 1148.7 |
| closed PSS MB | 838.8 |
| closed+10s PSS MB | 745.8 |
| closed+60s PSS MB | 746.1 |
| growth first→last cycle PSS MB | 30.5 |
| idle all-in PSS MB | 546.5 |
| peak all-in PSS MB | 1176.0 |
| closed all-in PSS MB | 866.1 |
| closed+10s all-in PSS MB | 773.2 |
| closed+60s all-in PSS MB | 773.4 |
| growth first→last cycle all-in PSS MB | 30.5 |
| idle private MB | 416.8 |
| peak private MB | 1029.7 |
| closed private MB | 724.6 |
| closed+10s private MB | 631.8 |
| closed+60s private MB | 632.0 |
| growth first→last cycle private MB | 30.4 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 307.8 |
| peak RSS−shared MB | 917.4 |
| closed RSS−shared MB | 612.1 |
| closed+10s RSS−shared MB | 519.3 |
| closed+60s RSS−shared MB | 519.5 |
| growth first→last cycle RSS−shared MB | 30.4 |
| idle cgroup MB | 377.3 |
| peak cgroup MB | 1032.9 |
| closed cgroup MB | 730.2 |
| closed+10s cgroup MB | 617.7 |
| closed+60s cgroup MB | 617.2 |
| growth first→last cycle cgroup MB | 31.6 |
| idle CPU % | 2.5 |
| app CPU s | 103.3 |
| input→paint p50 ms | 13.4 |
| input→paint p95 ms | 30.8 |
| demo_build median ms | 2424.9 |
| graph_open median ms | 355.4 |
| lesson_open median ms | 622.2 |
| pdf_open median ms | 649.0 |
| switch median ms | 149.9 |
| terminal_open median ms | 255.9 |
| terminal_print median ms | 169.6 |
| terminal_return median ms | 89.7 |
| ttft median ms | 880.8 |
| switch p95 ms | 262.1 |
| graph_pan_zoom frame gap p95 ms | 16.8 |
| graph_pan_zoom frame gap max ms | 100.0 |
| lesson_scroll frame gap p95 ms | 16.8 |
| lesson_scroll frame gap max ms | 150.0 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 250.0 |
| stream frame gap p95 ms | 50.0 |
| stream frame gap max ms | 699.9 |
| terminal_print frame gap p95 ms | 49.9 |
| terminal_print frame gap max ms | 66.7 |
| long tasks total ms | 9627.0 |
| JS heap after close MB | 26.2 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 20.0 | 520 | 529 | 417 | 0 | 547 | 308 | 378 | 0.5 | 11.1 | 2235 | 177 | 2 | 0.2 | 0 |
| lesson-open #0 | 4.0 | 748 | 748 | 642 | 0 | 774 | 533 | 610 | 6.7 | 89.2 | 91086 | 528 | 3 | 0.2 | 0 |
| lesson-scroll #0 | 3.7 | 680 | 761 | 574 | 0 | 706 | 463 | 550 | 4.5 | 66.8 | 88302 | 528 | 4 | 0.0 | 0 |
| stream #0 | 7.3 | 1003 | 1003 | 896 | 0 | 1029 | 785 | 882 | 10.8 | 232.2 | 92977 | 530 | 3 | 0.0 | 0 |
| switch #0 | 3.8 | 1006 | 1006 | 900 | 0 | 1032 | 789 | 885 | 5.7 | 142.8 | 129721 | 1760 | 2 | 0.0 | 0 |
| pdf #0 | 8.0 | 817 | 1070 | 706 | 0 | 843 | 594 | 697 | 8.5 | 31.0 | 94396 | 631 | 2 | 0.0 | 0 |
| graph #0 | 7.2 | 801 | 837 | 687 | 0 | 827 | 575 | 674 | 4.4 | 28.9 | 93751 | 550 | 2 | 0.0 | 0 |
| terminal #0 | 2.5 | 775 | 801 | 661 | 0 | 802 | 549 | 648 | 3.2 | 39.8 | 99353 | 849 | 2 | 0.0 | 0 |
| demo #0 | 6.3 | 812 | 812 | 698 | 0 | 839 | 585 | 701 | 4.7 | 56.4 | 106271 | 1239 | 8 | 0.0 | 0 |
| closed #0 | 0.4 | 820 | 820 | 706 | 0 | 848 | 594 | 710 | 0.5 | 61.5 | 110038 | 1364 | 8 | n/a | n/a |
| closed+10s #0 | 10.0 | 715 | 820 | 601 | 0 | 743 | 489 | 585 | 0.7 | 24.5 | 7456 | 287 | 2 | 0.2 | 0 |
| closed+60s #0 | 50.0 | 716 | 716 | 602 | 0 | 743 | 489 | 586 | 0.4 | 24.6 | 7456 | 287 | 2 | 0.2 | 0 |
| lesson-open #1 | 3.3 | 942 | 942 | 828 | 0 | 970 | 716 | 816 | 5.0 | 172.1 | 107480 | 590 | 2 | 0.0 | 0 |
| lesson-scroll #1 | 3.8 | 824 | 958 | 709 | 0 | 851 | 596 | 697 | 4.9 | 71.8 | 92275 | 597 | 4 | 0.1 | 0 |
| stream #1 | 7.6 | 1096 | 1096 | 981 | 0 | 1124 | 869 | 984 | 10.8 | 239.8 | 95996 | 577 | 2 | 0.0 | 0 |
| switch #1 | 3.7 | 1102 | 1114 | 987 | 0 | 1129 | 874 | 990 | 5.4 | 86.5 | 127725 | 1590 | 2 | 0.0 | 0 |
| pdf #1 | 7.3 | 865 | 1149 | 746 | 0 | 893 | 634 | 750 | 8.0 | 33.7 | 96500 | 679 | 2 | 0.0 | 0 |
| graph #1 | 6.8 | 842 | 872 | 728 | 0 | 869 | 615 | 717 | 3.7 | 37.2 | 97157 | 634 | 2 | 0.0 | 0 |
| terminal #1 | 2.3 | 807 | 846 | 693 | 0 | 835 | 581 | 683 | 3.1 | 34.1 | 96756 | 598 | 2 | 0.0 | 0 |
| demo #1 | 6.5 | 830 | 830 | 716 | 0 | 858 | 603 | 722 | 4.7 | 49.9 | 103626 | 988 | 8 | 0.0 | 0 |
| closed #1 | 0.4 | 839 | 839 | 725 | 0 | 866 | 612 | 730 | 0.5 | 54.8 | 107393 | 1113 | 8 | 0.0 | 0 |
| closed+10s #1 | 10.1 | 746 | 839 | 632 | 0 | 773 | 519 | 618 | 0.7 | 26.1 | 7485 | 287 | 2 | 0.2 | 0 |
| closed+60s #1 | 50.1 | 746 | 746 | 632 | 0 | 773 | 520 | 617 | 0.4 | 26.2 | 7485 | 287 | 2 | 0.2 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 |
| --- | --- | --- | --- |
| launcher | 26 (1) | 26 (1) | 26 (1) |
| main | 367 (1) | 401 (1) | 404 (1) |
| renderer | 111 (1) | 273 (1) | 301 (1) |
| terminal | – | 1 (1) | 1 (1) |
| zygote | 42 (3) | 42 (3) | 42 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 73 | 17 | 67 | 147 |
| keydown → next paint | 168 | 13 | 23 | 84 |
| demo_build | 2 | 2364 | 2486 | 2486 |
| graph_open | 2 | 224 | 487 | 487 |
| lesson_open | 2 | 516 | 728 | 728 |
| pdf_open | 2 | 569 | 729 | 729 |
| switch | 36 | 149 | 262 | 337 |
| terminal_open | 2 | 145 | 366 | 366 |
| terminal_print | 2 | 161 | 178 | 178 |
| terminal_return | 2 | 74 | 105 | 105 |
| ttft | 2 | 843 | 919 | 919 |
| graph_pan_zoom frame gap | 467 | 17 | 17 | 100 |
| lesson_scroll frame gap | 404 | 17 | 17 | 150 |
| pdf_scroll frame gap | 323 | 17 | 33 | 250 |
| stream frame gap | 305 | 17 | 50 | 700 |
| terminal_print frame gap | 20 | 17 | 50 | 67 |
| long tasks | 91 | 70 | 355 | 680 |

## Renderers

- pid 1131239 (seccomp filter): http://127.0.0.1:38579/, http://127.0.0.1:38579/session/82ed450f5d704d26917815e8cca1acec, http://127.0.0.1:38579/session/af87d3d6e50c42058e570d57f85c6d30
- pid 1131882 (seccomp filter): verstehen-demo:page
- pid 1132843 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.11, 'other_cores_mean': 0.1, 'cpu_pressure_percent': 0.3, 'load_max': 1.2939453125}`

| fact | value |
| --- | --- |
| revision | `19467ee40ca52952d90908dd59bcb5f4a6960316` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 4800772, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5022648}` |
| load | `[0.27, 0.55, 0.89]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Full', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.83 s; 0 survivors.


Sampler: 449 samples, 17.589 CPU s. Log errors: 0; page errors: 0.
