# qt-mesa-egl · 2026-12-29T14:55:17+0100

## Headline

| metric | value |
| --- | --- |
| startup window ms | 914.0 |
| startup healthy ms | 2902.0 |
| startup navigated ms | 2965.0 |
| startup interactive ms | 3875.0 |
| idle PSS MB | 515.8 |
| peak PSS MB | 1208.6 |
| closed PSS MB | 874.9 |
| closed+10s PSS MB | 772.9 |
| closed+60s PSS MB | 772.7 |
| growth first→last cycle PSS MB | 35.6 |
| idle all-in PSS MB | 541.5 |
| peak all-in PSS MB | 1235.6 |
| closed all-in PSS MB | 901.9 |
| closed+10s all-in PSS MB | 799.9 |
| closed+60s all-in PSS MB | 799.7 |
| growth first→last cycle all-in PSS MB | 35.6 |
| idle private MB | 417.0 |
| peak private MB | 1098.0 |
| closed private MB | 769.1 |
| closed+10s private MB | 667.3 |
| closed+60s private MB | 667.1 |
| growth first→last cycle private MB | 35.5 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 316.4 |
| peak RSS−shared MB | 993.0 |
| closed RSS−shared MB | 665.2 |
| closed+10s RSS−shared MB | 563.4 |
| closed+60s RSS−shared MB | 563.2 |
| growth first→last cycle RSS−shared MB | 35.5 |
| idle cgroup MB | 361.6 |
| peak cgroup MB | 1074.4 |
| closed cgroup MB | 748.3 |
| closed+10s cgroup MB | 627.3 |
| closed+60s cgroup MB | 626.9 |
| growth first→last cycle cgroup MB | 38.2 |
| idle CPU % | 4.2 |
| app CPU s | 103.5 |
| input→paint p50 ms | 14.2 |
| input→paint p95 ms | 28.3 |
| demo_build median ms | 2427.1 |
| graph_open median ms | 348.2 |
| lesson_open median ms | 656.7 |
| pdf_open median ms | 646.5 |
| switch median ms | 147.4 |
| terminal_open median ms | 247.4 |
| terminal_print median ms | 125.0 |
| terminal_return median ms | 93.2 |
| ttft median ms | 999.1 |
| switch p95 ms | 279.7 |
| graph_pan_zoom frame gap p95 ms | 16.8 |
| graph_pan_zoom frame gap max ms | 150.0 |
| lesson_scroll frame gap p95 ms | 16.8 |
| lesson_scroll frame gap max ms | 183.3 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 316.7 |
| stream frame gap p95 ms | 66.7 |
| stream frame gap max ms | 700.0 |
| terminal_print frame gap p95 ms | 33.3 |
| terminal_print frame gap max ms | 33.3 |
| long tasks total ms | 10341.0 |
| JS heap after close MB | 32.3 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 20.0 | 516 | 524 | 417 | 0 | 542 | 316 | 362 | 0.8 | 11.1 | 2235 | 177 | 2 | 0.1 | 0 |
| lesson-open #0 | 3.9 | 740 | 740 | 639 | 0 | 766 | 538 | 591 | 6.6 | 92.0 | 91400 | 528 | 3 | 0.0 | 0 |
| lesson-scroll #0 | 3.8 | 673 | 761 | 571 | 0 | 699 | 468 | 525 | 4.4 | 65.8 | 88290 | 528 | 4 | 0.0 | 0 |
| stream #0 | 8.1 | 1016 | 1016 | 913 | 0 | 1042 | 811 | 882 | 11.5 | 228.0 | 92635 | 530 | 3 | 0.0 | 0 |
| switch #0 | 3.5 | 1012 | 1018 | 909 | 0 | 1037 | 806 | 878 | 5.2 | 99.9 | 129044 | 1660 | 2 | 0.0 | 0 |
| pdf #0 | 7.9 | 806 | 1060 | 699 | 0 | 831 | 596 | 662 | 8.5 | 30.9 | 94273 | 631 | 2 | 0.0 | 0 |
| graph #0 | 7.1 | 790 | 823 | 681 | 0 | 816 | 578 | 641 | 4.4 | 28.7 | 93700 | 550 | 2 | 0.1 | 0 |
| terminal #0 | 2.5 | 762 | 795 | 653 | 0 | 789 | 549 | 614 | 3.1 | 39.9 | 99370 | 849 | 2 | 0.0 | 0 |
| demo #0 | 6.3 | 800 | 800 | 691 | 0 | 827 | 587 | 667 | 4.7 | 56.6 | 106288 | 1239 | 8 | 0.0 | 0 |
| closed #0 | 0.4 | 809 | 809 | 700 | 0 | 836 | 596 | 675 | 0.5 | 61.8 | 110055 | 1364 | 8 | n/a | n/a |
| closed+10s #0 | 10.0 | 741 | 809 | 632 | 0 | 768 | 528 | 587 | 0.9 | 30.5 | 94986 | 611 | 2 | 0.2 | 0 |
| closed+60s #0 | 50.0 | 737 | 741 | 632 | 0 | 764 | 528 | 589 | 0.4 | 30.5 | 94986 | 611 | 2 | 0.2 | 0 |
| lesson-open #1 | 3.4 | 949 | 949 | 844 | 0 | 976 | 740 | 803 | 5.2 | 164.1 | 192930 | 914 | 2 | 0.0 | 0 |
| lesson-scroll #1 | 3.8 | 856 | 966 | 749 | 0 | 883 | 645 | 709 | 4.6 | 78.3 | 179802 | 921 | 4 | 0.0 | 0 |
| stream #1 | 7.8 | 1112 | 1112 | 1005 | 0 | 1139 | 901 | 982 | 10.8 | 241.4 | 183327 | 901 | 2 | 0.0 | 0 |
| switch #1 | 3.7 | 1156 | 1166 | 1050 | 0 | 1183 | 946 | 1026 | 5.2 | 68.1 | 203361 | 1542 | 2 | 0.0 | 0 |
| pdf #1 | 7.5 | 890 | 1209 | 780 | 0 | 917 | 676 | 755 | 7.7 | 39.7 | 184027 | 1003 | 2 | 0.0 | 0 |
| graph #1 | 6.8 | 867 | 897 | 762 | 0 | 894 | 658 | 725 | 4.2 | 43.3 | 184684 | 958 | 2 | 0.0 | 0 |
| terminal #1 | 2.3 | 835 | 872 | 729 | 0 | 862 | 625 | 693 | 2.9 | 46.8 | 188964 | 1175 | 2 | 0.0 | 0 |
| demo #1 | 6.3 | 866 | 866 | 760 | 0 | 893 | 656 | 739 | 4.7 | 62.6 | 195834 | 1565 | 8 | 0.0 | 0 |
| closed #1 | 0.4 | 875 | 875 | 769 | 0 | 902 | 665 | 748 | 0.5 | 67.5 | 199601 | 1690 | 8 | n/a | n/a |
| closed+10s #1 | 10.1 | 773 | 875 | 667 | 0 | 800 | 563 | 627 | 0.9 | 32.2 | 95012 | 611 | 2 | 0.2 | 0 |
| closed+60s #1 | 50.1 | 773 | 773 | 667 | 0 | 800 | 563 | 627 | 0.4 | 32.3 | 95012 | 611 | 2 | 0.1 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 |
| --- | --- | --- | --- |
| launcher | 26 (1) | 26 (1) | 26 (1) |
| main | 350 (1) | 381 (1) | 385 (1) |
| renderer | 124 (1) | 314 (1) | 346 (1) |
| terminal | – | 1 (1) | 1 (1) |
| zygote | 42 (3) | 42 (3) | 42 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 73 | 18 | 52 | 95 |
| keydown → next paint | 168 | 14 | 23 | 63 |
| demo_build | 2 | 2369 | 2485 | 2485 |
| graph_open | 2 | 267 | 430 | 430 |
| lesson_open | 2 | 525 | 788 | 788 |
| pdf_open | 2 | 618 | 674 | 674 |
| switch | 36 | 147 | 280 | 347 |
| terminal_open | 2 | 163 | 332 | 332 |
| terminal_print | 2 | 107 | 143 | 143 |
| terminal_return | 2 | 82 | 105 | 105 |
| ttft | 2 | 950 | 1048 | 1048 |
| graph_pan_zoom frame gap | 457 | 17 | 17 | 150 |
| lesson_scroll frame gap | 404 | 17 | 17 | 183 |
| pdf_scroll frame gap | 317 | 17 | 33 | 317 |
| stream frame gap | 287 | 17 | 67 | 700 |
| terminal_print frame gap | 17 | 17 | 33 | 33 |
| long tasks | 85 | 71 | 402 | 684 |

## Renderers

- pid 1120646 (seccomp filter): http://127.0.0.1:45827/, http://127.0.0.1:45827/session/019718ac43a445149b0e37acb684569f, http://127.0.0.1:45827/session/926781130de249c99b8c6ad041d0877f
- pid 1121272 (seccomp filter): verstehen-demo:page
- pid 1122203 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.19, 'other_cores_mean': 0.09, 'cpu_pressure_percent': 0.3, 'load_max': 0.9482421875}`

| fact | value |
| --- | --- |
| revision | `a1d812d15a7132266efc38044fbe6cbbb772fbe9` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 4669448, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5332932}` |
| load | `[0.68, 1.2, 1.55]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Charging', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.83 s; 0 survivors.


Sampler: 450 samples, 17.127 CPU s. Log errors: 0; page errors: 0.
