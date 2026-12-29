# qt · 2026-12-29T12:30:45+0000

> PSS incomplete: `chrome-sandbox` (pid 425107, zygote, 0.1 MB RSS−shared) is unreadable and is **not** in the PSS totals.

## Headline

| metric | value |
| --- | --- |
| startup window ms | 613.0 |
| startup healthy ms | 3198.0 |
| startup navigated ms | 3287.0 |
| startup interactive ms | 4533.0 |
| idle PSS MB | 582.3 |
| peak PSS MB | 1324.7 |
| closed PSS MB | 978.6 |
| closed+8s PSS MB | 862.7 |
| closed+20s PSS MB | 862.0 |
| growth first→last cycle PSS MB | 40.8 |
| idle all-in PSS MB | 596.2 |
| peak all-in PSS MB | 1338.9 |
| closed all-in PSS MB | 992.7 |
| closed+8s all-in PSS MB | 876.9 |
| closed+20s all-in PSS MB | 876.1 |
| growth first→last cycle all-in PSS MB | 40.8 |
| idle private MB | 475.7 |
| peak private MB | 1176.5 |
| closed private MB | 837.4 |
| closed+8s private MB | 746.6 |
| closed+20s private MB | 746.1 |
| growth first→last cycle private MB | 40.9 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+8s SwapPss MB | 0.0 |
| closed+20s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 358.2 |
| peak RSS−shared MB | 1029.3 |
| closed RSS−shared MB | 713.8 |
| closed+8s RSS−shared MB | 624.2 |
| closed+20s RSS−shared MB | 623.4 |
| growth first→last cycle RSS−shared MB | 39.7 |
| idle cgroup MB | 381.6 |
| peak cgroup MB | 1127.6 |
| closed cgroup MB | 782.8 |
| closed+8s cgroup MB | 666.3 |
| closed+20s cgroup MB | 665.5 |
| growth first→last cycle cgroup MB | 42.8 |
| idle CPU % | 4.9 |
| app CPU s | 225.9 |
| input→paint p50 ms | 12.9 |
| input→paint p95 ms | 50.1 |
| demo_build median ms | 3282.4 |
| graph_open median ms | 483.0 |
| lesson_open median ms | 998.8 |
| pdf_open median ms | 891.7 |
| switch median ms | 307.2 |
| terminal_open median ms | 450.9 |
| terminal_print median ms | 194.8 |
| terminal_return median ms | 191.1 |
| ttft median ms | 2582.2 |
| switch p95 ms | 448.4 |
| graph_pan_zoom frame gap p95 ms | 33.4 |
| graph_pan_zoom frame gap max ms | 216.7 |
| lesson_scroll frame gap p95 ms | 66.6 |
| lesson_scroll frame gap max ms | 466.7 |
| pdf_scroll frame gap p95 ms | 66.7 |
| pdf_scroll frame gap max ms | 616.7 |
| stream frame gap p95 ms | 766.5 |
| stream frame gap max ms | 1183.4 |
| terminal_print frame gap p95 ms | 33.4 |
| terminal_print frame gap max ms | 116.7 |
| long tasks total ms | 22630.0 |
| JS heap after close MB | 32.2 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 15.0 | 582 | 594 | 476 | 0 | 596 | 358 | 382 | 0.7 | 11.1 | 2235 | 177 | 2 | 0.3 | 2 |
| lesson-open #0 | 5.1 | 815 | 815 | 687 | 0 | 829 | 566 | 615 | 8.7 | 90.5 | 91382 | 521 | 2 | 0.1 | 6 |
| lesson-scroll #0 | 6.4 | 755 | 818 | 623 | 0 | 769 | 503 | 553 | 14.0 | 62.4 | 88240 | 528 | 4 | 0.0 | 14 |
| stream #0 | 9.0 | 996 | 996 | 866 | 0 | 1010 | 746 | 795 | 20.8 | 150.6 | 91704 | 523 | 2 | 0.1 | 19 |
| switch #0 | 5.6 | 1096 | 1096 | 971 | 0 | 1110 | 851 | 894 | 13.6 | 230.2 | 130774 | 1762 | 2 | 0.1 | 20 |
| pdf #0 | 8.7 | 920 | 1169 | 789 | 0 | 934 | 650 | 734 | 17.4 | 31.9 | 94771 | 631 | 2 | 0.2 | 17 |
| graph #0 | 8.0 | 823 | 916 | 693 | 0 | 837 | 566 | 626 | 11.2 | 34.2 | 94651 | 586 | 2 | 0.1 | 12 |
| terminal #0 | 3.4 | 842 | 842 | 716 | 0 | 856 | 595 | 646 | 8.3 | 41.9 | 99923 | 895 | 2 | 0.0 | 20 |
| demo #0 | 7.9 | 906 | 916 | 771 | 0 | 920 | 647 | 708 | 16.6 | 59.1 | 106839 | 1287 | 8 | 0.1 | 19 |
| closed #0 | 0.6 | 915 | 915 | 778 | 0 | 929 | 656 | 717 | 1.4 | 64.2 | 110606 | 1412 | 8 | 0.0 | 12 |
| closed+8s #0 | 8.0 | 821 | 915 | 705 | 0 | 835 | 584 | 623 | 1.2 | 30.4 | 94926 | 611 | 2 | 0.1 | 1 |
| closed+20s #0 | 12.1 | 821 | 821 | 705 | 0 | 835 | 584 | 623 | 0.1 | 30.4 | 94926 | 611 | 2 | 0.1 | 1 |
| lesson-open #1 | 4.3 | 1029 | 1029 | 904 | 0 | 1043 | 783 | 831 | 6.9 | 163.2 | 192919 | 914 | 2 | 0.0 | 3 |
| lesson-scroll #1 | 5.8 | 962 | 1046 | 826 | 0 | 976 | 703 | 763 | 11.9 | 81.0 | 179718 | 928 | 5 | 0.0 | 12 |
| stream #1 | 7.9 | 1074 | 1074 | 941 | 0 | 1088 | 818 | 875 | 19.1 | 149.5 | 182121 | 901 | 2 | 0.2 | 22 |
| switch #1 | 5.1 | 1170 | 1170 | 1044 | 0 | 1184 | 922 | 971 | 12.4 | 221.3 | 221191 | 2140 | 2 | 0.1 | 20 |
| pdf #1 | 8.2 | 1005 | 1325 | 876 | 0 | 1019 | 736 | 816 | 15.8 | 40.2 | 184219 | 1003 | 2 | 0.0 | 15 |
| graph #1 | 8.1 | 914 | 1005 | 783 | 0 | 928 | 656 | 719 | 11.0 | 43.1 | 184624 | 958 | 2 | 0.0 | 12 |
| terminal #1 | 3.3 | 930 | 931 | 805 | 0 | 944 | 682 | 734 | 7.9 | 41.1 | 184600 | 932 | 2 | 0.1 | 24 |
| demo #1 | 8.0 | 969 | 987 | 834 | 0 | 983 | 705 | 773 | 17.1 | 57.7 | 191468 | 1322 | 8 | 0.6 | 23 |
| closed #1 | 0.7 | 979 | 979 | 837 | 0 | 993 | 714 | 783 | 1.5 | 62.7 | 195235 | 1447 | 8 | 1.1 | 34 |
| closed+8s #1 | 8.1 | 863 | 979 | 747 | 0 | 877 | 624 | 666 | 2.0 | 32.1 | 94952 | 611 | 2 | 0.5 | 4 |
| closed+20s #1 | 12.0 | 862 | 863 | 746 | 0 | 876 | 623 | 666 | 0.2 | 32.2 | 94952 | 611 | 2 | 0.1 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+20s #0 | closed+20s #1 |
| --- | --- | --- | --- |
| launcher | 14 (1) | 14 (1) | 14 (1) |
| main | 411 (1) | 443 (1) | 452 (1) |
| renderer | 132 (1) | 339 (1) | 371 (1) |
| terminal | – | 0 (1) | 0 (1) |
| zygote | 39 (4) | 39 (4) | 39 (4) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 73 | 19 | 91 | 152 |
| keydown → next paint | 168 | 12 | 39 | 119 |
| demo_build | 2 | 3212 | 3353 | 3353 |
| graph_open | 2 | 436 | 530 | 530 |
| lesson_open | 2 | 844 | 1154 | 1154 |
| pdf_open | 2 | 778 | 1005 | 1005 |
| switch | 36 | 305 | 448 | 524 |
| terminal_open | 2 | 352 | 550 | 550 |
| terminal_print | 2 | 141 | 249 | 249 |
| terminal_return | 2 | 190 | 192 | 192 |
| ttft | 2 | 2380 | 2784 | 2784 |
| graph_pan_zoom frame gap | 427 | 17 | 33 | 217 |
| lesson_scroll frame gap | 331 | 33 | 67 | 467 |
| pdf_scroll frame gap | 245 | 17 | 67 | 617 |
| stream frame gap | 63 | 100 | 766 | 1183 |
| terminal_print frame gap | 21 | 17 | 33 | 117 |
| long tasks | 143 | 118 | 540 | 1152 |

