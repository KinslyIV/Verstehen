# qt · 2026-12-29T14:43:13+0100

> **CONTENDED, do not compare timings:** 0.7 cores were busy before the app started.

## Headline

| metric | value |
| --- | --- |
| startup window ms | 800.0 |
| startup healthy ms | 2596.0 |
| startup navigated ms | 2663.0 |
| startup interactive ms | 3650.0 |
| idle PSS MB | 541.6 |
| peak PSS MB | 1164.4 |
| closed PSS MB | 863.0 |
| closed+10s PSS MB | 768.8 |
| closed+60s PSS MB | 768.5 |
| growth first→last cycle PSS MB | 32.7 |
| idle all-in PSS MB | 568.6 |
| peak all-in PSS MB | 1192.5 |
| closed all-in PSS MB | 891.2 |
| closed+10s all-in PSS MB | 797.0 |
| closed+60s all-in PSS MB | 796.6 |
| growth first→last cycle all-in PSS MB | 32.7 |
| idle private MB | 431.5 |
| peak private MB | 1039.4 |
| closed private MB | 742.9 |
| closed+10s private MB | 648.8 |
| closed+60s private MB | 648.5 |
| growth first→last cycle private MB | 32.6 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 322.4 |
| peak RSS−shared MB | 926.9 |
| closed RSS−shared MB | 630.4 |
| closed+10s RSS−shared MB | 536.4 |
| closed+60s RSS−shared MB | 536.0 |
| growth first→last cycle RSS−shared MB | 32.6 |
| idle cgroup MB | 355.7 |
| peak cgroup MB | 1026.2 |
| closed cgroup MB | 717.2 |
| closed+10s cgroup MB | 617.2 |
| closed+60s cgroup MB | 617.1 |
| growth first→last cycle cgroup MB | 34.8 |
| idle CPU % | 3.3 |
| app CPU s | 99.0 |
| input→paint p50 ms | 13.2 |
| input→paint p95 ms | 31.1 |
| demo_build median ms | 2511.0 |
| graph_open median ms | 425.0 |
| lesson_open median ms | 673.0 |
| pdf_open median ms | 579.8 |
| switch median ms | 144.8 |
| terminal_open median ms | 227.8 |
| terminal_print median ms | 153.2 |
| terminal_return median ms | 98.3 |
| ttft median ms | 906.8 |
| switch p95 ms | 244.4 |
| graph_pan_zoom frame gap p95 ms | 16.8 |
| graph_pan_zoom frame gap max ms | 83.4 |
| lesson_scroll frame gap p95 ms | 33.2 |
| lesson_scroll frame gap max ms | 150.1 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 266.7 |
| stream frame gap p95 ms | 66.6 |
| stream frame gap max ms | 716.6 |
| terminal_print frame gap p95 ms | 50.0 |
| terminal_print frame gap max ms | 50.0 |
| long tasks total ms | 9834.0 |
| JS heap after close MB | 26.1 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 20.0 | 542 | 550 | 432 | 0 | 569 | 322 | 356 | 0.7 | 11.1 | 2235 | 177 | 2 | 0.4 | 0 |
| lesson-open #0 | 4.0 | 768 | 768 | 655 | 0 | 795 | 546 | 589 | 6.3 | 92.4 | 91394 | 528 | 3 | 0.3 | 0 |
| lesson-scroll #0 | 3.9 | 701 | 786 | 588 | 0 | 728 | 477 | 528 | 4.9 | 59.4 | 88301 | 528 | 3 | 0.5 | 1 |
| stream #0 | 8.0 | 1043 | 1043 | 930 | 0 | 1070 | 820 | 885 | 10.8 | 229.6 | 92822 | 530 | 3 | 0.2 | 0 |
| switch #0 | 3.5 | 1036 | 1045 | 923 | 0 | 1063 | 812 | 881 | 5.4 | 121.5 | 129224 | 1758 | 2 | 0.2 | 1 |
| pdf #0 | 8.1 | 833 | 1089 | 716 | 0 | 860 | 604 | 680 | 8.6 | 31.0 | 94270 | 631 | 2 | 0.2 | 0 |
| graph #0 | 7.2 | 824 | 852 | 704 | 0 | 851 | 592 | 670 | 4.3 | 29.0 | 93764 | 550 | 2 | 0.3 | 0 |
| terminal #0 | 2.5 | 791 | 824 | 671 | 0 | 819 | 558 | 638 | 3.1 | 40.4 | 99428 | 849 | 2 | 0.2 | 0 |
| demo #0 | 6.4 | 832 | 832 | 711 | 0 | 860 | 599 | 698 | 4.9 | 57.1 | 106346 | 1239 | 8 | 0.3 | 0 |
| closed #0 | 0.3 | 841 | 841 | 720 | 0 | 869 | 608 | 706 | 0.4 | 62.3 | 110113 | 1364 | 8 | n/a | n/a |
| closed+10s #0 | 10.0 | 736 | 841 | 616 | 0 | 764 | 504 | 583 | 0.8 | 24.5 | 7456 | 287 | 2 | 0.5 | 0 |
| closed+60s #0 | 50.1 | 736 | 736 | 616 | 0 | 764 | 503 | 582 | 0.3 | 24.6 | 7456 | 287 | 2 | 0.7 | 0 |
| lesson-open #1 | 3.4 | 963 | 963 | 843 | 0 | 991 | 730 | 813 | 4.7 | 172.3 | 107499 | 590 | 2 | 0.5 | 0 |
| lesson-scroll #1 | 4.0 | 845 | 976 | 724 | 0 | 873 | 611 | 695 | 4.8 | 71.7 | 92260 | 597 | 4 | 0.1 | 0 |
| stream #1 | 6.9 | 1085 | 1085 | 964 | 0 | 1114 | 852 | 951 | 9.4 | 234.0 | 95832 | 577 | 2 | 0.1 | 0 |
| switch #1 | 3.6 | 1111 | 1120 | 990 | 0 | 1140 | 878 | 977 | 4.9 | 80.0 | 126982 | 1488 | 2 | 0.0 | 0 |
| pdf #1 | 7.5 | 889 | 1164 | 764 | 0 | 917 | 651 | 750 | 7.5 | 33.6 | 96497 | 679 | 2 | 0.6 | 0 |
| graph #1 | 6.9 | 868 | 895 | 747 | 0 | 896 | 635 | 719 | 3.9 | 31.2 | 96170 | 598 | 2 | 0.4 | 0 |
| terminal #1 | 2.1 | 831 | 869 | 711 | 0 | 859 | 599 | 682 | 2.6 | 34.3 | 99692 | 620 | 2 | 0.6 | 1 |
| demo #1 | 6.3 | 854 | 854 | 734 | 0 | 883 | 622 | 708 | 4.4 | 50.1 | 106562 | 1010 | 8 | 0.4 | 0 |
| closed #1 | 0.4 | 863 | 863 | 743 | 0 | 891 | 630 | 717 | 0.5 | 55.0 | 110329 | 1135 | 8 | n/a | n/a |
| closed+10s #1 | 10.1 | 769 | 863 | 649 | 0 | 797 | 536 | 617 | 0.7 | 26.1 | 7482 | 287 | 2 | 0.2 | 0 |
| closed+60s #1 | 50.0 | 768 | 769 | 648 | 0 | 797 | 536 | 617 | 0.3 | 26.1 | 7482 | 287 | 2 | 0.4 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 |
| --- | --- | --- | --- |
| launcher | 27 (1) | 27 (1) | 27 (1) |
| main | 377 (1) | 414 (1) | 417 (1) |
| renderer | 123 (1) | 280 (1) | 309 (1) |
| terminal | – | 1 (1) | 1 (1) |
| zygote | 42 (3) | 42 (3) | 42 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 73 | 16 | 65 | 163 |
| keydown → next paint | 168 | 13 | 22 | 32 |
| demo_build | 2 | 2485 | 2537 | 2537 |
| graph_open | 2 | 337 | 513 | 513 |
| lesson_open | 2 | 507 | 839 | 839 |
| pdf_open | 2 | 547 | 612 | 612 |
| switch | 36 | 143 | 244 | 356 |
| terminal_open | 2 | 107 | 348 | 348 |
| terminal_print | 2 | 146 | 160 | 160 |
| terminal_return | 2 | 90 | 106 | 106 |
| ttft | 2 | 850 | 963 | 963 |
| graph_pan_zoom frame gap | 467 | 17 | 17 | 83 |
| lesson_scroll frame gap | 411 | 17 | 33 | 150 |
| pdf_scroll frame gap | 345 | 17 | 33 | 267 |
| stream frame gap | 295 | 17 | 67 | 717 |
| terminal_print frame gap | 19 | 17 | 50 | 50 |
| long tasks | 91 | 71 | 354 | 708 |

## Renderers

- pid 1112857 (seccomp filter): http://127.0.0.1:41723/, http://127.0.0.1:41723/session/21157fa047e848ee91e83de3c399e3bd, http://127.0.0.1:41723/session/6cfc7267e81e468697be2b88f33c3819
- pid 1113474 (seccomp filter): verstehen-demo:page
- pid 1114805 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': True, 'reasons': ['0.7 cores were busy before the app started'], 'cores_before': 0.67, 'other_cores_mean': 0.41, 'cpu_pressure_percent': 0.4, 'load_max': 2.1982421875}`

| fact | value |
| --- | --- |
| revision | `b6b28f040f2fbf42fafcb6f332ab203279e9e740` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 4538256, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5754204}` |
| load | `[1.17, 1.78, 1.91]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Charging', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.93 s; 0 survivors.


Sampler: 449 samples, 17.062 CPU s. Log errors: 0; page errors: 0.
