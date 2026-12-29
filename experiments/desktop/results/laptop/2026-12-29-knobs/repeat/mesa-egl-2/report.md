# qt-mesa-egl · 2026-12-29T15:24:26+0100

## Headline

| metric | value |
| --- | --- |
| startup window ms | 887.0 |
| startup healthy ms | 2671.0 |
| startup navigated ms | 2758.0 |
| startup interactive ms | 3774.0 |
| idle PSS MB | 522.2 |
| peak PSS MB | 1130.1 |
| closed PSS MB | 836.0 |
| closed+10s PSS MB | 744.6 |
| closed+60s PSS MB | 744.3 |
| growth first→last cycle PSS MB | 28.1 |
| idle all-in PSS MB | 551.7 |
| peak all-in PSS MB | 1160.8 |
| closed all-in PSS MB | 866.8 |
| closed+10s all-in PSS MB | 775.3 |
| closed+60s all-in PSS MB | 775.1 |
| growth first→last cycle all-in PSS MB | 28.1 |
| idle private MB | 423.6 |
| peak private MB | 1016.0 |
| closed private MB | 726.9 |
| closed+10s private MB | 635.6 |
| closed+60s private MB | 635.4 |
| growth first→last cycle private MB | 28.1 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 322.9 |
| peak RSS−shared MB | 911.8 |
| closed RSS−shared MB | 622.8 |
| closed+10s RSS−shared MB | 531.4 |
| closed+60s RSS−shared MB | 531.2 |
| growth first→last cycle RSS−shared MB | 28.1 |
| idle cgroup MB | 355.7 |
| peak cgroup MB | 988.0 |
| closed cgroup MB | 686.3 |
| closed+10s cgroup MB | 591.0 |
| closed+60s cgroup MB | 590.5 |
| growth first→last cycle cgroup MB | 30.2 |
| idle CPU % | 2.7 |
| app CPU s | 97.0 |
| input→paint p50 ms | 13.8 |
| input→paint p95 ms | 30.5 |
| demo_build median ms | 2333.8 |
| graph_open median ms | 314.2 |
| lesson_open median ms | 614.0 |
| pdf_open median ms | 584.0 |
| switch median ms | 142.6 |
| terminal_open median ms | 250.9 |
| terminal_print median ms | 159.4 |
| terminal_return median ms | 104.5 |
| ttft median ms | 863.6 |
| switch p95 ms | 256.1 |
| graph_pan_zoom frame gap p95 ms | 16.8 |
| graph_pan_zoom frame gap max ms | 100.0 |
| lesson_scroll frame gap p95 ms | 33.2 |
| lesson_scroll frame gap max ms | 150.0 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 183.3 |
| stream frame gap p95 ms | 50.0 |
| stream frame gap max ms | 783.2 |
| terminal_print frame gap p95 ms | 50.0 |
| terminal_print frame gap max ms | 50.0 |
| long tasks total ms | 9567.0 |
| JS heap after close MB | 26.1 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 20.0 | 522 | 530 | 424 | 0 | 552 | 323 | 356 | 0.5 | 11.1 | 2235 | 177 | 2 | 0.2 | 0 |
| lesson-open #0 | 4.0 | 748 | 748 | 647 | 0 | 778 | 546 | 585 | 6.3 | 92.6 | 91448 | 528 | 3 | 0.1 | 0 |
| lesson-scroll #0 | 3.9 | 684 | 766 | 583 | 0 | 714 | 481 | 538 | 4.6 | 66.2 | 88305 | 528 | 4 | 0.2 | 0 |
| stream #0 | 7.7 | 1021 | 1021 | 919 | 0 | 1051 | 817 | 875 | 10.8 | 228.4 | 93008 | 530 | 3 | 0.2 | 0 |
| switch #0 | 3.5 | 1015 | 1022 | 913 | 0 | 1044 | 810 | 869 | 5.1 | 108.3 | 129224 | 1758 | 2 | 0.0 | 0 |
| pdf #0 | 7.6 | 809 | 1064 | 704 | 0 | 839 | 601 | 664 | 7.4 | 30.4 | 94018 | 631 | 2 | 0.4 | 1 |
| graph #0 | 7.1 | 801 | 830 | 692 | 0 | 830 | 588 | 646 | 4.0 | 28.8 | 93755 | 550 | 2 | 0.3 | 0 |
| terminal #0 | 2.6 | 772 | 803 | 663 | 0 | 803 | 559 | 619 | 3.1 | 40.0 | 99368 | 849 | 2 | 0.3 | 1 |
| demo #0 | 6.3 | 810 | 810 | 701 | 0 | 841 | 597 | 659 | 4.7 | 56.7 | 106286 | 1239 | 8 | 0.4 | 1 |
| closed #0 | 0.4 | 819 | 819 | 710 | 0 | 850 | 606 | 668 | 0.4 | 61.8 | 110053 | 1364 | 8 | 0.0 | 0 |
| closed+10s #0 | 10.0 | 716 | 819 | 607 | 0 | 747 | 503 | 560 | 0.7 | 24.5 | 7456 | 287 | 2 | 0.5 | 0 |
| closed+60s #0 | 50.0 | 716 | 716 | 607 | 0 | 747 | 503 | 560 | 0.3 | 24.6 | 7456 | 287 | 2 | 0.4 | 0 |
| lesson-open #1 | 3.3 | 942 | 942 | 833 | 0 | 973 | 729 | 789 | 4.7 | 172.1 | 107469 | 590 | 2 | 0.2 | 0 |
| lesson-scroll #1 | 3.9 | 826 | 956 | 716 | 0 | 857 | 612 | 673 | 4.6 | 72.0 | 92248 | 597 | 4 | 0.3 | 1 |
| stream #1 | 7.0 | 1076 | 1076 | 966 | 0 | 1107 | 862 | 937 | 9.5 | 241.7 | 95709 | 577 | 2 | 0.4 | 0 |
| switch #1 | 3.4 | 1085 | 1093 | 975 | 0 | 1116 | 871 | 948 | 5.0 | 88.0 | 127882 | 1590 | 2 | 0.1 | 1 |
| pdf #1 | 7.4 | 864 | 1130 | 750 | 0 | 895 | 646 | 724 | 7.5 | 33.7 | 96497 | 679 | 2 | 0.3 | 1 |
| graph #1 | 6.8 | 842 | 870 | 733 | 0 | 873 | 629 | 693 | 3.4 | 37.2 | 97154 | 634 | 2 | 0.5 | 0 |
| terminal #1 | 2.3 | 808 | 844 | 699 | 0 | 839 | 595 | 659 | 2.9 | 33.2 | 96500 | 598 | 2 | 0.4 | 1 |
| demo #1 | 6.2 | 828 | 828 | 719 | 0 | 858 | 614 | 678 | 4.5 | 49.2 | 103370 | 988 | 8 | 0.5 | 1 |
| closed #1 | 0.4 | 836 | 836 | 727 | 0 | 867 | 623 | 686 | 0.5 | 54.1 | 107137 | 1113 | 8 | 0.0 | 0 |
| closed+10s #1 | 10.0 | 745 | 836 | 636 | 0 | 775 | 531 | 591 | 0.6 | 26.1 | 7482 | 287 | 2 | 0.5 | 0 |
| closed+60s #1 | 50.0 | 744 | 745 | 635 | 0 | 775 | 531 | 590 | 0.4 | 26.1 | 7482 | 287 | 2 | 0.5 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 |
| --- | --- | --- | --- |
| launcher | 30 (1) | 30 (1) | 30 (1) |
| main | 349 (1) | 386 (1) | 389 (1) |
| renderer | 132 (1) | 289 (1) | 314 (1) |
| terminal | – | 1 (1) | 1 (1) |
| zygote | 42 (3) | 42 (3) | 42 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 73 | 17 | 68 | 118 |
| keydown → next paint | 168 | 14 | 23 | 56 |
| demo_build | 2 | 2305 | 2363 | 2363 |
| graph_open | 2 | 266 | 362 | 362 |
| lesson_open | 2 | 518 | 710 | 710 |
| pdf_open | 2 | 522 | 646 | 646 |
| switch | 36 | 142 | 256 | 416 |
| terminal_open | 2 | 138 | 364 | 364 |
| terminal_print | 2 | 158 | 160 | 160 |
| terminal_return | 2 | 104 | 105 | 105 |
| ttft | 2 | 842 | 885 | 885 |
| graph_pan_zoom frame gap | 469 | 17 | 17 | 100 |
| lesson_scroll frame gap | 402 | 17 | 33 | 150 |
| pdf_scroll frame gap | 308 | 17 | 33 | 183 |
| stream frame gap | 289 | 17 | 50 | 783 |
| terminal_print frame gap | 21 | 17 | 50 | 50 |
| long tasks | 88 | 69 | 354 | 780 |

## Renderers

- pid 1138602 (seccomp filter): http://127.0.0.1:39083/, http://127.0.0.1:39083/session/9ea5d66d2bf046a5ba99cc630fe9de06, http://127.0.0.1:39083/session/ccb7962da22546deb33b7660638f99fc
- pid 1139210 (seccomp filter): verstehen-demo:page
- pid 1140108 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.15, 'other_cores_mean': 0.37, 'cpu_pressure_percent': 0.4, 'load_max': 2.34716796875}`

| fact | value |
| --- | --- |
| revision | `e8e682d536012ecf8e261aa0deb7d0c4fb391d65` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 4814956, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5142336}` |
| load | `[1.1, 1.42, 1.21]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Full', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.82 s; 0 survivors.


Sampler: 449 samples, 15.711 CPU s. Log errors: 0; page errors: 0.
