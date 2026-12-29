# qt · 2026-12-29T13:55:57+0100

> Diagnostic run: screenshots or heap snapshots perturb memory and timing.

## Headline

| metric | value |
| --- | --- |
| startup window ms | 806.0 |
| startup healthy ms | 2569.0 |
| startup navigated ms | 2636.0 |
| startup interactive ms | 3601.0 |
| idle PSS MB | 542.8 |
| peak PSS MB | 1101.9 |
| closed PSS MB | 836.9 |
| closed+10s PSS MB | 730.3 |
| closed+60s PSS MB | 736.5 |
| idle all-in PSS MB | 571.3 |
| peak all-in PSS MB | 1130.4 |
| closed all-in PSS MB | 866.7 |
| closed+10s all-in PSS MB | 760.1 |
| closed+60s all-in PSS MB | 766.3 |
| idle private MB | 439.0 |
| peak private MB | 991.1 |
| closed private MB | 722.7 |
| closed+10s private MB | 616.1 |
| closed+60s private MB | 616.1 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| idle RSS−shared MB | 330.6 |
| peak RSS−shared MB | 879.4 |
| closed RSS−shared MB | 609.7 |
| closed+10s RSS−shared MB | 503.2 |
| closed+60s RSS−shared MB | 503.0 |
| idle cgroup MB | 361.4 |
| peak cgroup MB | 943.0 |
| closed cgroup MB | 689.6 |
| closed+10s cgroup MB | 567.7 |
| closed+60s cgroup MB | 563.2 |
| idle CPU % | 12.8 |
| app CPU s | 57.4 |
| input→paint p50 ms | 13.1 |
| input→paint p95 ms | 33.6 |
| demo_build median ms | 2327.5 |
| graph_open median ms | 460.7 |
| lesson_open median ms | 706.6 |
| pdf_open median ms | 711.0 |
| switch median ms | 148.3 |
| terminal_open median ms | 335.0 |
| terminal_print median ms | 185.4 |
| terminal_return median ms | 107.5 |
| ttft median ms | 962.3 |
| switch p95 ms | 263.9 |
| graph_pan_zoom frame gap p95 ms | 16.7 |
| graph_pan_zoom frame gap max ms | 99.9 |
| lesson_scroll frame gap p95 ms | 16.8 |
| lesson_scroll frame gap max ms | 133.3 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 266.7 |
| stream frame gap p95 ms | 50.0 |
| stream frame gap max ms | 716.6 |
| terminal_print frame gap p95 ms | 50.0 |
| terminal_print frame gap max ms | 50.0 |
| long tasks total ms | 5259.0 |
| JS heap after close MB | 24.5 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 5.1 | 535 | 543 | 432 | 0 | 564 | 323 | 355 | 0.6 | 11.1 | 2136 | 171 | 2 | 0.1 | 0 |
| lesson-open #0 | 4.0 | 756 | 756 | 649 | 0 | 784 | 540 | 579 | 6.9 | 86.5 | 90745 | 522 | 3 | 0.0 | 0 |
| lesson-scroll #0 | 3.8 | 688 | 777 | 581 | 0 | 716 | 471 | 527 | 5.1 | 59.2 | 88205 | 522 | 3 | 0.0 | 0 |
| stream #0 | 7.9 | 1019 | 1027 | 912 | 0 | 1047 | 801 | 860 | 11.4 | 63.0 | 90555 | 515 | 2 | 0.0 | 0 |
| switch #0 | 3.5 | 1027 | 1027 | 920 | 0 | 1056 | 809 | 869 | 5.3 | 144.7 | 129625 | 1754 | 2 | 0.0 | 0 |
| pdf #0 | 8.1 | 832 | 1102 | 721 | 0 | 860 | 609 | 676 | 8.6 | 30.9 | 94174 | 625 | 2 | 0.0 | 0 |
| graph #0 | 7.3 | 815 | 859 | 701 | 0 | 843 | 589 | 651 | 4.7 | 28.8 | 93659 | 544 | 2 | 0.0 | 0 |
| terminal #0 | 2.6 | 786 | 815 | 672 | 0 | 816 | 560 | 624 | 3.3 | 39.5 | 99153 | 843 | 2 | 0.0 | 0 |
| demo #0 | 6.4 | 827 | 827 | 713 | 0 | 857 | 600 | 685 | 4.7 | 56.0 | 106027 | 1231 | 8 | 0.0 | 0 |
| closed #0 | 0.4 | 837 | 837 | 723 | 0 | 867 | 610 | 690 | 0.7 | 61.2 | 109838 | 1358 | 8 | 0.0 | 0 |
| closed+10s #0 | 10.0 | 730 | 845 | 616 | 0 | 760 | 503 | 568 | 0.9 | 24.5 | 7360 | 281 | 2 | 0.1 | 0 |
| closed+60s #0 | 50.0 | 737 | 737 | 616 | 0 | 766 | 503 | 563 | 0.4 | 24.5 | 7360 | 281 | 2 | 0.4 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 |
| --- | --- | --- |
| launcher | 29 (1) | 29 (1) |
| main | 371 (1) | 415 (1) |
| renderer | 123 (1) | 280 (1) |
| terminal | – | 1 (1) |
| zygote | 42 (3) | 42 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 37 | 17 | 53 | 75 |
| keydown → next paint | 84 | 13 | 21 | 34 |
| demo_build | 1 | 2328 | 2328 | 2328 |
| graph_open | 1 | 461 | 461 | 461 |
| lesson_open | 1 | 707 | 707 | 707 |
| pdf_open | 1 | 711 | 711 | 711 |
| switch | 18 | 146 | 264 | 264 |
| terminal_open | 1 | 335 | 335 | 335 |
| terminal_print | 1 | 185 | 185 | 185 |
| terminal_return | 1 | 108 | 108 | 108 |
| ttft | 1 | 962 | 962 | 962 |
| graph_pan_zoom frame gap | 230 | 17 | 17 | 100 |
| lesson_scroll frame gap | 200 | 17 | 17 | 133 |
| pdf_scroll frame gap | 153 | 17 | 33 | 267 |
| stream frame gap | 156 | 17 | 50 | 717 |
| terminal_print frame gap | 11 | 17 | 50 | 50 |
| long tasks | 43 | 73 | 401 | 710 |

## Renderers

- pid 1079415 (seccomp filter): http://127.0.0.1:45769/, http://127.0.0.1:45769/session/5f5f377254a94bfca88ed5e8c9d2c797
- pid 1079889 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.16, 'other_cores_mean': 0.17, 'cpu_pressure_percent': 0.3, 'load_max': 2.51318359375}`

| fact | value |
| --- | --- |
| revision | `f7ce6dc7d9c29d525c301f17a4919ff07735bb9b` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 5032088, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5518296}` |
| load | `[1.46, 1.58, 1.4]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Charging', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.83 s; 0 survivors.


Sampler: 226 samples, 8.624 CPU s. Log errors: 0; page errors: 0.
