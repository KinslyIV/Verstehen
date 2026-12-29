# qt · 2026-12-29T13:58:23+0100

> Diagnostic run: screenshots or heap snapshots perturb memory and timing.

## Headline

| metric | value |
| --- | --- |
| startup window ms | 824.0 |
| startup healthy ms | 2619.0 |
| startup navigated ms | 2687.0 |
| startup interactive ms | 3617.0 |
| idle PSS MB | 541.1 |
| peak PSS MB | 1221.8 |
| closed PSS MB | 901.8 |
| closed+10s PSS MB | 814.5 |
| closed+60s PSS MB | 809.0 |
| growth first→last cycle PSS MB | 73.6 |
| idle all-in PSS MB | 566.6 |
| peak all-in PSS MB | 1248.6 |
| closed all-in PSS MB | 928.6 |
| closed+10s all-in PSS MB | 841.3 |
| closed+60s all-in PSS MB | 835.8 |
| growth first→last cycle all-in PSS MB | 73.6 |
| idle private MB | 431.0 |
| peak private MB | 1097.9 |
| closed private MB | 781.1 |
| closed+10s private MB | 693.9 |
| closed+60s private MB | 688.5 |
| growth first→last cycle private MB | 73.4 |
| idle SwapPss MB | 0.0 |
| peak SwapPss MB | 0.0 |
| closed SwapPss MB | 0.0 |
| closed+10s SwapPss MB | 0.0 |
| closed+60s SwapPss MB | 0.0 |
| growth first→last cycle SwapPss MB | 0.0 |
| idle RSS−shared MB | 321.8 |
| peak RSS−shared MB | 985.0 |
| closed RSS−shared MB | 668.2 |
| closed+10s RSS−shared MB | 581.0 |
| closed+60s RSS−shared MB | 575.6 |
| growth first→last cycle RSS−shared MB | 73.4 |
| idle cgroup MB | 351.3 |
| peak cgroup MB | 1062.1 |
| closed cgroup MB | 748.0 |
| closed+10s cgroup MB | 640.8 |
| closed+60s cgroup MB | 635.5 |
| growth first→last cycle cgroup MB | 78.6 |
| idle CPU % | 7.6 |
| app CPU s | 145.2 |
| input→paint p50 ms | 13.3 |
| input→paint p95 ms | 26.8 |
| demo_build median ms | 2448.0 |
| graph_open median ms | 318.9 |
| lesson_open median ms | 554.7 |
| pdf_open median ms | 536.6 |
| switch median ms | 144.9 |
| terminal_open median ms | 150.3 |
| terminal_print median ms | 136.5 |
| terminal_return median ms | 104.7 |
| ttft median ms | 900.7 |
| switch p95 ms | 248.0 |
| graph_pan_zoom frame gap p95 ms | 16.8 |
| graph_pan_zoom frame gap max ms | 133.3 |
| lesson_scroll frame gap p95 ms | 16.8 |
| lesson_scroll frame gap max ms | 316.7 |
| pdf_scroll frame gap p95 ms | 33.4 |
| pdf_scroll frame gap max ms | 350.0 |
| stream frame gap p95 ms | 66.7 |
| stream frame gap max ms | 700.0 |
| terminal_print frame gap p95 ms | 50.0 |
| terminal_print frame gap max ms | 66.6 |
| long tasks total ms | 15606.0 |
| JS heap after close MB | 27.2 |

## Phases (MB; app processes, without the launcher wrapper and terminal tools)

