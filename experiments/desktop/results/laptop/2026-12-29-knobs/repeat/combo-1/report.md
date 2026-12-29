# qt-mesa-egl-mmap-16k · 2026-12-29T15:17:08+0100

## Headline

| metric | value |
| --- | --- |
| startup window ms | 916.0 |
| startup healthy ms | 2831.0 |
| startup navigated ms | 2923.0 |
| startup interactive ms | 3894.0 |
| idle PSS MB | 495.7 |
| peak PSS MB | 1136.2 |
| closed PSS MB | 813.4 |
| closed+10s PSS MB | 722.9 |
| closed+60s PSS MB | 722.7 |
| growth first→last cycle PSS MB | 29.2 |
| idle all-in PSS MB | 522.4 |
| peak all-in PSS MB | 1164.1 |
| closed all-in PSS MB | 841.3 |
| closed+10s all-in PSS MB | 750.8 |
| closed+60s all-in PSS MB | 750.6 |
| growth first→last cycle all-in PSS MB | 29.2 |
| idle private MB | 400.5 |
| peak private MB | 1022.2 |
| closed private MB | 704.3 |
| closed+10s private MB | 614.0 |
| closed+60s private MB | 613.7 |
| growth first→last cycle private MB | 29.1 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 299.9 |
| peak RSS−shared MB | 917.9 |
| closed RSS−shared MB | 599.9 |
| closed+10s RSS−shared MB | 509.6 |
| closed+60s RSS−shared MB | 509.4 |
| growth first→last cycle RSS−shared MB | 29.1 |
| idle cgroup MB | 329.1 |
| peak cgroup MB | 994.8 |
| closed cgroup MB | 679.3 |
| closed+10s cgroup MB | 569.1 |
| closed+60s cgroup MB | 568.3 |
| growth first→last cycle cgroup MB | 31.3 |
| idle CPU % | 4.4 |
| app CPU s | 102.2 |
| input→paint p50 ms | 13.1 |
| input→paint p95 ms | 33.5 |
| demo_build median ms | 2462.6 |
| graph_open median ms | 343.9 |
| lesson_open median ms | 618.1 |
| pdf_open median ms | 638.5 |
| switch median ms | 153.0 |
| terminal_open median ms | 257.6 |
| terminal_print median ms | 152.0 |
| terminal_return median ms | 99.2 |
| ttft median ms | 911.9 |
| switch p95 ms | 299.5 |
| graph_pan_zoom frame gap p95 ms | 16.8 |
| graph_pan_zoom frame gap max ms | 116.7 |
| lesson_scroll frame gap p95 ms | 16.8 |
| lesson_scroll frame gap max ms | 150.0 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 250.0 |
| stream frame gap p95 ms | 83.3 |
| stream frame gap max ms | 716.5 |
| terminal_print frame gap p95 ms | 50.0 |
| terminal_print frame gap max ms | 50.0 |
| long tasks total ms | 9998.0 |
| JS heap after close MB | 26.1 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 20.0 | 496 | 505 | 401 | 0 | 522 | 300 | 329 | 0.9 | 11.1 | 2235 | 177 | 2 | 0.2 | 0 |
| lesson-open #0 | 4.0 | 723 | 723 | 625 | 0 | 750 | 524 | 560 | 6.7 | 89.6 | 91151 | 528 | 3 | 0.0 | 0 |
| lesson-scroll #0 | 3.7 | 654 | 746 | 556 | 0 | 681 | 454 | 508 | 4.6 | 65.7 | 88299 | 528 | 4 | 0.0 | 0 |
| stream #0 | 7.3 | 977 | 977 | 879 | 0 | 1003 | 776 | 835 | 10.8 | 225.7 | 92730 | 530 | 3 | 0.1 | 0 |
| switch #0 | 3.5 | 978 | 989 | 880 | 0 | 1005 | 777 | 836 | 5.1 | 98.3 | 128910 | 1660 | 2 | 0.0 | 0 |
| pdf #0 | 8.0 | 789 | 1029 | 687 | 0 | 816 | 584 | 648 | 8.6 | 31.0 | 94396 | 631 | 2 | 0.0 | 0 |
| graph #0 | 7.1 | 774 | 806 | 668 | 0 | 800 | 565 | 624 | 4.5 | 28.8 | 93712 | 550 | 2 | 0.0 | 0 |
| terminal #0 | 2.5 | 745 | 775 | 640 | 0 | 773 | 536 | 598 | 3.1 | 39.4 | 99249 | 849 | 2 | 0.0 | 0 |
| demo #0 | 6.6 | 784 | 784 | 678 | 0 | 812 | 574 | 651 | 4.9 | 56.1 | 106167 | 1239 | 8 | 0.0 | 0 |
| closed #0 | 0.3 | 792 | 792 | 687 | 0 | 820 | 583 | 659 | 0.5 | 61.1 | 109934 | 1364 | 8 | 0.0 | 0 |
| closed+10s #0 | 10.0 | 690 | 792 | 584 | 0 | 717 | 480 | 537 | 0.7 | 24.5 | 7456 | 287 | 2 | 0.1 | 0 |
| closed+60s #0 | 50.1 | 694 | 694 | 585 | 0 | 721 | 480 | 537 | 0.4 | 24.5 | 7456 | 287 | 2 | 0.2 | 0 |
| lesson-open #1 | 3.4 | 918 | 918 | 809 | 0 | 946 | 704 | 765 | 4.8 | 172.1 | 107504 | 590 | 2 | 0.7 | 0 |
| lesson-scroll #1 | 3.8 | 802 | 935 | 692 | 0 | 830 | 588 | 649 | 5.0 | 71.8 | 92266 | 597 | 4 | 0.4 | 1 |
| stream #1 | 7.9 | 1069 | 1069 | 959 | 0 | 1097 | 854 | 930 | 11.0 | 235.2 | 96055 | 577 | 2 | 0.5 | 0 |
| switch #1 | 3.6 | 1089 | 1100 | 979 | 0 | 1117 | 875 | 951 | 5.1 | 80.5 | 127025 | 1540 | 2 | 0.6 | 1 |
| pdf #1 | 7.4 | 842 | 1136 | 728 | 0 | 870 | 623 | 700 | 7.5 | 33.4 | 96497 | 679 | 2 | 0.5 | 0 |
| graph #1 | 6.9 | 821 | 849 | 712 | 0 | 849 | 607 | 671 | 3.6 | 37.3 | 97154 | 634 | 2 | 0.6 | 1 |
| terminal #1 | 2.3 | 787 | 823 | 678 | 0 | 815 | 574 | 637 | 3.1 | 32.3 | 96277 | 598 | 2 | 0.3 | 1 |
| demo #1 | 6.2 | 805 | 805 | 696 | 0 | 833 | 591 | 670 | 4.5 | 47.8 | 103147 | 988 | 8 | 0.6 | 1 |
| closed #1 | 0.3 | 813 | 813 | 704 | 0 | 841 | 600 | 679 | 0.5 | 52.7 | 106914 | 1113 | 8 | 0.6 | 1 |
| closed+10s #1 | 10.0 | 723 | 813 | 614 | 0 | 751 | 510 | 569 | 0.7 | 26.1 | 7482 | 287 | 2 | 0.7 | 0 |
| closed+60s #1 | 50.0 | 723 | 723 | 614 | 0 | 751 | 509 | 568 | 0.3 | 26.1 | 7482 | 287 | 2 | 0.8 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 |
| --- | --- | --- | --- |
| launcher | 27 (1) | 27 (1) | 27 (1) |
| main | 343 (1) | 379 (1) | 383 (1) |
| renderer | 111 (1) | 273 (1) | 298 (1) |
| terminal | – | 1 (1) | 1 (1) |
| zygote | 42 (3) | 42 (3) | 42 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 73 | 19 | 60 | 157 |
| keydown → next paint | 168 | 12 | 24 | 65 |
| demo_build | 2 | 2311 | 2615 | 2615 |
| graph_open | 2 | 236 | 451 | 451 |
| lesson_open | 2 | 526 | 710 | 710 |
| pdf_open | 2 | 561 | 716 | 716 |
| switch | 36 | 152 | 300 | 362 |
| terminal_open | 2 | 150 | 366 | 366 |
| terminal_print | 2 | 151 | 153 | 153 |
| terminal_return | 2 | 93 | 105 | 105 |
| ttft | 2 | 898 | 926 | 926 |
| graph_pan_zoom frame gap | 465 | 17 | 17 | 117 |
| lesson_scroll frame gap | 400 | 17 | 17 | 150 |
| pdf_scroll frame gap | 318 | 17 | 33 | 250 |
| stream frame gap | 276 | 17 | 83 | 716 |
| terminal_print frame gap | 19 | 17 | 50 | 50 |
| long tasks | 93 | 69 | 376 | 715 |

## Renderers

- pid 1134205 (seccomp filter): http://127.0.0.1:39405/, http://127.0.0.1:39405/session/0e91f1cbeab244efa7562d44c200083d, http://127.0.0.1:39405/session/62ac96f2cad041babd7d7566f7fb34af
- pid 1134775 (seccomp filter): verstehen-demo:page
- pid 1135766 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.12, 'other_cores_mean': 0.37, 'cpu_pressure_percent': 0.4, 'load_max': 2.50048828125}`

| fact | value |
| --- | --- |
| revision | `23d1703f84701fe0d678a3e8c5c258750d5dcb9e` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 4739652, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5096328}` |
| load | `[1.06, 0.9, 0.95]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Full', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.83 s; 0 survivors.


Sampler: 450 samples, 16.783 CPU s. Log errors: 0; page errors: 0.
