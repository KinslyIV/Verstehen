# qt · 2026-12-29T13:40:29+0100

> **CONTENDED, do not compare timings:** 0.8 cores were busy before the app started; other processes used 0.7 cores on average; 1.1 other cores during graph #1; 1.5 other cores during switch #2; 1.0 other cores during pdf #2.

## Headline

| metric | value |
| --- | --- |
| startup window ms | 828.0 |
| startup healthy ms | 2730.0 |
| startup navigated ms | 2815.0 |
| startup interactive ms | 3769.0 |
| idle PSS MB | 551.0 |
| peak PSS MB | 1213.9 |
| closed PSS MB | 869.3 |
| closed+10s PSS MB | 777.6 |
| closed+60s PSS MB | 769.4 |
| growth first→last cycle PSS MB | 31.5 |
| idle all-in PSS MB | 577.0 |
| peak all-in PSS MB | 1241.1 |
| closed all-in PSS MB | 896.2 |
| closed+10s all-in PSS MB | 804.5 |
| closed+60s all-in PSS MB | 795.8 |
| growth first→last cycle all-in PSS MB | 30.6 |
| idle private MB | 440.0 |
| peak private MB | 1089.6 |
| closed private MB | 749.9 |
| closed+10s private MB | 658.3 |
| closed+60s private MB | 655.4 |
| growth first→last cycle private MB | 38.2 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 330.9 |
| peak RSS−shared MB | 976.6 |
| closed RSS−shared MB | 638.1 |
| closed+10s RSS−shared MB | 546.5 |
| closed+60s RSS−shared MB | 546.4 |
| growth first→last cycle RSS−shared MB | 41.7 |
| idle cgroup MB | 360.2 |
| peak cgroup MB | 1050.1 |
| closed cgroup MB | 710.3 |
| closed+10s cgroup MB | 599.0 |
| closed+60s cgroup MB | 598.7 |
| growth first→last cycle cgroup MB | 42.4 |
| idle CPU % | 1.4 |
| app CPU s | 139.8 |
| input→paint p50 ms | 13.6 |
| input→paint p95 ms | 30.0 |
| demo_build median ms | 2511.2 |
| graph_open median ms | 457.3 |
| lesson_open median ms | 577.3 |
| pdf_open median ms | 554.6 |
| switch median ms | 148.9 |
| terminal_open median ms | 152.5 |
| terminal_print median ms | 143.6 |
| terminal_return median ms | 85.4 |
| ttft median ms | 1083.5 |
| switch p95 ms | 249.9 |
| graph_pan_zoom frame gap p95 ms | 16.8 |
| graph_pan_zoom frame gap max ms | 83.4 |
| lesson_scroll frame gap p95 ms | 16.8 |
| lesson_scroll frame gap max ms | 150.1 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 233.4 |
| stream frame gap p95 ms | 100.0 |
| stream frame gap max ms | 716.5 |
| terminal_print frame gap p95 ms | 50.0 |
| terminal_print frame gap max ms | 66.7 |
| long tasks total ms | 16494.0 |
| JS heap after close MB | 27.2 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 60.0 | 551 | 559 | 440 | 0 | 577 | 330 | 364 | 0.8 | 11.3 | 2334 | 183 | 2 | 0.7 | 0 |
| lesson-open #0 | 4.1 | 771 | 771 | 657 | 0 | 797 | 548 | 585 | 6.5 | 89.2 | 91418 | 534 | 3 | 0.3 | 0 |
| lesson-scroll #0 | 3.6 | 702 | 783 | 587 | 0 | 728 | 476 | 517 | 4.3 | 66.9 | 88404 | 534 | 4 | 0.1 | 0 |
| stream #0 | 7.5 | 1017 | 1017 | 902 | 0 | 1043 | 792 | 851 | 10.4 | 226.5 | 92851 | 536 | 3 | 0.7 | 0 |
| switch #0 | 3.5 | 1016 | 1027 | 901 | 0 | 1042 | 791 | 850 | 4.8 | 98.1 | 129004 | 1666 | 2 | 0.5 | 1 |
| pdf #0 | 7.8 | 836 | 1069 | 716 | 0 | 862 | 605 | 662 | 8.0 | 31.0 | 94372 | 637 | 2 | 0.7 | 1 |
| graph #0 | 7.1 | 820 | 853 | 699 | 0 | 846 | 587 | 642 | 3.9 | 28.8 | 93806 | 556 | 2 | 0.7 | 1 |
| terminal #0 | 2.6 | 794 | 822 | 672 | 0 | 821 | 560 | 617 | 3.0 | 39.9 | 99455 | 855 | 2 | 0.6 | 1 |
| demo #0 | 6.4 | 832 | 832 | 711 | 0 | 860 | 598 | 670 | 4.6 | 56.7 | 106373 | 1245 | 8 | 0.7 | 1 |
| closed #0 | 0.4 | 841 | 841 | 720 | 0 | 869 | 607 | 678 | 0.5 | 61.8 | 110140 | 1370 | 8 | n/a | n/a |
| closed+10s #0 | 10.0 | 739 | 841 | 618 | 0 | 766 | 505 | 557 | 0.7 | 24.6 | 7558 | 293 | 2 | 0.6 | 0 |
| closed+60s #0 | 50.0 | 738 | 739 | 617 | 0 | 765 | 505 | 556 | 0.3 | 24.6 | 7558 | 293 | 2 | 0.8 | 0 |
| lesson-open #1 | 3.4 | 961 | 961 | 840 | 0 | 989 | 728 | 783 | 4.6 | 171.5 | 107553 | 596 | 2 | 0.1 | 0 |
| lesson-scroll #1 | 3.8 | 848 | 982 | 725 | 0 | 875 | 613 | 669 | 4.8 | 72.2 | 92371 | 603 | 4 | 0.1 | 0 |
| stream #1 | 7.7 | 1053 | 1055 | 931 | 0 | 1080 | 818 | 889 | 10.5 | 94.2 | 94192 | 583 | 2 | 0.1 | 0 |
| switch #1 | 3.4 | 1072 | 1072 | 950 | 0 | 1100 | 837 | 909 | 4.2 | 166.2 | 133262 | 1822 | 2 | 0.2 | 0 |
| pdf #1 | 7.3 | 879 | 1181 | 753 | 0 | 906 | 640 | 711 | 7.1 | 33.6 | 99413 | 707 | 2 | 0.3 | 1 |
| graph #1 | 7.0 | 849 | 890 | 728 | 0 | 876 | 616 | 673 | 3.4 | 37.2 | 97256 | 640 | 2 | 1.1 | 1 |
| terminal #1 | 2.2 | 817 | 853 | 696 | 0 | 845 | 584 | 642 | 2.9 | 34.3 | 96885 | 604 | 2 | 0.6 | 1 |
| demo #1 | 6.3 | 841 | 841 | 720 | 0 | 868 | 608 | 666 | 4.5 | 50.2 | 103755 | 994 | 8 | 0.7 | 1 |
| closed #1 | 0.4 | 850 | 850 | 729 | 0 | 877 | 616 | 675 | 0.5 | 55.2 | 107522 | 1119 | 8 | 0.0 | 1 |
| closed+10s #1 | 10.1 | 791 | 850 | 671 | 0 | 818 | 558 | 612 | 0.8 | 32.2 | 97242 | 619 | 2 | 0.8 | 0 |
| closed+60s #1 | 50.0 | 791 | 791 | 671 | 0 | 818 | 558 | 611 | 0.3 | 32.2 | 97242 | 619 | 2 | 0.8 | 0 |
| lesson-open #2 | 3.6 | 1000 | 1000 | 879 | 0 | 1027 | 766 | 824 | 4.8 | 166.1 | 109067 | 598 | 2 | 0.8 | 0 |
| lesson-scroll #2 | 3.8 | 870 | 1011 | 749 | 0 | 897 | 637 | 695 | 4.1 | 72.5 | 94517 | 612 | 5 | 0.7 | 1 |
| stream #2 | 6.9 | 1095 | 1095 | 974 | 0 | 1122 | 861 | 926 | 9.3 | 213.9 | 97833 | 585 | 2 | 0.9 | 1 |
| switch #2 | 3.8 | 1165 | 1177 | 1045 | 0 | 1193 | 932 | 1006 | 5.2 | 50.6 | 113257 | 1000 | 2 | 1.5 | 1 |
| pdf #2 | 7.3 | 903 | 1214 | 778 | 0 | 930 | 665 | 739 | 7.1 | 34.5 | 98631 | 687 | 2 | 1.0 | 1 |
| graph #2 | 7.2 | 875 | 907 | 756 | 0 | 902 | 643 | 704 | 3.7 | 38.2 | 99414 | 642 | 2 | 1.0 | 1 |
| terminal #2 | 2.3 | 840 | 875 | 720 | 0 | 867 | 609 | 666 | 3.0 | 33.8 | 98617 | 606 | 2 | 0.7 | 1 |
| demo #2 | 6.3 | 861 | 861 | 741 | 0 | 888 | 630 | 702 | 4.5 | 49.2 | 105487 | 996 | 8 | 0.8 | 0 |
| closed #2 | 0.3 | 869 | 869 | 750 | 0 | 896 | 638 | 710 | 0.4 | 54.0 | 109254 | 1121 | 8 | 0.7 | 1 |
| closed+10s #2 | 10.0 | 778 | 869 | 658 | 0 | 804 | 547 | 599 | 0.7 | 27.2 | 7584 | 293 | 2 | 0.5 | 0 |
| closed+60s #2 | 50.0 | 769 | 778 | 655 | 0 | 796 | 546 | 599 | 0.4 | 27.2 | 7584 | 293 | 2 | 0.3 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 | closed+60s #2 |
| --- | --- | --- | --- | --- |
| launcher | 26 (1) | 26 (1) | 26 (1) | 25 (1) |
| main | 379 (1) | 416 (1) | 418 (1) | 412 (1) |
| renderer | 130 (1) | 280 (1) | 331 (1) | 319 (1) |
| terminal | – | 1 (1) | 1 (1) | 1 (1) |
| zygote | 42 (3) | 42 (3) | 41 (3) | 38 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 109 | 17 | 57 | 112 |
| keydown → next paint | 252 | 13 | 23 | 86 |
| demo_build | 3 | 2511 | 2549 | 2549 |
| graph_open | 3 | 457 | 575 | 575 |
| lesson_open | 3 | 577 | 727 | 727 |
| pdf_open | 3 | 555 | 677 | 677 |
| switch | 54 | 149 | 250 | 371 |
| terminal_open | 3 | 152 | 351 | 351 |
| terminal_print | 3 | 144 | 187 | 187 |
| terminal_return | 3 | 85 | 105 | 105 |
| ttft | 3 | 1084 | 1272 | 1272 |
| graph_pan_zoom frame gap | 699 | 17 | 17 | 83 |
| lesson_scroll frame gap | 605 | 17 | 17 | 150 |
| pdf_scroll frame gap | 470 | 17 | 33 | 233 |
| stream frame gap | 374 | 17 | 100 | 716 |
| terminal_print frame gap | 31 | 17 | 50 | 67 |
| long tasks | 160 | 69 | 276 | 708 |

## Renderers

- pid 1070330 (seccomp filter): http://127.0.0.1:34871/, http://127.0.0.1:34871/session/350e162917644ea9be8f974c8a56a132, http://127.0.0.1:34871/session/651d5581faeb4b0f8f8b52c8c50376c5, http://127.0.0.1:34871/session/dddfff810a204042b5380c3722a24d37
- pid 1071228 (seccomp filter): verstehen-demo:page
- pid 1072317 (seccomp filter): verstehen-demo:page
- pid 1073264 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': True, 'reasons': ['0.8 cores were busy before the app started', 'other processes used 0.7 cores on average', '1.1 other cores during graph #1', '1.5 other cores during switch #2', '1.0 other cores during pdf #2'], 'cores_before': 0.78, 'other_cores_mean': 0.65, 'cpu_pressure_percent': 0.5, 'load_max': 3.5361328125}`

| fact | value |
| --- | --- |
| revision | `ee8c134453233d8cdc023e1bb94efa1c96f7a3b9` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 5199024, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5519324}` |
| load | `[2.89, 1.55, 0.85]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Charging', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.73 s; 0 survivors.


Sampler: 724 samples, 26.63 CPU s. Log errors: 0; page errors: 0.