| phase | s | PSS end | PSS peak | private | SwapPss | all-in | RSS−sh | cgroup | CPU s | JS heap | nodes | listeners | docs | other cores | PSI % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| idle #0 | 10.0 | 541 | 549 | 431 | 0 | 567 | 322 | 351 | 0.8 | 11.3 | 2334 | 183 | 2 | 0.2 | 0 |
| lesson-open #0 | 3.9 | 767 | 767 | 655 | 0 | 793 | 545 | 583 | 6.5 | 89.9 | 91244 | 534 | 3 | 0.4 | 0 |
| lesson-scroll #0 | 3.8 | 698 | 786 | 585 | 0 | 724 | 474 | 516 | 4.5 | 66.2 | 88395 | 534 | 4 | 0.3 | 1 |
| stream #0 | 7.9 | 1041 | 1041 | 927 | 0 | 1066 | 816 | 875 | 10.9 | 230.0 | 93033 | 536 | 3 | 0.2 | 0 |
| switch #0 | 3.6 | 1035 | 1043 | 921 | 0 | 1060 | 810 | 870 | 5.1 | 119.4 | 129323 | 1764 | 2 | 0.2 | 0 |
| pdf #0 | 7.8 | 832 | 1090 | 714 | 0 | 858 | 603 | 666 | 7.8 | 30.8 | 94366 | 637 | 2 | 0.3 | 1 |
| graph #0 | 7.2 | 819 | 853 | 699 | 0 | 845 | 587 | 645 | 4.3 | 28.9 | 93815 | 556 | 2 | 0.3 | 0 |
| terminal #0 | 2.4 | 792 | 821 | 671 | 0 | 819 | 559 | 619 | 3.0 | 39.7 | 99378 | 855 | 2 | 0.2 | 1 |
| demo #0 | 6.3 | 831 | 831 | 711 | 0 | 858 | 597 | 672 | 4.3 | 56.3 | 106296 | 1245 | 8 | 0.3 | 0 |
| closed #0 | 0.4 | 840 | 840 | 720 | 0 | 867 | 607 | 681 | 0.4 | 61.4 | 110063 | 1370 | 8 | 0.0 | 0 |
| closed+10s #0 | 10.1 | 735 | 840 | 615 | 0 | 762 | 502 | 557 | 0.7 | 24.6 | 7555 | 293 | 2 | 0.3 | 0 |
| closed+60s #0 | 50.0 | 735 | 735 | 615 | 0 | 762 | 502 | 557 | 0.3 | 24.7 | 7555 | 293 | 2 | 0.3 | 0 |
| lesson-open #1 | 3.4 | 1040 | 1040 | 920 | 0 | 1067 | 806 | 865 | 5.0 | 171.6 | 107531 | 596 | 2 | 0.2 | 0 |
| lesson-scroll #1 | 4.1 | 928 | 1061 | 806 | 0 | 955 | 693 | 753 | 5.5 | 72.3 | 92371 | 603 | 4 | 0.2 | 1 |
| stream #1 | 7.1 | 1162 | 1162 | 1040 | 0 | 1189 | 928 | 1002 | 9.6 | 238.4 | 95899 | 583 | 2 | 0.2 | 0 |
| switch #1 | 3.5 | 1175 | 1179 | 1053 | 0 | 1202 | 940 | 1015 | 4.6 | 84.6 | 127501 | 1596 | 2 | 0.5 | 1 |
| pdf #1 | 7.4 | 955 | 1201 | 830 | 0 | 982 | 717 | 792 | 7.2 | 33.1 | 96470 | 685 | 2 | 0.4 | 1 |
| graph #1 | 6.9 | 935 | 962 | 814 | 0 | 961 | 701 | 762 | 3.8 | 37.2 | 97253 | 640 | 2 | 0.6 | 1 |
| terminal #1 | 2.2 | 903 | 938 | 782 | 0 | 930 | 669 | 731 | 2.7 | 42.7 | 102103 | 901 | 2 | 0.0 | 1 |
| demo #1 | 6.2 | 893 | 926 | 772 | 0 | 920 | 659 | 721 | 4.5 | 35.0 | 10039 | 534 | 7 | 0.4 | 0 |
| closed #1 | 0.3 | 894 | 894 | 774 | 0 | 921 | 661 | 723 | 0.6 | 27.4 | 7897 | 293 | 2 | 0.0 | 0 |
| closed+10s #1 | 10.1 | 802 | 894 | 681 | 0 | 828 | 568 | 625 | 0.5 | 26.1 | 7581 | 293 | 2 | 0.8 | 0 |
| closed+60s #1 | 50.1 | 801 | 802 | 681 | 0 | 828 | 568 | 625 | 0.4 | 26.2 | 7581 | 293 | 2 | 0.2 | 0 |
| lesson-open #2 | 3.4 | 1027 | 1027 | 906 | 0 | 1054 | 793 | 854 | 4.8 | 169.0 | 109434 | 598 | 2 | 0.0 | 0 |
| lesson-scroll #2 | 3.8 | 924 | 1045 | 804 | 0 | 951 | 691 | 752 | 4.3 | 73.1 | 94529 | 605 | 4 | 0.0 | 0 |
| stream #2 | 7.5 | 1154 | 1154 | 1033 | 0 | 1181 | 920 | 996 | 10.0 | 215.9 | 97961 | 585 | 2 | 0.1 | 0 |
| switch #2 | 3.6 | 1205 | 1219 | 1085 | 0 | 1232 | 972 | 1049 | 4.9 | 52.7 | 113573 | 1102 | 2 | 0.0 | 0 |
| pdf #2 | 7.3 | 937 | 1222 | 812 | 0 | 963 | 699 | 776 | 7.3 | 34.6 | 98757 | 687 | 2 | 0.1 | 0 |
| graph #2 | 6.9 | 911 | 943 | 791 | 0 | 938 | 678 | 741 | 3.5 | 38.3 | 99414 | 642 | 2 | 0.0 | 0 |
| terminal #2 | 2.3 | 883 | 915 | 762 | 0 | 910 | 649 | 714 | 2.8 | 44.1 | 104522 | 905 | 2 | 0.1 | 0 |
| demo #2 | 6.4 | 895 | 897 | 774 | 0 | 922 | 661 | 741 | 4.9 | 47.2 | 105180 | 946 | 8 | 0.2 | 0 |
| closed #2 | 0.4 | 902 | 902 | 781 | 0 | 929 | 668 | 748 | 0.5 | 52.1 | 108947 | 1071 | 8 | 0.0 | 0 |
| closed+10s #2 | 10.1 | 814 | 902 | 694 | 0 | 841 | 581 | 641 | 0.7 | 27.2 | 7584 | 293 | 2 | 0.2 | 0 |
| closed+60s #2 | 50.0 | 809 | 815 | 688 | 0 | 836 | 576 | 636 | 0.4 | 27.2 | 7584 | 293 | 2 | 0.4 | 0 |