## Renderers

- pid 425136 (seccomp filter): http://127.0.0.1:28420/, http://127.0.0.1:28420/session/62e335863d214eda82a2ec393383c816, http://127.0.0.1:28420/session/d8fa3e29693f4eaea840894a49a332a5
- pid 425579 (seccomp filter): verstehen-demo:page
- pid 425718 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.09, 'other_cores_mean': 0.15, 'cpu_pressure_percent': 11.4, 'load_max': 3.294921875}`

| fact | value |
| --- | --- |
| revision | `5cf25a3d713a57e49693f27390405b75c10897db` |
| dirty | `False` |
| python | `3.14.10` |
| engine | `Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) QtWebEngine/6.140.0 Chrome/140.0.0.0 Safari/537.36` |
| compositor | `xvfb` |
| gpu_renderer | `ANGLE (Mesa, llvmpipe (LLVM 20.1.2 256 bits), OpenGL 4.5 (Core Profile) Mesa 25.2.8-0ubuntu0.24.04.5)` |
| gpu_accelerated | `False` |
| width | `1280` |
| height | `800` |
| scale | `1` |
| cpus | `4` |
| kernel | `6.8.0-163-generic` |
| memory | `{'MemTotal_kB': 8009132, 'MemAvailable_kB': 5759764, 'SwapTotal_kB': 4194300, 'SwapFree_kB': 2978596}` |
| load | `[3.42, 1.77, 1.71]` |
| power | `{'AC.online': '1', 'BAT0.status': 'Not charging', 'BAT1.status': 'Not charging', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 1.02 s; 0 survivors.


Sampler: 333 samples, 10.524 CPU s. Log errors: 0; page errors: 0.
