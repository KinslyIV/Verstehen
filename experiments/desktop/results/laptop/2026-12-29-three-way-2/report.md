# qt-nosandbox vs split-qt-nosandbox vs cef

Every variant against **qt-nosandbox** (A), round by round.
- revision: 4aef17db05be310ce6c2a2110225681d9bef540e
- app_build: a3f2f4f439308369
- engine: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36 | Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) QtWebEngine/6.140.0 Chrome/140.0.0.0 Safari/537.36
- compositor: wayland
- window_system: wayland | x11
- gpu_renderer: ,  | ANGLE (AMD, AMD Radeon Graphics (radeonsi renoir ACO DRM 3.64 7.3.11-arch1-2), OpenGL ES 3.2 Mesa 26.3.3-arch1.1)
- width: 1920
- height: 1080
- scale: 1
- `differs`: all pairs (at least 3) agree in sign and the median difference is above the floor (input→paint 5, frame gap 17, long tasks 500, CPU % 1, CPU s 2, MB 10, ms 50).

## split-qt-nosandbox (B) against qt-nosandbox (A)

| metric | A median | B median | pairs | B−A median (range) | same sign | B−A, A first | B−A, B first | verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| startup server_answers ms | 4307.5 | 2793.5 | 2 | -1514.0 (-2668.0 to -360.0) | 2/2 | -2668.0 | -360.0 | too few pairs |
| startup lifespan_log ms | 4248.5 | 2794.0 | 2 | -1454.5 (-2707.0 to -202.0) | 2/2 | -2707.0 | -202.0 | too few pairs |
| startup navigated ms | 4327.5 | 2813.5 | 2 | -1514.0 (-2668.0 to -360.0) | 2/2 | -2668.0 | -360.0 | too few pairs |
| startup interactive ms | 5187.5 | 3461.5 | 2 | -1726.0 (-2964.0 to -488.0) | 2/2 | -2964.0 | -488.0 | too few pairs |
| idle footprint MB | 539.6 | 528.7 | 2 | -10.9 (-20.6 to -1.2) | 2/2 | -20.6 | -1.2 | too few pairs |
| sampled peak footprint MB | 1337.9 | 1350.0 | 2 | +12.2 (-30.5 to +54.8) | 1/2 | -30.5 | +54.8 | too few pairs |
| pdf open footprint MB | 1019.8 | 977.9 | 2 | -41.9 (-54.5 to -29.2) | 2/2 | -54.5 | -29.2 | too few pairs |
| graph open footprint MB | 1005.9 | 965.7 | 2 | -40.3 (-50.9 to -29.6) | 2/2 | -50.9 | -29.6 | too few pairs |
| closed footprint MB | 828.7 | 830.0 | 2 | +1.3 (-3.1 to +5.7) | 1/2 | +5.7 | -3.1 | too few pairs |
| closed+60s footprint MB | 717.3 | 731.6 | 2 | +14.2 (+2.5 to +26.0) | 2/2 | +26.0 | +2.5 | too few pairs |
| idle all-in footprint MB | 539.6 | 528.7 | 2 | -10.9 (-20.6 to -1.2) | 2/2 | -20.6 | -1.2 | too few pairs |
| sampled peak all-in footprint MB | 1338.8 | 1351.1 | 2 | +12.2 (-30.5 to +55.0) | 1/2 | -30.5 | +55.0 | too few pairs |
| pdf open all-in footprint MB | 1019.8 | 977.9 | 2 | -41.9 (-54.5 to -29.2) | 2/2 | -54.5 | -29.2 | too few pairs |
| graph open all-in footprint MB | 1005.9 | 965.7 | 2 | -40.3 (-50.9 to -29.6) | 2/2 | -50.9 | -29.6 | too few pairs |
| closed all-in footprint MB | 829.7 | 831.0 | 2 | +1.3 (-3.2 to +5.7) | 1/2 | +5.7 | -3.2 | too few pairs |
| closed+60s all-in footprint MB | 718.4 | 732.6 | 2 | +14.2 (+2.5 to +26.0) | 2/2 | +26.0 | +2.5 | too few pairs |
| idle PSS MB | 539.6 | 528.7 | 2 | -10.9 (-20.6 to -1.2) | 2/2 | -20.6 | -1.2 | too few pairs |
| sampled peak PSS MB | 1337.9 | 1350.0 | 2 | +12.2 (-30.5 to +54.8) | 1/2 | -30.5 | +54.8 | too few pairs |
| pdf open PSS MB | 1019.8 | 977.9 | 2 | -41.9 (-54.5 to -29.2) | 2/2 | -54.5 | -29.2 | too few pairs |
| graph open PSS MB | 1005.9 | 965.7 | 2 | -40.3 (-50.9 to -29.6) | 2/2 | -50.9 | -29.6 | too few pairs |
| closed PSS MB | 828.7 | 830.0 | 2 | +1.3 (-3.1 to +5.7) | 1/2 | +5.7 | -3.1 | too few pairs |
| closed+60s PSS MB | 717.3 | 731.6 | 2 | +14.2 (+2.5 to +26.0) | 2/2 | +26.0 | +2.5 | too few pairs |
| idle SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| sampled peak SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| pdf open SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| graph open SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| closed SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| closed+60s SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| idle private MB | 432.7 | 419.4 | 2 | -13.2 (-23.8 to -2.7) | 2/2 | -23.8 | -2.7 | too few pairs |
| sampled peak private MB | 1214.6 | 1222.0 | 2 | +7.4 (-36.1 to +50.9) | 1/2 | -36.1 | +50.9 | too few pairs |
| pdf open private MB | 906.1 | 861.2 | 2 | -44.9 (-60.0 to -29.7) | 2/2 | -60.0 | -29.7 | too few pairs |
| graph open private MB | 891.3 | 846.4 | 2 | -44.9 (-58.1 to -31.7) | 2/2 | -58.1 | -31.7 | too few pairs |
| closed private MB | 712.8 | 710.4 | 2 | -2.4 (-4.6 to -0.3) | 2/2 | -0.3 | -4.6 | too few pairs |
| closed+60s private MB | 603.7 | 612.0 | 2 | +8.3 (+1.1 to +15.5) | 2/2 | +15.5 | +1.1 | too few pairs |
| idle RSS−shared MB | 320.0 | 307.0 | 2 | -13.0 (-24.4 to -1.6) | 2/2 | -24.4 | -1.6 | too few pairs |
| sampled peak RSS−shared MB | 1096.9 | 1104.3 | 2 | +7.4 (-36.4 to +51.2) | 1/2 | -36.4 | +51.2 | too few pairs |
| pdf open RSS−shared MB | 790.5 | 745.8 | 2 | -44.6 (-60.5 to -28.7) | 2/2 | -60.5 | -28.7 | too few pairs |
| graph open RSS−shared MB | 775.5 | 730.8 | 2 | -44.8 (-58.6 to -31.0) | 2/2 | -58.6 | -31.0 | too few pairs |
| closed RSS−shared MB | 596.3 | 594.3 | 2 | -2.1 (-3.8 to -0.3) | 2/2 | -0.3 | -3.8 | too few pairs |
| closed+60s RSS−shared MB | 489.8 | 495.9 | 2 | +6.1 (+1.5 to +10.7) | 2/2 | +10.7 | +1.5 | too few pairs |
| idle cgroup MB | 556.8 | 386.7 | 2 | -170.1 (-378.2 to +38.0) | 1/2 | -378.2 | +38.0 | too few pairs |
| sampled peak cgroup MB | 1331.5 | 1228.3 | 2 | -103.2 (-299.7 to +93.2) | 1/2 | -299.7 | +93.2 | too few pairs |
| pdf open cgroup MB | 1047.0 | 854.1 | 2 | -192.9 (-397.4 to +11.7) | 1/2 | -397.4 | +11.7 | too few pairs |
| graph open cgroup MB | 1025.4 | 828.5 | 2 | -196.9 (-405.2 to +11.4) | 1/2 | -405.2 | +11.4 | too few pairs |
| closed cgroup MB | 817.5 | 705.4 | 2 | -112.1 (-262.8 to +38.5) | 1/2 | -262.8 | +38.5 | too few pairs |
| closed+60s cgroup MB | 700.1 | 602.3 | 2 | -97.9 (-251.0 to +55.2) | 1/2 | -251.0 | +55.2 | too few pairs |
| backend-pdf host footprint before MB | 426.5 | 396.0 | 2 | -30.5 (-60.1 to -0.9) | 2/2 | -60.1 | -0.9 | too few pairs |
| backend-pdf host footprint sampled peak MB | 741.9 | 713.6 | 2 | -28.3 (-54.1 to -2.6) | 2/2 | -54.1 | -2.6 | too few pairs |
| backend-pdf host footprint after settle MB | 409.6 | 400.3 | 2 | -9.3 (-16.9 to -1.6) | 2/2 | -16.9 | -1.6 | too few pairs |
| backend-pdf backend process footprint before MB | 0.0 | 142.0 | 2 | +142.0 (+141.8 to +142.1) | 2/2 | +141.8 | +142.1 | too few pairs |
| backend-pdf backend process footprint sampled peak MB | 240.1 | 458.1 | 2 | +217.9 (+214.3 to +221.6) | 2/2 | +221.6 | +214.3 | too few pairs |
| backend-pdf backend process footprint after settle MB | 0.0 | 144.6 | 2 | +144.6 (+144.6 to +144.6) | 2/2 | +144.6 | +144.6 | too few pairs |
| backend-pdf app footprint before MB | 948.5 | 913.4 | 2 | -35.1 (-44.2 to -26.0) | 2/2 | -44.2 | -26.0 | too few pairs |
| backend-pdf app footprint sampled peak MB | 1337.9 | 1350.0 | 2 | +12.2 (-30.5 to +54.8) | 1/2 | -30.5 | +54.8 | too few pairs |
| backend-pdf app footprint after settle MB | 798.9 | 810.6 | 2 | +11.6 (+7.6 to +15.7) | 2/2 | +15.7 | +7.6 | too few pairs |
| backend-pdf input→paint p50 ms | 35.5 | 34.8 | 2 | -0.7 (-1.8 to +0.4) | 1/2 | -1.8 | +0.4 | too few pairs |
| backend-pdf input→paint p95 ms | 107.2 | 84.7 | 2 | -22.6 (-30.1 to -15.0) | 2/2 | -15.0 | -30.1 | too few pairs |
| idle CPU % | 4.7 | 4.2 | 2 | -0.4 (-0.5 to -0.4) | 2/2 | -0.4 | -0.5 | too few pairs |
| app CPU s | 48.3 | 46.5 | 2 | -1.8 (-4.0 to +0.5) | 1/2 | -4.0 | +0.5 | too few pairs |
| input→paint p50 ms | 13.5 | 13.7 | 2 | +0.2 (-0.2 to +0.7) | 1/2 | -0.2 | +0.7 | too few pairs |
| input→paint p95 ms | 38.0 | 33.8 | 2 | -4.2 (-4.3 to -4.1) | 2/2 | -4.3 | -4.1 | too few pairs |
| backend pdf job median ms | 20399.2 | 19625.9 | 2 | -773.3 (-777.6 to -769.0) | 2/2 | -769.0 | -777.6 | too few pairs |
| backend text to visible median ms | 255.9 | 205.6 | 2 | -50.3 (-60.9 to -39.7) | 2/2 | -39.7 | -60.9 | too few pairs |
| click to backend text median ms | 295.6 | 161.9 | 2 | -133.6 (-268.9 to +1.6) | 1/2 | -268.9 | +1.6 | too few pairs |
| click to visible text median ms | 551.4 | 367.5 | 2 | -183.9 (-308.6 to -59.3) | 2/2 | -308.6 | -59.3 | too few pairs |
| demo open median ms | 130.6 | 119.4 | 2 | -11.1 (-17.3 to -5.0) | 2/2 | -17.3 | -5.0 | too few pairs |
| graph open median ms | 299.9 | 169.1 | 2 | -130.9 (-151.7 to -110.1) | 2/2 | -151.7 | -110.1 | too few pairs |
| lesson open median ms | 838.5 | 724.1 | 2 | -114.3 (-196.0 to -32.6) | 2/2 | -196.0 | -32.6 | too few pairs |
| pdf open median ms | 636.5 | 648.2 | 2 | +11.8 (-6.9 to +30.5) | 1/2 | -6.9 | +30.5 | too few pairs |
| reader open median ms | 450.8 | 397.9 | 2 | -52.9 (-108.7 to +2.9) | 1/2 | -108.7 | +2.9 | too few pairs |
| switch median ms | 152.7 | 145.6 | 2 | -7.0 (-10.7 to -3.3) | 2/2 | -10.7 | -3.3 | too few pairs |
| terminal open median ms | 358.4 | 253.6 | 2 | -104.7 (-120.8 to -88.6) | 2/2 | -120.8 | -88.6 | too few pairs |
| terminal print median ms | 131.8 | 117.2 | 2 | -14.6 (-19.5 to -9.7) | 2/2 | -9.7 | -19.5 | too few pairs |
| terminal return median ms | 112.8 | 92.7 | 2 | -20.0 (-29.7 to -10.4) | 2/2 | -10.4 | -29.7 | too few pairs |
| switch p95 ms | 329.1 | 324.3 | 2 | -4.8 (-20.5 to +10.9) | 1/2 | +10.9 | -20.5 | too few pairs |
| backend_pdf frame gap p95 ms | 16.8 | 16.8 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| backend_pdf frame gap max ms | 416.7 | 291.6 | 2 | -125.0 (-133.4 to -116.7) | 2/2 | -116.7 | -133.4 | too few pairs |
| graph_pan_zoom frame gap p95 ms | 16.8 | 16.8 | 2 | +0.1 (+0.0 to +0.1) | 1/2 | +0.1 | +0.0 | too few pairs |
| graph_pan_zoom frame gap max ms | 33.4 | 33.4 | 2 | +0.0 (-33.2 to +33.2) | 0/2 | -33.2 | +33.2 | too few pairs |
| lesson_scroll frame gap p95 ms | 16.8 | 25.0 | 2 | +8.2 (+0.0 to +16.4) | 1/2 | +0.0 | +16.4 | too few pairs |
| lesson_scroll frame gap max ms | 50.0 | 33.4 | 2 | -16.6 (-33.2 to +0.0) | 1/2 | -33.2 | +0.0 | too few pairs |
| pdf_scroll frame gap p95 ms | 33.4 | 33.4 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| pdf_scroll frame gap max ms | 66.6 | 58.4 | 2 | -8.2 (-16.5 to +0.0) | 1/2 | -16.5 | +0.0 | too few pairs |
| stream frame gap p95 ms | 41.6 | 33.4 | 2 | -8.2 (-16.5 to +0.0) | 1/2 | -16.5 | +0.0 | too few pairs |
| stream frame gap max ms | 475.0 | 475.0 | 2 | +0.0 (-33.3 to +33.4) | 1/2 | -33.3 | +33.4 | too few pairs |
| terminal_print frame gap p95 ms | 25.0 | 33.4 | 2 | +8.4 (+0.0 to +16.8) | 1/2 | +0.0 | +16.8 | too few pairs |
| terminal_print frame gap max ms | 25.0 | 33.4 | 2 | +8.4 (+0.0 to +16.8) | 1/2 | +0.0 | +16.8 | too few pairs |
| long tasks total ms | 3227.5 | 2899.5 | 2 | -328.0 (-469.0 to -187.0) | 2/2 | -469.0 | -187.0 | too few pairs |
| JS heap after close MB | 34.1 | 34.2 | 2 | +0.0 (-0.0 to +0.1) | 1/2 | +0.1 | -0.0 | too few pairs |

