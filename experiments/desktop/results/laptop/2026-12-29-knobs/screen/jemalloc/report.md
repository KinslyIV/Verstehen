# qt-jemalloc · 2026-12-29T15:03:54+0100

## Headline

| metric | value |
| --- | --- |
| startup window ms | 821.0 |
| startup healthy ms | 2563.0 |
| startup navigated ms | 2630.0 |
| startup interactive ms | 3596.0 |
| idle PSS MB | 681.9 |
| peak PSS MB | 1292.7 |
| closed PSS MB | 912.6 |
| closed+10s PSS MB | 853.9 |
| closed+60s PSS MB | 854.6 |
| growth first→last cycle PSS MB | 65.6 |
| idle all-in PSS MB | 720.0 |
| peak all-in PSS MB | 1332.0 |
| closed all-in PSS MB | 951.6 |
| closed+10s all-in PSS MB | 892.8 |
| closed+60s all-in PSS MB | 893.4 |
| growth first→last cycle all-in PSS MB | 65.2 |
| idle private MB | 574.1 |
| peak private MB | 1173.5 |
| closed private MB | 794.3 |
| closed+10s private MB | 735.7 |
| closed+60s private MB | 736.6 |
| growth first→last cycle private MB | 65.7 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.1 |
| closed SwapPss MB | 0.1 |
| closed+10s SwapPss MB | 0.1 |
| closed+60s SwapPss MB | 0.1 |
| growth first→last cycle SwapPss MB | 0.1 |
| idle RSS−shared MB | 474.9 |
| peak RSS−shared MB | 1070.2 |
| closed RSS−shared MB | 691.4 |
| closed+10s RSS−shared MB | 632.8 |
| closed+60s RSS−shared MB | 633.8 |
| growth first→last cycle RSS−shared MB | 66.2 |
| idle cgroup MB | 531.5 |
| peak cgroup MB | 1211.0 |
| closed cgroup MB | 824.7 |
| closed+10s cgroup MB | 747.1 |
| closed+60s cgroup MB | 748.0 |
| growth first→last cycle cgroup MB | 59.9 |
| idle CPU % | 2.4 |
| app CPU s | 101.3 |
| input→paint p50 ms | 13.4 |
| input→paint p95 ms | 32.0 |
| demo_build median ms | 2369.2 |
| graph_open median ms | 371.4 |
| lesson_open median ms | 611.5 |
| pdf_open median ms | 594.5 |
| switch median ms | 140.6 |
| terminal_open median ms | 249.1 |
| terminal_print median ms | 139.5 |
| terminal_return median ms | 81.8 |
| ttft median ms | 904.2 |
| switch p95 ms | 252.8 |
| graph_pan_zoom frame gap p95 ms | 16.8 |
| graph_pan_zoom frame gap max ms | 100.1 |
| lesson_scroll frame gap p95 ms | 16.8 |
| lesson_scroll frame gap max ms | 133.3 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 233.3 |
| stream frame gap p95 ms | 83.3 |
| stream frame gap max ms | 699.9 |
| terminal_print frame gap p95 ms | 50.0 |
| terminal_print frame gap max ms | 50.0 |
| long tasks total ms | 10077.0 |
| JS heap after close MB | 32.2 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 20.1 | 682 | 701 | 574 | 0 | 720 | 475 | 532 | 0.5 | 11.1 | 2235 | 177 | 2 | 0.2 | 0 |
| lesson-open #0 | 3.9 | 898 | 898 | 788 | 0 | 936 | 688 | 754 | 6.5 | 89.6 | 91115 | 528 | 3 | 0.1 | 0 |
| lesson-scroll #0 | 3.9 | 828 | 913 | 718 | 0 | 867 | 617 | 693 | 4.8 | 59.3 | 88301 | 528 | 3 | 0.0 | 0 |
| stream #0 | 7.7 | 1158 | 1193 | 1048 | 0 | 1196 | 950 | 1043 | 11.0 | 63.2 | 90654 | 521 | 2 | 0.0 | 0 |
| switch #0 | 3.6 | 1105 | 1142 | 994 | 0 | 1143 | 893 | 1015 | 5.1 | 144.1 | 129724 | 1760 | 2 | 0.0 | 0 |
| pdf #0 | 8.1 | 906 | 1187 | 791 | 0 | 944 | 689 | 815 | 8.9 | 31.0 | 94399 | 631 | 2 | 0.0 | 0 |
| graph #0 | 7.1 | 886 | 925 | 768 | 0 | 924 | 666 | 790 | 4.4 | 28.9 | 93759 | 550 | 2 | 0.0 | 0 |
| terminal #0 | 2.5 | 854 | 887 | 736 | 0 | 893 | 633 | 761 | 3.2 | 39.8 | 99309 | 849 | 2 | 0.0 | 0 |
| demo #0 | 6.3 | 895 | 895 | 776 | 0 | 934 | 673 | 817 | 4.5 | 56.3 | 106227 | 1239 | 8 | 0.1 | 0 |
| closed #0 | 0.4 | 904 | 904 | 785 | 0 | 943 | 682 | 826 | 0.5 | 61.5 | 109994 | 1364 | 8 | n/a | n/a |
| closed+10s #0 | 10.1 | 796 | 904 | 677 | 0 | 835 | 574 | 698 | 0.7 | 24.6 | 7459 | 287 | 2 | 0.2 | 0 |
| closed+60s #0 | 50.1 | 789 | 796 | 671 | 0 | 828 | 568 | 688 | 0.4 | 24.6 | 7459 | 287 | 2 | 0.2 | 0 |
| lesson-open #1 | 3.4 | 1038 | 1038 | 920 | 0 | 1078 | 817 | 941 | 4.9 | 172.1 | 107502 | 590 | 2 | 0.0 | 0 |
| lesson-scroll #1 | 3.8 | 906 | 1054 | 787 | 0 | 945 | 684 | 809 | 4.8 | 71.8 | 92269 | 597 | 4 | 0.0 | 0 |
| stream #1 | 7.8 | 1270 | 1270 | 1150 | 0 | 1309 | 1047 | 1188 | 10.7 | 239.4 | 95997 | 577 | 2 | 0.0 | 0 |
| switch #1 | 3.5 | 1188 | 1293 | 1069 | 0 | 1227 | 965 | 1115 | 4.8 | 85.3 | 127518 | 1590 | 2 | 0.0 | 0 |
| pdf #1 | 7.3 | 956 | 1246 | 833 | 0 | 995 | 730 | 874 | 7.3 | 33.7 | 96500 | 679 | 2 | 0.1 | 0 |
| graph #1 | 6.9 | 912 | 950 | 794 | 0 | 951 | 691 | 810 | 3.6 | 37.2 | 97157 | 634 | 2 | 0.2 | 0 |
| terminal #1 | 2.2 | 878 | 915 | 760 | 0 | 917 | 657 | 774 | 3.1 | 33.6 | 96621 | 598 | 2 | 0.0 | 1 |
| demo #1 | 6.2 | 903 | 906 | 785 | 0 | 942 | 682 | 816 | 4.6 | 49.4 | 103491 | 988 | 8 | 0.0 | 0 |
| closed #1 | 0.4 | 913 | 913 | 794 | 0 | 952 | 691 | 825 | 0.5 | 54.4 | 107258 | 1113 | 8 | n/a | n/a |
| closed+10s #1 | 10.1 | 854 | 913 | 736 | 0 | 893 | 633 | 747 | 0.9 | 32.1 | 97143 | 613 | 2 | 0.1 | 0 |
| closed+60s #1 | 50.0 | 855 | 855 | 737 | 0 | 893 | 634 | 748 | 0.4 | 32.2 | 97143 | 613 | 2 | 0.2 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 |
| --- | --- | --- | --- |
| launcher | 38 (1) | 38 (1) | 38 (1) |
| main | 495 (1) | 528 (1) | 529 (1) |
| renderer | 138 (1) | 212 (1) | 276 (1) |
| terminal | – | 1 (1) | 1 (1) |
| zygote | 49 (3) | 49 (3) | 49 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 73 | 17 | 60 | 147 |
| keydown → next paint | 168 | 13 | 23 | 35 |
| demo_build | 2 | 2364 | 2374 | 2374 |
| graph_open | 2 | 269 | 474 | 474 |
| lesson_open | 2 | 513 | 710 | 710 |
| pdf_open | 2 | 528 | 661 | 661 |
| switch | 36 | 138 | 253 | 330 |
| terminal_open | 2 | 134 | 364 | 364 |
| terminal_print | 2 | 138 | 142 | 142 |
| terminal_return | 2 | 80 | 83 | 83 |
| ttft | 2 | 885 | 923 | 923 |
| graph_pan_zoom frame gap | 465 | 17 | 17 | 100 |
| lesson_scroll frame gap | 412 | 17 | 17 | 133 |
| pdf_scroll frame gap | 322 | 17 | 33 | 233 |
| stream frame gap | 294 | 17 | 83 | 700 |
| terminal_print frame gap | 18 | 17 | 50 | 50 |
| long tasks | 88 | 69 | 409 | 696 |

## Renderers

- pid 1125918 (seccomp filter): http://127.0.0.1:44729/, http://127.0.0.1:44729/session/7a16b415dac946bd9cf5eafc158523b6, http://127.0.0.1:44729/session/c2dcdf3b0c654bb380a25dc1796e3be1
- pid 1126623 (seccomp filter): verstehen-demo:page
- pid 1127579 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.09, 'other_cores_mean': 0.11, 'cpu_pressure_percent': 0.3, 'load_max': 0.966796875}`

| fact | value |
| --- | --- |
| revision | `33935445ff52081e68957a3e41a5695913747fb0` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 4532240, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5335004}` |
| load | `[0.44, 0.73, 1.15]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Charging', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.84 s; 0 survivors.


Sampler: 449 samples, 17.359 CPU s. Log errors: 0; page errors: 0.
