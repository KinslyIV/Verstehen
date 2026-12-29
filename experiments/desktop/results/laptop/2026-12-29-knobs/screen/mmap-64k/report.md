# qt-mmap-64k · 2026-12-29T15:08:12+0100

## Headline

| metric | value |
| --- | --- |
| startup window ms | 908.0 |
| startup healthy ms | 3093.0 |
| startup navigated ms | 3156.0 |
| startup interactive ms | 4099.0 |
| idle PSS MB | 541.6 |
| peak PSS MB | 1143.1 |
| closed PSS MB | 843.1 |
| closed+10s PSS MB | 749.2 |
| closed+60s PSS MB | 750.4 |
| growth first→last cycle PSS MB | 20.6 |
| idle all-in PSS MB | 568.1 |
| peak all-in PSS MB | 1170.9 |
| closed all-in PSS MB | 870.9 |
| closed+10s all-in PSS MB | 777.0 |
| closed+60s all-in PSS MB | 778.2 |
| growth first→last cycle all-in PSS MB | 20.6 |
| idle private MB | 438.0 |
| peak private MB | 1024.2 |
| closed private MB | 729.1 |
| closed+10s private MB | 635.4 |
| closed+60s private MB | 636.6 |
| growth first→last cycle private MB | 20.6 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 329.0 |
| peak RSS−shared MB | 911.8 |
| closed RSS−shared MB | 616.7 |
| closed+10s RSS−shared MB | 522.9 |
| closed+60s RSS−shared MB | 524.2 |
| growth first→last cycle RSS−shared MB | 20.6 |
| idle cgroup MB | 415.1 |
| peak cgroup MB | 1042.7 |
| closed cgroup MB | 733.3 |
| closed+10s cgroup MB | 635.7 |
| closed+60s cgroup MB | 637.1 |
| growth first→last cycle cgroup MB | 23.2 |
| idle CPU % | 3.3 |
| app CPU s | 99.8 |
| input→paint p50 ms | 14.9 |
| input→paint p95 ms | 33.9 |
| demo_build median ms | 2334.2 |
| graph_open median ms | 352.2 |
| lesson_open median ms | 602.5 |
| pdf_open median ms | 634.2 |
| switch median ms | 144.0 |
| terminal_open median ms | 216.4 |
| terminal_print median ms | 167.2 |
| terminal_return median ms | 103.9 |
| ttft median ms | 870.0 |
| switch p95 ms | 227.5 |
| graph_pan_zoom frame gap p95 ms | 16.8 |
| graph_pan_zoom frame gap max ms | 100.0 |
| lesson_scroll frame gap p95 ms | 20.9 |
| lesson_scroll frame gap max ms | 150.0 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 266.7 |
| stream frame gap p95 ms | 83.3 |
| stream frame gap max ms | 566.7 |
| terminal_print frame gap p95 ms | 49.9 |
| terminal_print frame gap max ms | 50.0 |
| long tasks total ms | 8992.0 |
| JS heap after close MB | 26.1 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 20.0 | 542 | 551 | 438 | 0 | 568 | 329 | 416 | 0.7 | 11.1 | 2235 | 177 | 2 | 0.2 | 0 |
| lesson-open #0 | 3.9 | 762 | 762 | 655 | 0 | 788 | 546 | 640 | 6.6 | 89.7 | 91332 | 528 | 3 | 0.0 | 0 |
| lesson-scroll #0 | 3.8 | 694 | 785 | 588 | 0 | 721 | 477 | 580 | 4.7 | 66.7 | 88305 | 528 | 4 | 0.0 | 0 |
| stream #0 | 7.2 | 1006 | 1006 | 899 | 0 | 1032 | 789 | 901 | 10.3 | 219.4 | 92877 | 530 | 3 | 0.1 | 0 |
| switch #0 | 3.6 | 1013 | 1013 | 907 | 0 | 1040 | 796 | 909 | 5.0 | 92.5 | 128221 | 1660 | 2 | 0.0 | 0 |
| pdf #0 | 8.1 | 828 | 1064 | 717 | 0 | 855 | 606 | 725 | 8.5 | 31.0 | 94399 | 631 | 2 | 0.0 | 0 |
| graph #0 | 7.1 | 816 | 847 | 702 | 0 | 843 | 590 | 708 | 4.1 | 28.8 | 93703 | 550 | 2 | 0.1 | 0 |
| terminal #0 | 2.5 | 786 | 818 | 672 | 0 | 814 | 560 | 676 | 3.1 | 39.5 | 99270 | 849 | 2 | 0.3 | 1 |
| demo #0 | 6.3 | 824 | 824 | 710 | 0 | 852 | 598 | 729 | 4.6 | 56.1 | 106188 | 1239 | 8 | 0.3 | 0 |
| closed #0 | 0.4 | 833 | 833 | 718 | 0 | 860 | 606 | 737 | 0.5 | 61.2 | 109955 | 1364 | 8 | n/a | n/a |
| closed+10s #0 | 10.0 | 730 | 833 | 616 | 0 | 758 | 504 | 614 | 0.7 | 24.5 | 7459 | 287 | 2 | 0.3 | 0 |
| closed+60s #0 | 50.0 | 730 | 730 | 616 | 0 | 758 | 504 | 614 | 0.4 | 24.6 | 7459 | 287 | 2 | 0.3 | 0 |
| lesson-open #1 | 3.4 | 955 | 955 | 841 | 0 | 983 | 729 | 843 | 4.7 | 172.3 | 107506 | 590 | 2 | 0.1 | 0 |
| lesson-scroll #1 | 3.8 | 843 | 970 | 728 | 0 | 870 | 615 | 732 | 5.0 | 72.3 | 92284 | 597 | 4 | 0.0 | 0 |
| stream #1 | 7.1 | 1036 | 1036 | 921 | 0 | 1064 | 809 | 940 | 10.5 | 84.9 | 93757 | 577 | 2 | 0.0 | 0 |
| switch #1 | 3.5 | 1062 | 1062 | 947 | 0 | 1090 | 834 | 965 | 4.6 | 157.0 | 132827 | 1816 | 2 | 0.0 | 0 |
| pdf #1 | 7.3 | 870 | 1143 | 751 | 0 | 897 | 638 | 769 | 7.7 | 33.4 | 96375 | 679 | 2 | 0.1 | 0 |
| graph #1 | 6.9 | 844 | 880 | 730 | 0 | 871 | 617 | 734 | 4.2 | 31.2 | 96166 | 598 | 2 | 0.2 | 0 |
| terminal #1 | 2.2 | 812 | 847 | 698 | 0 | 840 | 585 | 703 | 2.8 | 34.2 | 96792 | 598 | 2 | 0.0 | 0 |
| demo #1 | 6.2 | 835 | 835 | 721 | 0 | 863 | 608 | 725 | 4.4 | 50.2 | 103662 | 988 | 8 | 0.0 | 0 |
| closed #1 | 0.3 | 843 | 843 | 729 | 0 | 871 | 617 | 733 | 0.4 | 55.1 | 107429 | 1113 | 8 | 0.0 | 1 |
| closed+10s #1 | 10.0 | 749 | 843 | 635 | 0 | 777 | 523 | 636 | 0.8 | 26.1 | 7485 | 287 | 2 | 0.1 | 0 |
| closed+60s #1 | 50.0 | 750 | 750 | 637 | 0 | 778 | 524 | 637 | 0.4 | 26.1 | 7485 | 287 | 2 | 0.2 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 |
| --- | --- | --- | --- |
| launcher | 27 (1) | 27 (1) | 27 (1) |
| main | 370 (1) | 405 (1) | 410 (1) |
| renderer | 130 (1) | 283 (1) | 299 (1) |
| terminal | – | 1 (1) | 1 (1) |
| zygote | 42 (3) | 42 (3) | 42 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 73 | 18 | 62 | 71 |
| keydown → next paint | 168 | 14 | 24 | 68 |
| demo_build | 2 | 2320 | 2348 | 2348 |
| graph_open | 2 | 268 | 437 | 437 |
| lesson_open | 2 | 497 | 708 | 708 |
| pdf_open | 2 | 588 | 680 | 680 |
| switch | 36 | 143 | 228 | 358 |
| terminal_open | 2 | 102 | 331 | 331 |
| terminal_print | 2 | 140 | 194 | 194 |
| terminal_return | 2 | 104 | 104 | 104 |
| ttft | 2 | 815 | 924 | 924 |
| graph_pan_zoom frame gap | 469 | 17 | 17 | 100 |
| lesson_scroll frame gap | 401 | 17 | 21 | 150 |
| pdf_scroll frame gap | 315 | 17 | 33 | 267 |
| stream frame gap | 261 | 17 | 83 | 567 |
| terminal_print frame gap | 20 | 17 | 50 | 50 |
| long tasks | 92 | 66 | 323 | 574 |

## Renderers

- pid 1128614 (seccomp filter): http://127.0.0.1:39603/, http://127.0.0.1:39603/session/9a261ae9b4e0421e914ae9b6a5a99be9, http://127.0.0.1:39603/session/d9f9e9a057164157a5bfa5d3aa273851
- pid 1129208 (seccomp filter): verstehen-demo:page
- pid 1130186 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.16, 'other_cores_mean': 0.17, 'cpu_pressure_percent': 0.3, 'load_max': 0.9345703125}`

| fact | value |
| --- | --- |
| revision | `5d4a1f10ebb458d35f7061cb1aa89da1663d209b` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 4682028, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5123364}` |
| load | `[0.49, 0.67, 1.02]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Charging', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.82 s; 0 survivors.


Sampler: 450 samples, 15.764 CPU s. Log errors: 0; page errors: 0.
