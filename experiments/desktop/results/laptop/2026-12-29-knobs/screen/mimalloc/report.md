# qt-mimalloc · 2026-12-29T14:59:35+0100

## Headline

| metric | value |
| --- | --- |
| startup window ms | 924.0 |
| startup healthy ms | 2981.0 |
| startup navigated ms | 3045.0 |
| startup interactive ms | 4009.0 |
| idle PSS MB | 611.3 |
| peak PSS MB | 1245.8 |
| closed PSS MB | 870.8 |
| closed+10s PSS MB | 773.3 |
| closed+60s PSS MB | 773.0 |
| growth first→last cycle PSS MB | 25.6 |
| idle all-in PSS MB | 641.4 |
| peak all-in PSS MB | 1277.1 |
| closed all-in PSS MB | 902.2 |
| closed+10s all-in PSS MB | 804.6 |
| closed+60s all-in PSS MB | 804.4 |
| growth first→last cycle all-in PSS MB | 25.6 |
| idle private MB | 501.8 |
| peak private MB | 1124.8 |
| closed private MB | 750.8 |
| closed+10s private MB | 653.4 |
| closed+60s private MB | 653.1 |
| growth first→last cycle private MB | 25.5 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 407.1 |
| peak RSS−shared MB | 1025.4 |
| closed RSS−shared MB | 651.3 |
| closed+10s RSS−shared MB | 553.9 |
| closed+60s RSS−shared MB | 553.7 |
| growth first→last cycle RSS−shared MB | 25.5 |
| idle cgroup MB | 517.8 |
| peak cgroup MB | 1201.2 |
| closed cgroup MB | 830.0 |
| closed+10s cgroup MB | 713.4 |
| closed+60s cgroup MB | 713.0 |
| growth first→last cycle cgroup MB | 34.8 |
| idle CPU % | 4.2 |
| app CPU s | 101.1 |
| input→paint p50 ms | 14.6 |
| input→paint p95 ms | 30.9 |
| demo_build median ms | 2423.2 |
| graph_open median ms | 394.8 |
| lesson_open median ms | 660.4 |
| pdf_open median ms | 654.5 |
| switch median ms | 139.4 |
| terminal_open median ms | 240.7 |
| terminal_print median ms | 169.8 |
| terminal_return median ms | 104.8 |
| ttft median ms | 954.4 |
| switch p95 ms | 324.6 |
| graph_pan_zoom frame gap p95 ms | 16.8 |
| graph_pan_zoom frame gap max ms | 116.7 |
| lesson_scroll frame gap p95 ms | 16.8 |
| lesson_scroll frame gap max ms | 133.3 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 233.4 |
| stream frame gap p95 ms | 66.7 |
| stream frame gap max ms | 699.9 |
| terminal_print frame gap p95 ms | 50.0 |
| terminal_print frame gap max ms | 50.0 |
| long tasks total ms | 10506.0 |
| JS heap after close MB | 26.1 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 20.0 | 611 | 618 | 502 | 0 | 641 | 407 | 518 | 0.8 | 11.1 | 2235 | 177 | 2 | 0.2 | 0 |
| lesson-open #0 | 4.0 | 832 | 832 | 720 | 0 | 862 | 624 | 743 | 6.4 | 92.2 | 91424 | 528 | 3 | 0.0 | 0 |
| lesson-scroll #0 | 3.8 | 770 | 851 | 658 | 0 | 800 | 561 | 689 | 4.3 | 66.5 | 88293 | 528 | 4 | 0.0 | 0 |
| stream #0 | 8.1 | 1126 | 1126 | 1013 | 0 | 1156 | 916 | 1056 | 11.5 | 227.6 | 93026 | 530 | 3 | 0.0 | 0 |
| switch #0 | 3.7 | 1040 | 1128 | 928 | 0 | 1070 | 830 | 970 | 5.1 | 101.0 | 129156 | 1712 | 2 | 0.0 | 0 |
| pdf #0 | 8.0 | 845 | 1099 | 729 | 0 | 875 | 630 | 778 | 8.3 | 31.0 | 94399 | 631 | 2 | 0.0 | 0 |
| graph #0 | 7.1 | 838 | 867 | 719 | 0 | 868 | 620 | 772 | 4.4 | 28.7 | 93702 | 550 | 2 | 0.0 | 0 |
| terminal #0 | 2.6 | 806 | 839 | 687 | 0 | 838 | 588 | 743 | 3.1 | 39.8 | 99356 | 849 | 2 | 0.0 | 1 |
| demo #0 | 6.1 | 847 | 847 | 727 | 0 | 878 | 627 | 799 | 4.5 | 56.4 | 106274 | 1239 | 8 | 0.0 | 0 |
| closed #0 | 0.4 | 855 | 855 | 735 | 0 | 887 | 636 | 807 | 0.5 | 61.5 | 110041 | 1364 | 8 | 0.0 | 0 |
| closed+10s #0 | 10.1 | 747 | 855 | 628 | 0 | 779 | 528 | 678 | 0.7 | 24.5 | 7459 | 287 | 2 | 0.3 | 0 |
| closed+60s #0 | 50.1 | 747 | 748 | 628 | 0 | 779 | 528 | 678 | 0.4 | 24.6 | 7459 | 287 | 2 | 0.2 | 0 |
| lesson-open #1 | 3.4 | 986 | 986 | 866 | 0 | 1018 | 767 | 920 | 4.8 | 172.4 | 107502 | 590 | 2 | 0.0 | 0 |
| lesson-scroll #1 | 3.9 | 859 | 996 | 738 | 0 | 891 | 639 | 794 | 4.7 | 71.2 | 92254 | 597 | 4 | 0.0 | 0 |
| stream #1 | 7.8 | 1220 | 1220 | 1099 | 0 | 1252 | 1000 | 1174 | 10.4 | 234.8 | 95901 | 577 | 2 | 0.0 | 0 |
| switch #1 | 3.5 | 1147 | 1246 | 1026 | 0 | 1178 | 927 | 1103 | 5.0 | 80.4 | 126908 | 1488 | 2 | 0.0 | 0 |
| pdf #1 | 7.4 | 895 | 1202 | 770 | 0 | 926 | 670 | 847 | 7.5 | 33.4 | 96500 | 679 | 2 | 0.0 | 0 |
| graph #1 | 7.0 | 874 | 904 | 754 | 0 | 905 | 654 | 817 | 4.1 | 31.2 | 96161 | 598 | 2 | 0.1 | 0 |
| terminal #1 | 2.2 | 837 | 876 | 717 | 0 | 868 | 617 | 781 | 2.9 | 33.8 | 96664 | 598 | 2 | 0.1 | 1 |
| demo #1 | 6.4 | 861 | 861 | 741 | 0 | 893 | 642 | 821 | 4.5 | 49.3 | 103534 | 988 | 8 | 0.0 | 0 |
| closed #1 | 0.3 | 871 | 871 | 751 | 0 | 902 | 651 | 830 | 0.4 | 54.2 | 107301 | 1113 | 8 | n/a | n/a |
| closed+10s #1 | 10.1 | 773 | 871 | 653 | 0 | 805 | 554 | 713 | 0.7 | 26.1 | 7485 | 287 | 2 | 0.1 | 0 |
| closed+60s #1 | 50.1 | 773 | 774 | 653 | 0 | 804 | 554 | 713 | 0.4 | 26.1 | 7485 | 287 | 2 | 0.2 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 |
| --- | --- | --- | --- |
| launcher | 30 (1) | 30 (1) | 30 (1) |
| main | 423 (1) | 469 (1) | 474 (1) |
| renderer | 134 (1) | 223 (1) | 244 (1) |
| terminal | – | 1 (1) | 1 (1) |
| zygote | 55 (3) | 55 (3) | 55 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 73 | 17 | 70 | 96 |
| keydown → next paint | 168 | 14 | 24 | 41 |
| demo_build | 2 | 2381 | 2466 | 2466 |
| graph_open | 2 | 291 | 499 | 499 |
| lesson_open | 2 | 504 | 817 | 817 |
| pdf_open | 2 | 599 | 710 | 710 |
| switch | 36 | 138 | 325 | 369 |
| terminal_open | 2 | 99 | 383 | 383 |
| terminal_print | 2 | 161 | 178 | 178 |
| terminal_return | 2 | 104 | 105 | 105 |
| ttft | 2 | 887 | 1022 | 1022 |
| graph_pan_zoom frame gap | 464 | 17 | 17 | 117 |
| lesson_scroll frame gap | 407 | 17 | 17 | 133 |
| pdf_scroll frame gap | 321 | 17 | 33 | 233 |
| stream frame gap | 288 | 17 | 67 | 700 |
| terminal_print frame gap | 21 | 17 | 50 | 50 |
| long tasks | 92 | 70 | 423 | 684 |

## Renderers

- pid 1123209 (seccomp filter): http://127.0.0.1:42553/, http://127.0.0.1:42553/session/b33d721714d04c3a9c2f02dd25ec3b88, http://127.0.0.1:42553/session/dad89cce1c5343369bfcf61baeb18a68
- pid 1123820 (seccomp filter): verstehen-demo:page
- pid 1124795 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.19, 'other_cores_mean': 0.11, 'cpu_pressure_percent': 0.3, 'load_max': 1.138671875}`

| fact | value |
| --- | --- |
| revision | `306e65e078c22c6ecf26de2f5a09d6721109a9d7` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 4503120, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5310176}` |
| load | `[0.48, 0.85, 1.32]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Charging', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.82 s; 0 survivors.


Sampler: 451 samples, 17.288 CPU s. Log errors: 0; page errors: 0.