## cef (B) against qt-nosandbox (A)

| metric | A median | B median | pairs | B−A median (range) | same sign | B−A, A first | B−A, B first | verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| startup server_answers ms | 4307.5 | 2360.0 | 2 | -1947.5 (-2933.0 to -962.0) | 2/2 | -2933.0 | -962.0 | too few pairs |
| startup lifespan_log ms | 4248.5 | 2363.5 | 2 | -1885.0 (-2966.0 to -804.0) | 2/2 | -2966.0 | -804.0 | too few pairs |
| startup navigated ms | 4327.5 | 2380.0 | 2 | -1947.5 (-2933.0 to -962.0) | 2/2 | -2933.0 | -962.0 | too few pairs |
| startup interactive ms | 5187.5 | 2947.5 | 2 | -2240.0 (-3236.0 to -1244.0) | 2/2 | -3236.0 | -1244.0 | too few pairs |
| idle footprint MB | 539.6 | 558.2 | 2 | +18.5 (+18.0 to +19.0) | 2/2 | +18.0 | +19.0 | too few pairs |
| sampled peak footprint MB | 1337.9 | 1305.4 | 2 | -32.5 (-68.1 to +3.2) | 1/2 | -68.1 | +3.2 | too few pairs |
| pdf open footprint MB | 1019.8 | 988.9 | 2 | -30.9 (-54.0 to -7.8) | 2/2 | -54.0 | -7.8 | too few pairs |
| graph open footprint MB | 1005.9 | 970.4 | 2 | -35.5 (-55.0 to -16.0) | 2/2 | -55.0 | -16.0 | too few pairs |
| closed footprint MB | 828.7 | 794.3 | 2 | -34.4 (-40.2 to -28.6) | 2/2 | -40.2 | -28.6 | too few pairs |
| closed+60s footprint MB | 717.3 | 703.9 | 2 | -13.4 (-17.5 to -9.3) | 2/2 | -17.5 | -9.3 | too few pairs |
| idle all-in footprint MB | 539.6 | 558.2 | 2 | +18.5 (+18.0 to +19.0) | 2/2 | +18.0 | +19.0 | too few pairs |
| sampled peak all-in footprint MB | 1338.8 | 1306.4 | 2 | -32.4 (-68.2 to +3.4) | 1/2 | -68.2 | +3.4 | too few pairs |
| pdf open all-in footprint MB | 1019.8 | 988.9 | 2 | -30.9 (-54.0 to -7.8) | 2/2 | -54.0 | -7.8 | too few pairs |
| graph open all-in footprint MB | 1005.9 | 970.4 | 2 | -35.5 (-55.0 to -16.0) | 2/2 | -55.0 | -16.0 | too few pairs |
| closed all-in footprint MB | 829.7 | 795.3 | 2 | -34.4 (-40.2 to -28.7) | 2/2 | -40.2 | -28.7 | too few pairs |
| closed+60s all-in footprint MB | 718.4 | 704.9 | 2 | -13.4 (-17.5 to -9.4) | 2/2 | -17.5 | -9.4 | too few pairs |
| idle PSS MB | 539.6 | 558.2 | 2 | +18.5 (+18.0 to +19.0) | 2/2 | +18.0 | +19.0 | too few pairs |
| sampled peak PSS MB | 1337.9 | 1305.4 | 2 | -32.5 (-68.1 to +3.2) | 1/2 | -68.1 | +3.2 | too few pairs |
| pdf open PSS MB | 1019.8 | 988.9 | 2 | -30.9 (-54.0 to -7.8) | 2/2 | -54.0 | -7.8 | too few pairs |
| graph open PSS MB | 1005.9 | 970.4 | 2 | -35.5 (-55.0 to -16.0) | 2/2 | -55.0 | -16.0 | too few pairs |
| closed PSS MB | 828.7 | 794.3 | 2 | -34.4 (-40.2 to -28.6) | 2/2 | -40.2 | -28.6 | too few pairs |
| closed+60s PSS MB | 717.3 | 703.9 | 2 | -13.4 (-17.5 to -9.3) | 2/2 | -17.5 | -9.3 | too few pairs |
| idle SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| sampled peak SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| pdf open SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| graph open SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| closed SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| closed+60s SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| idle private MB | 432.7 | 407.7 | 2 | -24.9 (-28.1 to -21.8) | 2/2 | -28.1 | -21.8 | too few pairs |
| sampled peak private MB | 1214.6 | 1132.9 | 2 | -81.7 (-120.0 to -43.4) | 2/2 | -120.0 | -43.4 | too few pairs |
| pdf open private MB | 906.1 | 827.3 | 2 | -78.8 (-103.8 to -53.8) | 2/2 | -103.8 | -53.8 | too few pairs |
| graph open private MB | 891.3 | 807.9 | 2 | -83.4 (-107.3 to -59.5) | 2/2 | -107.3 | -59.5 | too few pairs |
| closed private MB | 712.8 | 630.3 | 2 | -82.5 (-92.3 to -72.7) | 2/2 | -92.3 | -72.7 | too few pairs |
| closed+60s private MB | 603.7 | 542.4 | 2 | -61.3 (-74.3 to -48.3) | 2/2 | -74.3 | -48.3 | too few pairs |
| idle RSS−shared MB | 320.0 | 355.5 | 2 | +35.5 (+32.3 to +38.8) | 2/2 | +32.3 | +38.8 | too few pairs |
| sampled peak RSS−shared MB | 1096.9 | 1074.7 | 2 | -22.2 (-60.1 to +15.7) | 1/2 | -60.1 | +15.7 | too few pairs |
| pdf open RSS−shared MB | 790.5 | 769.9 | 2 | -20.5 (-45.8 to +4.7) | 1/2 | -45.8 | +4.7 | too few pairs |
| graph open RSS−shared MB | 775.5 | 750.6 | 2 | -24.9 (-48.9 to -1.0) | 2/2 | -48.9 | -1.0 | too few pairs |
| closed RSS−shared MB | 596.3 | 573.6 | 2 | -22.8 (-32.2 to -13.3) | 2/2 | -32.2 | -13.3 | too few pairs |
| closed+60s RSS−shared MB | 489.8 | 485.7 | 2 | -4.1 (-18.8 to +10.6) | 1/2 | -18.8 | +10.6 | too few pairs |
| idle cgroup MB | 556.8 | 521.5 | 2 | -35.4 (-44.3 to -26.4) | 2/2 | -44.3 | -26.4 | too few pairs |
| sampled peak cgroup MB | 1331.5 | 1295.0 | 2 | -36.6 (-37.9 to -35.2) | 2/2 | -37.9 | -35.2 | too few pairs |
| pdf open cgroup MB | 1047.0 | 967.2 | 2 | -79.9 (-102.4 to -57.3) | 2/2 | -102.4 | -57.3 | too few pairs |
| graph open cgroup MB | 1025.4 | 942.3 | 2 | -83.1 (-106.7 to -59.5) | 2/2 | -106.7 | -59.5 | too few pairs |
| closed cgroup MB | 817.5 | 779.7 | 2 | -37.8 (-65.8 to -9.8) | 2/2 | -9.8 | -65.8 | too few pairs |
| closed+60s cgroup MB | 700.1 | 692.1 | 2 | -8.1 (-25.7 to +9.6) | 1/2 | +9.6 | -25.7 | too few pairs |
| backend-pdf host footprint before MB | 426.5 | 299.8 | 2 | -126.7 (-148.0 to -105.3) | 2/2 | -148.0 | -105.3 | too few pairs |
| backend-pdf host footprint sampled peak MB | 741.9 | 611.6 | 2 | -130.3 (-150.1 to -110.6) | 2/2 | -150.1 | -110.6 | too few pairs |
| backend-pdf host footprint after settle MB | 409.6 | 302.6 | 2 | -106.9 (-107.5 to -106.4) | 2/2 | -107.5 | -106.4 | too few pairs |
| backend-pdf backend process footprint before MB | 0.0 | 142.6 | 2 | +142.6 (+142.2 to +142.9) | 2/2 | +142.9 | +142.2 | too few pairs |
| backend-pdf backend process footprint sampled peak MB | 240.1 | 454.6 | 2 | +214.4 (+211.9 to +217.0) | 2/2 | +217.0 | +211.9 | too few pairs |
| backend-pdf backend process footprint after settle MB | 0.0 | 145.4 | 2 | +145.4 (+145.3 to +145.5) | 2/2 | +145.5 | +145.3 | too few pairs |
| backend-pdf app footprint before MB | 948.5 | 976.8 | 2 | +28.3 (+7.0 to +49.7) | 2/2 | +7.0 | +49.7 | too few pairs |
| backend-pdf app footprint sampled peak MB | 1337.9 | 1305.4 | 2 | -32.5 (-68.1 to +3.2) | 1/2 | -68.1 | +3.2 | too few pairs |
| backend-pdf app footprint after settle MB | 798.9 | 783.1 | 2 | -15.9 (-24.1 to -7.6) | 2/2 | -24.1 | -7.6 | too few pairs |
| backend-pdf input→paint p50 ms | 35.5 | 28.2 | 2 | -7.3 (-8.4 to -6.3) | 2/2 | -6.3 | -8.4 | too few pairs |
| backend-pdf input→paint p95 ms | 107.2 | 82.9 | 2 | -24.4 (-32.8 to -15.9) | 2/2 | -15.9 | -32.8 | too few pairs |
| idle CPU % | 4.7 | 5.2 | 2 | +0.5 (+0.4 to +0.7) | 2/2 | +0.7 | +0.4 | too few pairs |
| app CPU s | 48.3 | 45.1 | 2 | -3.1 (-4.8 to -1.4) | 2/2 | -4.8 | -1.4 | too few pairs |
| input→paint p50 ms | 13.5 | 12.4 | 2 | -1.1 (-1.4 to -0.9) | 2/2 | -1.4 | -0.9 | too few pairs |
| input→paint p95 ms | 38.0 | 29.1 | 2 | -8.9 (-15.2 to -2.5) | 2/2 | -2.5 | -15.2 | too few pairs |
| backend pdf job median ms | 20399.2 | 19847.4 | 2 | -551.8 (-615.3 to -488.3) | 2/2 | -615.3 | -488.3 | too few pairs |
| backend text to visible median ms | 255.9 | 182.6 | 2 | -73.3 (-83.5 to -63.1) | 2/2 | -83.5 | -63.1 | too few pairs |
| click to backend text median ms | 295.6 | 179.2 | 2 | -116.4 (-247.1 to +14.3) | 1/2 | -247.1 | +14.3 | too few pairs |
| click to visible text median ms | 551.4 | 361.7 | 2 | -189.7 (-330.6 to -48.8) | 2/2 | -330.6 | -48.8 | too few pairs |
| demo open median ms | 130.6 | 164.6 | 2 | +34.1 (+27.3 to +40.8) | 2/2 | +40.8 | +27.3 | too few pairs |
| graph open median ms | 299.9 | 162.6 | 2 | -137.3 (-145.5 to -129.2) | 2/2 | -129.2 | -145.5 | too few pairs |
| lesson open median ms | 838.5 | 553.0 | 2 | -285.4 (-316.7 to -254.2) | 2/2 | -316.7 | -254.2 | too few pairs |
| pdf open median ms | 636.5 | 563.0 | 2 | -73.5 (-101.3 to -45.7) | 2/2 | -45.7 | -101.3 | too few pairs |
| reader open median ms | 450.8 | 296.1 | 2 | -154.7 (-202.2 to -107.3) | 2/2 | -202.2 | -107.3 | too few pairs |
| switch median ms | 152.7 | 120.7 | 2 | -32.0 (-36.7 to -27.2) | 2/2 | -36.7 | -27.2 | too few pairs |
| terminal open median ms | 358.4 | 205.1 | 2 | -153.2 (-186.3 to -120.2) | 2/2 | -186.3 | -120.2 | too few pairs |
| terminal print median ms | 131.8 | 66.6 | 2 | -65.2 (-80.7 to -49.8) | 2/2 | -49.8 | -80.7 | too few pairs |
| terminal return median ms | 112.8 | 80.3 | 2 | -32.4 (-55.5 to -9.3) | 2/2 | -9.3 | -55.5 | too few pairs |
| switch p95 ms | 329.1 | 219.0 | 2 | -110.1 (-123.0 to -97.2) | 2/2 | -97.2 | -123.0 | too few pairs |
| backend_pdf frame gap p95 ms | 16.8 | 21.4 | 2 | +4.6 (+4.5 to +4.7) | 2/2 | +4.7 | +4.5 | too few pairs |
| backend_pdf frame gap max ms | 416.7 | 49.0 | 2 | -367.6 (-427.4 to -307.9) | 2/2 | -427.4 | -307.9 | too few pairs |
| graph_pan_zoom frame gap p95 ms | 16.8 | 17.8 | 2 | +1.0 (+0.1 to +1.9) | 2/2 | +0.1 | +1.9 | too few pairs |
| graph_pan_zoom frame gap max ms | 33.4 | 21.6 | 2 | -11.8 (-31.0 to +7.4) | 1/2 | -31.0 | +7.4 | too few pairs |
| lesson_scroll frame gap p95 ms | 16.8 | 23.8 | 2 | +7.0 (+6.9 to +7.1) | 2/2 | +6.9 | +7.1 | too few pairs |
| lesson_scroll frame gap max ms | 50.0 | 43.8 | 2 | -6.2 (-29.0 to +16.6) | 1/2 | -29.0 | +16.6 | too few pairs |
| pdf_scroll frame gap p95 ms | 33.4 | 33.4 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| pdf_scroll frame gap max ms | 66.6 | 41.3 | 2 | -25.3 (-42.1 to -8.5) | 2/2 | -42.1 | -8.5 | too few pairs |
| stream frame gap p95 ms | 41.6 | 35.1 | 2 | -6.5 (-12.9 to -0.1) | 2/2 | -12.9 | -0.1 | too few pairs |
| stream frame gap max ms | 475.0 | 391.1 | 2 | -83.9 (-118.1 to -49.7) | 2/2 | -118.1 | -49.7 | too few pairs |
| terminal_print frame gap p95 ms | 25.0 | 16.8 | 2 | -8.2 (-16.6 to +0.1) | 1/2 | +0.1 | -16.6 | too few pairs |
| terminal_print frame gap max ms | 25.0 | 16.8 | 2 | -8.2 (-16.6 to +0.1) | 1/2 | +0.1 | -16.6 | too few pairs |
| long tasks total ms | 3227.5 | 1472.5 | 2 | -1755.0 (-1907.0 to -1603.0) | 2/2 | -1907.0 | -1603.0 | too few pairs |
| JS heap after close MB | 34.1 | 32.2 | 2 | -1.9 (-4.7 to +0.9) | 1/2 | -4.7 | +0.9 | too few pairs |
