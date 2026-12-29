# qt-softgl · 2026-12-29T14:30:07+0100

> **CONTENDED, do not compare timings:** 1.2 other cores during idle #0; 1.2 other cores during stream #0.

> Diagnostic run: screenshots or heap snapshots perturb memory and timing.

## Headline

| metric | value |
| --- | --- |
| startup window ms | 991.0 |
| startup healthy ms | 3090.0 |
| startup navigated ms | 3116.0 |
| startup interactive ms | 4065.0 |
| idle PSS MB | 671.5 |
| peak PSS MB | 1467.1 |
| closed PSS MB | 1108.8 |
| closed+8s PSS MB | 971.1 |
| closed+20s PSS MB | 971.2 |
| growth first→last cycle PSS MB | 80.9 |
| idle all-in PSS MB | 697.5 |
| peak all-in PSS MB | 1494.5 |
| closed all-in PSS MB | 1136.1 |
| closed+8s all-in PSS MB | 998.5 |
| closed+20s all-in PSS MB | 998.5 |
| growth first→last cycle all-in PSS MB | 80.9 |
| idle private MB | 551.5 |
| peak private MB | 1255.8 |
| closed private MB | 919.6 |
| closed+8s private MB | 829.9 |
| closed+20s private MB | 829.9 |
| growth first→last cycle private MB | 80.6 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+8s SwapPss MB | 0.0 |
| closed+20s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 423.2 |
| peak RSS−shared MB | 1071.8 |
| closed RSS−shared MB | 784.9 |
| closed+8s RSS−shared MB | 696.9 |
| closed+20s RSS−shared MB | 696.9 |
| growth first→last cycle RSS−shared MB | 79.3 |
| idle cgroup MB | 597.4 |
| peak cgroup MB | 1418.7 |
| closed cgroup MB | 1066.9 |
| closed+8s cgroup MB | 927.6 |
| closed+20s cgroup MB | 927.7 |
| growth first→last cycle cgroup MB | 85.5 |
| idle CPU % | 9.3 |
| app CPU s | 312.5 |
| input→paint p50 ms | 13.2 |
| input→paint p95 ms | 57.5 |
| demo_build median ms | 2430.8 |
| graph_open median ms | 299.4 |
| lesson_open median ms | 689.5 |
| pdf_open median ms | 611.0 |
| switch median ms | 174.1 |
| terminal_open median ms | 287.5 |
| terminal_print median ms | 165.7 |
| terminal_return median ms | 125.1 |
| ttft median ms | 1216.5 |
| switch p95 ms | 354.7 |
| graph_pan_zoom frame gap p95 ms | 33.3 |
| graph_pan_zoom frame gap max ms | 116.7 |
| lesson_scroll frame gap p95 ms | 66.7 |
| lesson_scroll frame gap max ms | 266.7 |
| pdf_scroll frame gap p95 ms | 66.6 |
| pdf_scroll frame gap max ms | 333.3 |
| stream frame gap p95 ms | 150.1 |
| stream frame gap max ms | 750.0 |
| terminal_print frame gap p95 ms | 50.0 |
| terminal_print frame gap max ms | 50.0 |
| long tasks total ms | 11708.0 |
| JS heap after close MB | 26.1 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 10.0 | 671 | 682 | 552 | 0 | 697 | 423 | 597 | 0.9 | 11.1 | 2235 | 177 | 2 | 1.2 | 1 |
| lesson-open #0 | 4.1 | 956 | 956 | 775 | 0 | 982 | 639 | 884 | 9.4 | 87.5 | 91061 | 528 | 3 | 0.1 | 1 |
| lesson-scroll #0 | 6.4 | 894 | 968 | 714 | 0 | 919 | 576 | 811 | 19.7 | 60.4 | 88214 | 528 | 3 | 0.4 | 5 |
| stream #0 | 8.3 | 1199 | 1199 | 1015 | 0 | 1225 | 884 | 1127 | 29.3 | 209.1 | 92236 | 530 | 3 | 1.2 | 8 |
| switch #0 | 4.0 | 1209 | 1229 | 1034 | 0 | 1235 | 904 | 1140 | 16.6 | 80.5 | 124009 | 1486 | 2 | 0.3 | 8 |
| pdf #0 | 8.6 | 1029 | 1330 | 877 | 0 | 1055 | 701 | 982 | 27.6 | 31.9 | 94774 | 631 | 2 | 0.2 | 6 |
| graph #0 | 7.4 | 969 | 1029 | 829 | 0 | 995 | 683 | 916 | 16.5 | 28.8 | 93734 | 550 | 2 | 0.1 | 4 |
| terminal #0 | 2.8 | 942 | 974 | 782 | 0 | 969 | 650 | 895 | 11.3 | 39.7 | 99356 | 849 | 2 | 0.0 | 7 |
| demo #0 | 6.6 | 1023 | 1031 | 844 | 0 | 1051 | 708 | 977 | 22.2 | 56.5 | 106274 | 1239 | 8 | 0.1 | 6 |
| closed #0 | 0.4 | 1040 | 1040 | 859 | 0 | 1068 | 725 | 994 | 1.8 | 61.6 | 110041 | 1364 | 8 | 0.0 | 11 |
| closed+8s #0 | 8.0 | 890 | 1041 | 749 | 0 | 918 | 618 | 843 | 2.1 | 24.5 | 7459 | 287 | 2 | 0.2 | 0 |
| closed+20s #0 | 12.0 | 890 | 890 | 749 | 0 | 918 | 618 | 842 | 0.1 | 24.5 | 7459 | 287 | 2 | 0.7 | 0 |
| lesson-open #1 | 3.4 | 1228 | 1228 | 1056 | 0 | 1255 | 922 | 1177 | 7.9 | 169.4 | 107234 | 590 | 2 | 0.1 | 2 |
| lesson-scroll #1 | 6.3 | 1140 | 1246 | 957 | 0 | 1167 | 821 | 1097 | 18.4 | 74.8 | 92257 | 604 | 5 | 0.8 | 6 |
| stream #1 | 7.0 | 1313 | 1313 | 1133 | 0 | 1341 | 998 | 1270 | 26.3 | 206.7 | 95039 | 577 | 2 | 0.4 | 7 |
| switch #1 | 4.0 | 1364 | 1368 | 1189 | 0 | 1391 | 1056 | 1322 | 16.8 | 52.7 | 114414 | 1116 | 2 | 0.2 | 9 |
| pdf #1 | 8.0 | 1157 | 1467 | 1003 | 0 | 1185 | 826 | 1137 | 25.1 | 34.4 | 99691 | 701 | 2 | 0.2 | 6 |
| graph #1 | 7.2 | 1127 | 1148 | 965 | 0 | 1154 | 814 | 1097 | 15.3 | 37.1 | 97157 | 634 | 2 | 0.4 | 5 |
| terminal #1 | 2.6 | 1070 | 1119 | 909 | 0 | 1097 | 776 | 1031 | 10.4 | 32.6 | 96339 | 598 | 2 | 0.0 | 7 |
| demo #1 | 6.4 | 1100 | 1144 | 925 | 0 | 1127 | 776 | 1065 | 21.7 | 48.7 | 103209 | 988 | 8 | 0.0 | 6 |
| closed #1 | 0.5 | 1109 | 1109 | 920 | 0 | 1136 | 785 | 1067 | 1.9 | 53.6 | 106976 | 1113 | 8 | 1.8 | 16 |
| closed+8s #1 | 8.1 | 971 | 1109 | 830 | 0 | 998 | 697 | 928 | 1.9 | 26.1 | 7485 | 287 | 2 | 0.9 | 1 |
| closed+20s #1 | 12.1 | 971 | 971 | 830 | 0 | 998 | 697 | 928 | 0.1 | 26.1 | 7485 | 287 | 2 | 0.4 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+20s #0 | closed+20s #1 |
| --- | --- | --- | --- |
| launcher | 26 (1) | 26 (1) | 26 (1) |
| main | 501 (1) | 553 (1) | 577 (1) |
| renderer | 129 (1) | 296 (1) | 353 (1) |
| terminal | – | 1 (1) | 1 (1) |
| zygote | 42 (3) | 42 (3) | 42 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 73 | 14 | 83 | 105 |
| keydown → next paint | 168 | 13 | 47 | 91 |
| demo_build | 2 | 2387 | 2475 | 2475 |
| graph_open | 2 | 225 | 373 | 373 |
| lesson_open | 2 | 550 | 829 | 829 |
| pdf_open | 2 | 524 | 698 | 698 |
| switch | 36 | 173 | 355 | 409 |
| terminal_open | 2 | 191 | 384 | 384 |
| terminal_print | 2 | 142 | 190 | 190 |
| terminal_return | 2 | 120 | 131 | 131 |
| ttft | 2 | 1150 | 1284 | 1284 |
| graph_pan_zoom frame gap | 455 | 17 | 33 | 117 |
| lesson_scroll frame gap | 332 | 33 | 67 | 267 |
| pdf_scroll frame gap | 334 | 17 | 67 | 333 |
| stream frame gap | 123 | 50 | 150 | 750 |
| terminal_print frame gap | 21 | 17 | 50 | 50 |
| long tasks | 100 | 77 | 369 | 750 |