## By process class

| class: PSS MB (processes) | idle #0 | closed+60s #0 | closed+60s #1 | closed+60s #2 |
| --- | --- | --- | --- | --- |
| launcher | 26 (1) | 26 (1) | 26 (1) | 26 (1) |
| main | 376 (1) | 409 (1) | 413 (1) | 409 (1) |
| renderer | 123 (1) | 284 (1) | 347 (1) | 359 (1) |
| terminal | – | 1 (1) | 1 (1) | 1 (1) |
| zygote | 42 (3) | 42 (3) | 42 (3) | 42 (3) |

## Responsiveness

| ms | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| click → next paint | 109 | 18 | 59 | 150 |
| keydown → next paint | 252 | 13 | 22 | 60 |
| demo_build | 3 | 2448 | 2537 | 2537 |
| graph_open | 3 | 319 | 471 | 471 |
| lesson_open | 3 | 555 | 774 | 774 |
| pdf_open | 3 | 537 | 598 | 598 |
| switch | 54 | 145 | 248 | 352 |
| terminal_open | 3 | 150 | 341 | 341 |
| terminal_print | 3 | 136 | 169 | 169 |
| terminal_return | 3 | 105 | 107 | 107 |
| ttft | 3 | 901 | 919 | 919 |
| graph_pan_zoom frame gap | 697 | 17 | 17 | 133 |
| lesson_scroll frame gap | 609 | 17 | 17 | 317 |
| pdf_scroll frame gap | 484 | 17 | 33 | 350 |
| stream frame gap | 421 | 17 | 67 | 700 |
| terminal_print frame gap | 29 | 17 | 50 | 67 |
| long tasks | 140 | 70 | 364 | 712 |

## Renderers

- pid 1081303 (seccomp filter): http://127.0.0.1:44387/, http://127.0.0.1:44387/session/77f12db916754544ae4f835f17d3e2c0, http://127.0.0.1:44387/session/d8b9970fe34d4c8f98ec6abc0efa336d, http://127.0.0.1:44387/session/e019cc31d26445a594b1f880db5140ea
- pid 1081774 (seccomp filter): verstehen-demo:page
- pid 1082807 (seccomp filter): verstehen-demo:page
- pid 1083751 (seccomp filter): verstehen-demo:page

## Environment

Contention: `{'contended': False, 'reasons': [], 'cores_before': 0.43, 'other_cores_mean': 0.27, 'cpu_pressure_percent': 0.4, 'load_max': 3.8193359375}`

| fact | value |
| --- | --- |
| revision | `f90428cd9bd555e607698f5803a51ab590572779` |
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
| memory | `{'MemTotal_kB': 15714500, 'MemAvailable_kB': 5159128, 'SwapTotal_kB': 12582904, 'SwapFree_kB': 5521116}` |
| load | `[1.54, 1.7, 1.48]` |
| power | `{'ADP0.online': '1', 'BAT0.status': 'Charging', 'governor': 'schedutil'}` |

## Shutdown and overhead

Exit 0 after 0.93 s; 0 survivors.


Sampler: 633 samples, 24.992 CPU s. Log errors: 0; page errors: 0.
