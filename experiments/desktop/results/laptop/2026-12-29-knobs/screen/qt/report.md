# qt · 2026-12-29T14:50:29+0100

## Headline

| metric | value |
| --- | --- |
| startup window ms | 964.0 |
| startup healthy ms | 3151.0 |
| startup navigated ms | 3212.0 |
| startup interactive ms | 4182.0 |
| idle PSS MB | 550.1 |
| peak PSS MB | 1175.6 |
| closed PSS MB | 870.6 |
| closed+10s PSS MB | 778.3 |
| closed+60s PSS MB | 778.5 |
| growth first→last cycle PSS MB | 34.9 |
| idle all-in PSS MB | 577.0 |
| peak all-in PSS MB | 1203.8 |
| closed all-in PSS MB | 898.8 |
| closed+10s all-in PSS MB | 806.5 |
| closed+60s all-in PSS MB | 806.7 |
| growth first→last cycle all-in PSS MB | 34.9 |
| idle private MB | 440.4 |
| peak private MB | 1050.6 |
| closed private MB | 750.5 |
| closed+10s private MB | 658.3 |
| closed+60s private MB | 658.5 |
| growth first→last cycle private MB | 34.9 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 331.3 |
| peak RSS−shared MB | 935.9 |
| closed RSS−shared MB | 637.9 |
| closed+10s RSS−shared MB | 545.8 |
| closed+60s RSS−shared MB | 546.0 |
| growth first→last cycle RSS−shared MB | 35.0 |
| idle cgroup MB | 483.5 |
| peak cgroup MB | 1121.8 |
| closed cgroup MB | 821.3 |
| closed+10s cgroup MB | 709.5 |
| closed+60s cgroup MB | 709.4 |
| growth first→last cycle cgroup MB | 34.3 |
| idle CPU % | 3.8 |
| app CPU s | 100.8 |
| input→paint p50 ms | 14.1 |
| input→paint p95 ms | 28.6 |
| demo_build median ms | 2423.9 |
| graph_open median ms | 376.0 |
| lesson_open median ms | 651.5 |
| pdf_open median ms | 602.2 |
| switch median ms | 146.0 |
| terminal_open median ms | 227.1 |
| terminal_print median ms | 150.1 |
| terminal_return median ms | 98.6 |
| ttft median ms | 885.7 |
| switch p95 ms | 251.8 |
| graph_pan_zoom frame gap p95 ms | 16.8 |
| graph_pan_zoom frame gap max ms | 116.6 |
| lesson_scroll frame gap p95 ms | 16.8 |
| lesson_scroll frame gap max ms | 133.4 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 200.0 |
| stream frame gap p95 ms | 66.7 |
| stream frame gap max ms | 700.0 |
| terminal_print frame gap p95 ms | 33.3 |
| terminal_print frame gap max ms | 33.4 |
| long tasks total ms | 9883.0 |
| JS heap after close MB | 26.1 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 20.0 | 550 | 558 | 440 | 0 | 577 | 331 | 484 | 0.8 | 11.1 | 2235 | 177 | 2 | 0.2 | 0 |
| lesson-open #0 | 3.9 | 776 | 776 | 664 | 0 | 803 | 555 | 704 | 6.7 | 90.0 | 91162 | 528 | 3 | 0.1 | 0 |
| lesson-scroll #0 | 3.7 | 710 | 798 | 597 | 0 | 737 | 487 | 642 | 4.6 | 65.8 | 88320 | 528 | 4 | 0.0 | 0 |
| stream #0 | 7.9 | 1046 | 1046 | 933 | 0 | 1073 | 823 | 989 | 11.2 | 225.3 | 92967 | 530 | 3 | 0.0 | 0 |
| switch #0 | 3.7 | 1045 | 1050 | 932 | 0 | 1072 | 821 | 988 | 5.0 | 97.2 | 128826 | 1660 | 2 | 0.1 | 0 |
| pdf #0 | 7.8 | 839 | 1092 | 722 | 0 | 866 | 611 | 781 | 8.2 | 31.0 | 94270 | 631 | 2 | 0.0 | 0 |
| graph #0 | 7.2 | 826 | 857 | 706 | 0 | 853 | 594 | 760 | 4.7 | 28.9 | 93764 | 550 | 2 | 0.1 | 0 |
| terminal #0 | 2.5 | 797 | 829 | 677 | 0 | 825 | 564 | 732 | 3.1 | 39.7 | 99353 | 849 | 2 | 0.7 | 1 |
| demo #0 | 6.3 | 836 | 836 | 716 | 0 | 864 | 604 | 773 | 4.9 | 56.6 | 106271 | 1239 | 8 | 0.4 | 1 |
| closed #0 | 0.3 | 845 | 845 | 725 | 0 | 873 | 612 | 782 | 0.4 | 61.9 | 110038 | 1364 | 8 | 0.0 | 0 |
| closed+10s #0 | 10.0 | 743 | 845 | 623 | 0 | 772 | 511 | 675 | 0.6 | 24.5 | 7456 | 287 | 2 | 0.6 | 0 |
| closed+60s #0 | 50.1 | 744 | 744 | 624 | 0 | 772 | 511 | 675 | 0.4 | 24.5 | 7456 | 287 | 2 | 0.2 | 0 |
| lesson-open #1 | 3.3 | 968 | 968 | 848 | 0 | 996 | 735 | 903 | 4.8 | 171.9 | 107471 | 590 | 2 | 0.0 | 0 |
| lesson-scroll #1 | 3.9 | 859 | 984 | 738 | 0 | 887 | 625 | 795 | 5.1 | 72.5 | 92287 | 597 | 4 | 0.0 | 0 |
| stream #1 | 6.9 | 1102 | 1102 | 981 | 0 | 1130 | 868 | 1052 | 9.7 | 233.0 | 95837 | 577 | 2 | 0.0 | 0 |
| switch #1 | 3.6 | 1125 | 1133 | 1004 | 0 | 1154 | 892 | 1075 | 5.0 | 78.6 | 123807 | 1466 | 2 | 0.0 | 0 |
| pdf #1 | 7.5 | 896 | 1176 | 771 | 0 | 925 | 659 | 842 | 7.6 | 33.3 | 96498 | 679 | 2 | 0.0 | 0 |
| graph #1 | 6.8 | 878 | 903 | 758 | 0 | 906 | 645 | 815 | 3.7 | 37.2 | 97157 | 634 | 2 | 0.1 | 0 |
| terminal #1 | 2.3 | 840 | 879 | 720 | 0 | 869 | 608 | 777 | 3.1 | 33.3 | 96548 | 598 | 2 | 0.0 | 0 |
| demo #1 | 6.5 | 862 | 862 | 741 | 0 | 890 | 629 | 813 | 4.6 | 49.3 | 103418 | 988 | 8 | 0.1 | 0 |
| closed #1 | 0.3 | 871 | 871 | 750 | 0 | 899 | 638 | 821 | 0.5 | 54.3 | 107185 | 1113 | 8 | 0.0 | 0 |
| closed+10s #1 | 10.1 | 778 | 871 | 658 | 0 | 806 | 546 | 710 | 0.7 | 26.1 | 7485 | 287 | 2 | 0.2 | 0 |
| closed+60s #1 | 50.1 | 778 | 779 | 659 | 0 | 807 | 546 | 709 | 0.4 | 26.1 | 7485 | 287 | 2 | 0.4 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 |
| --- | --- | --- | --- |
| launcher | 27 (1) | 27 (1) | 27 (1) |
| main | 377 (1) | 414 (1) | 418 (1) |
| renderer | 131 (1) | 288 (1) | 319 (1) |
| terminal | – | 1 (1) | 1 (1) |
| zygote | 41 (3) | 41 (3) | 41 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 73 | 19 | 62 | 82 |
| keydown → next paint | 168 | 12 | 23 | 68 |
| demo_build | 2 | 2336 | 2512 | 2512 |
| graph_open | 2 | 244 | 508 | 508 |
| lesson_open | 2 | 507 | 796 | 796 |
| pdf_open | 2 | 531 | 673 | 673 |
| switch | 36 | 146 | 252 | 365 |
| terminal_open | 2 | 90 | 365 | 365 |
| terminal_print | 2 | 122 | 178 | 178 |
| terminal_return | 2 | 98 | 99 | 99 |
| ttft | 2 | 787 | 984 | 984 |
| graph_pan_zoom frame gap | 460 | 17 | 17 | 117 |
| lesson_scroll frame gap | 404 | 17 | 17 | 133 |
| pdf_scroll frame gap | 322 | 17 | 33 | 200 |
| stream frame gap | 274 | 17 | 67 | 700 |
| terminal_print frame gap | 24 | 17 | 33 | 33 |
| long tasks | 92 | 68 | 372 | 704 |

## Renderers

- pid 1117712 (seccomp filter): http://127.0.0.1:38459/, http://127.0.0.1:38459/session/23a79ec7ee2149e5b973c75f1a18ea22, http://127.0.0.1:38459/session/76fa3c93e09c40238e6fe2d5739c6bed
- pid 1118329 (seccomp filter): verstehen-demo:page
- pid 1119336 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.13, 'other_cores_mean': 0.2, 'cpu_pressure_percent': 0.3, 'load_max': 1.98681640625}`

| fact | value |
| --- | --- |
| revision | `f5fe239896f2ec2c6b533df20a230e2dc15a5b92` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 4704952, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5370988}` |
| load | `[0.88, 1.46, 1.72]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Charging', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.84 s; 0 survivors.


Sampler: 448 samples, 17.849 CPU s. Log errors: 0; page errors: 0.