## Renderers

- pid 1101872 (seccomp filter): http://127.0.0.1:38125/, http://127.0.0.1:38125/session/4020a4931cc44ae082e1a58f26a11ec5, http://127.0.0.1:38125/session/692510f0c34040f7abc7fae2d776d925
- pid 1102534 (seccomp filter): verstehen-demo:page
- pid 1103380 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': True, 'reasons': ['1.2 other cores during idle #0', '1.2 other cores during stream #0'], 'cores_before': 0.22, 'other_cores_mean': 0.47, 'cpu_pressure_percent': 4.0, 'load_max': 5.52197265625}`

| fact | value |
| --- | --- |
| revision | `0497871b8b864579b73da616649e2d077744491a` |
| dirty | `False` |
| python | `3.14.10` |
| engine | `Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) QtWebEngine/6.140.0 Chrome/140.0.0.0 Safari/537.36` |
| compositor | `wayland` |
| gpu_renderer | `` |
| gpu_accelerated | `False` |
| width | `1920` |
| height | `1080` |
| scale | `1` |
| cpus | `12` |
| kernel | `7.3.11-arch1-2` |
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 4460028, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5781480}` |
| load | `[2.57, 1.97, 1.65]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Charging', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.83 s; 0 survivors.


Sampler: 302 samples, 12.757 CPU s. Log errors: 0; page errors: 0.
