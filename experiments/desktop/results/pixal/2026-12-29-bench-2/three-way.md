# qt-nosandbox vs split-qt-nosandbox vs cef

Every variant against **qt-nosandbox** (A), round by round.
- revision: b338edc58002e7fa43912888885b293a5e86e62b
- app_build: 0dbd0cfb83cafda7
- engine: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36 | Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) QtWebEngine/6.140.0 Chrome/140.0.0.0 Safari/537.36
- compositor: xvfb
- window_system: x11
- gpu_renderer: ANGLE (Mesa, llvmpipe (LLVM 20.1.2 256 bits), OpenGL 4.5 (Core Profile) Mesa 25.2.8-0ubuntu0.24.04.5)
- width: 1280
- height: 800
- scale: 1
- `differs`: all pairs (at least 3) agree in sign and the median difference is above the floor (input→paint 5, frame gap 17, long tasks 500, CPU % 1, CPU s 2, MB 10, ms 50).

## split-qt-nosandbox (B) against qt-nosandbox (A)

| metric | A median | B median | pairs | B−A median (range) | same sign | B−A, A first | B−A, B first | verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| startup server_answers ms | 4701.0 | 3443.0 | 1 | -1258.0 (-1258.0 to -1258.0) | 1/1 | -1258.0 | – | too few pairs |
| startup lifespan_log ms | 4721.0 | 3229.0 | 1 | -1492.0 (-1492.0 to -1492.0) | 1/1 | -1492.0 | – | too few pairs |
| startup navigated ms | 4721.0 | 3463.0 | 1 | -1258.0 (-1258.0 to -1258.0) | 1/1 | -1258.0 | – | too few pairs |
| startup interactive ms | 5929.0 | 4449.0 | 1 | -1480.0 (-1480.0 to -1480.0) | 1/1 | -1480.0 | – | too few pairs |
| idle footprint MB | 587.5 | 585.1 | 1 | -2.4 (-2.4 to -2.4) | 1/1 | -2.4 | – | too few pairs |
| sampled peak footprint MB | 1171.1 | 1199.1 | 1 | +28.1 (+28.1 to +28.1) | 1/1 | +28.1 | – | too few pairs |
| pdf open footprint MB | 907.4 | 901.9 | 1 | -5.5 (-5.5 to -5.5) | 1/1 | -5.5 | – | too few pairs |
| graph open footprint MB | 834.3 | 818.0 | 1 | -16.3 (-16.3 to -16.3) | 1/1 | -16.3 | – | too few pairs |
| closed footprint MB | 934.1 | 909.4 | 1 | -24.7 (-24.7 to -24.7) | 1/1 | -24.7 | – | too few pairs |
| closed+5s footprint MB | 828.4 | 816.4 | 1 | -12.0 (-12.0 to -12.0) | 1/1 | -12.0 | – | too few pairs |
| idle all-in footprint MB | 587.5 | 585.1 | 1 | -2.4 (-2.4 to -2.4) | 1/1 | -2.4 | – | too few pairs |
| sampled peak all-in footprint MB | 1171.2 | 1199.3 | 1 | +28.1 (+28.1 to +28.1) | 1/1 | +28.1 | – | too few pairs |
| pdf open all-in footprint MB | 907.4 | 901.9 | 1 | -5.5 (-5.5 to -5.5) | 1/1 | -5.5 | – | too few pairs |
| graph open all-in footprint MB | 834.3 | 818.0 | 1 | -16.3 (-16.3 to -16.3) | 1/1 | -16.3 | – | too few pairs |
| closed all-in footprint MB | 934.3 | 909.5 | 1 | -24.7 (-24.7 to -24.7) | 1/1 | -24.7 | – | too few pairs |
| closed+5s all-in footprint MB | 828.5 | 816.5 | 1 | -12.0 (-12.0 to -12.0) | 1/1 | -12.0 | – | too few pairs |
| idle PSS MB | 587.5 | 585.1 | 1 | -2.4 (-2.4 to -2.4) | 1/1 | -2.4 | – | too few pairs |
| sampled peak PSS MB | 1171.1 | 1199.1 | 1 | +28.1 (+28.1 to +28.1) | 1/1 | +28.1 | – | too few pairs |
| pdf open PSS MB | 907.4 | 901.9 | 1 | -5.5 (-5.5 to -5.5) | 1/1 | -5.5 | – | too few pairs |
| graph open PSS MB | 834.3 | 818.0 | 1 | -16.3 (-16.3 to -16.3) | 1/1 | -16.3 | – | too few pairs |
| closed PSS MB | 934.1 | 909.4 | 1 | -24.7 (-24.7 to -24.7) | 1/1 | -24.7 | – | too few pairs |
| closed+5s PSS MB | 828.4 | 816.4 | 1 | -12.0 (-12.0 to -12.0) | 1/1 | -12.0 | – | too few pairs |
| idle SwapPss MB | 0.0 | 0.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| sampled peak SwapPss MB | 0.0 | 0.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| pdf open SwapPss MB | 0.0 | 0.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| graph open SwapPss MB | 0.0 | 0.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| closed SwapPss MB | 0.0 | 0.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| closed+5s SwapPss MB | 0.0 | 0.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| idle private MB | 477.0 | 472.6 | 1 | -4.4 (-4.4 to -4.4) | 1/1 | -4.4 | – | too few pairs |
| sampled peak private MB | 1039.5 | 1053.1 | 1 | +13.6 (+13.6 to +13.6) | 1/1 | +13.6 | – | too few pairs |
| pdf open private MB | 758.3 | 750.5 | 1 | -7.8 (-7.8 to -7.8) | 1/1 | -7.8 | – | too few pairs |
| graph open private MB | 714.3 | 695.8 | 1 | -18.5 (-18.5 to -18.5) | 1/1 | -18.5 | – | too few pairs |
| closed private MB | 801.3 | 775.2 | 1 | -26.1 (-26.1 to -26.1) | 1/1 | -26.1 | – | too few pairs |
| closed+5s private MB | 704.4 | 690.1 | 1 | -14.3 (-14.3 to -14.3) | 1/1 | -14.3 | – | too few pairs |
| idle RSS−shared MB | 347.1 | 340.5 | 1 | -6.6 (-6.6 to -6.6) | 1/1 | -6.6 | – | too few pairs |
| sampled peak RSS−shared MB | 900.1 | 914.4 | 1 | +14.4 (+14.4 to +14.4) | 1/1 | +14.4 | – | too few pairs |
| pdf open RSS−shared MB | 618.4 | 604.4 | 1 | -14.0 (-14.0 to -14.0) | 1/1 | -14.0 | – | too few pairs |
| graph open RSS−shared MB | 579.9 | 559.3 | 1 | -20.6 (-20.6 to -20.6) | 1/1 | -20.6 | – | too few pairs |
| closed RSS−shared MB | 663.9 | 634.7 | 1 | -29.2 (-29.2 to -29.2) | 1/1 | -29.2 | – | too few pairs |
| closed+5s RSS−shared MB | 558.5 | 541.9 | 1 | -16.6 (-16.6 to -16.6) | 1/1 | -16.6 | – | too few pairs |
| idle cgroup MB | 577.1 | 370.4 | 1 | -206.7 (-206.7 to -206.7) | 1/1 | -206.7 | – | too few pairs |
| sampled peak cgroup MB | 1161.6 | 984.3 | 1 | -177.3 (-177.3 to -177.3) | 1/1 | -177.3 | – | too few pairs |
| pdf open cgroup MB | 904.1 | 688.2 | 1 | -215.9 (-215.9 to -215.9) | 1/1 | -215.9 | – | too few pairs |
| graph open cgroup MB | 831.3 | 603.5 | 1 | -227.8 (-227.8 to -227.8) | 1/1 | -227.8 | – | too few pairs |
| closed cgroup MB | 923.8 | 687.2 | 1 | -236.6 (-236.6 to -236.6) | 1/1 | -236.6 | – | too few pairs |
| closed+5s cgroup MB | 807.9 | 594.3 | 1 | -213.6 (-213.6 to -213.6) | 1/1 | -213.6 | – | too few pairs |
| backend-pdf host footprint before MB | 449.1 | 439.0 | 1 | -10.1 (-10.1 to -10.1) | 1/1 | -10.1 | – | too few pairs |
| backend-pdf host footprint sampled peak MB | 735.6 | 740.1 | 1 | +4.5 (+4.5 to +4.5) | 1/1 | +4.5 | – | too few pairs |
| backend-pdf host footprint after settle MB | 469.2 | 463.3 | 1 | -5.9 (-5.9 to -5.9) | 1/1 | -5.9 | – | too few pairs |
| backend-pdf app footprint before MB | 941.9 | 924.2 | 1 | -17.7 (-17.7 to -17.7) | 1/1 | -17.7 | – | too few pairs |
| backend-pdf app footprint sampled peak MB | 1171.1 | 1199.1 | 1 | +28.1 (+28.1 to +28.1) | 1/1 | +28.1 | – | too few pairs |
| backend-pdf app footprint after settle MB | 926.5 | 902.7 | 1 | -23.7 (-23.7 to -23.7) | 1/1 | -23.7 | – | too few pairs |
| backend-pdf input→paint p50 ms | 94.8 | 57.4 | 1 | -37.4 (-37.4 to -37.4) | 1/1 | -37.4 | – | too few pairs |
| backend-pdf input→paint p95 ms | 240.5 | 194.1 | 1 | -46.4 (-46.4 to -46.4) | 1/1 | -46.4 | – | too few pairs |
| idle CPU % | 13.9 | 10.9 | 1 | -3.0 (-3.0 to -3.0) | 1/1 | -3.0 | – | too few pairs |
| app CPU s | 196.5 | 294.4 | 1 | +97.8 (+97.8 to +97.8) | 1/1 | +97.8 | – | too few pairs |
| input→paint p50 ms | 18.9 | 47.5 | 1 | +28.6 (+28.6 to +28.6) | 1/1 | +28.6 | – | too few pairs |
| input→paint p95 ms | 142.3 | 172.8 | 1 | +30.5 (+30.5 to +30.5) | 1/1 | +30.5 | – | too few pairs |
| backend pdf job median ms | 27473.3 | 52482.3 | 1 | +25009.0 (+25009.0 to +25009.0) | 1/1 | +25009.0 | – | too few pairs |
| backend text to visible median ms | 2024.0 | 2596.2 | 1 | +572.2 (+572.2 to +572.2) | 1/1 | +572.2 | – | too few pairs |
| click to backend text median ms | 434.9 | 349.5 | 1 | -85.4 (-85.4 to -85.4) | 1/1 | -85.4 | – | too few pairs |
| click to visible text median ms | 2458.9 | 2945.7 | 1 | +486.8 (+486.8 to +486.8) | 1/1 | +486.8 | – | too few pairs |
| demo open median ms | 233.5 | 348.3 | 1 | +114.8 (+114.8 to +114.8) | 1/1 | +114.8 | – | too few pairs |
| graph open median ms | 542.4 | 409.1 | 1 | -133.3 (-133.3 to -133.3) | 1/1 | -133.3 | – | too few pairs |
| lesson open median ms | 1061.5 | 1111.4 | 1 | +49.9 (+49.9 to +49.9) | 1/1 | +49.9 | – | too few pairs |
| pdf open median ms | 1153.4 | 1524.6 | 1 | +371.2 (+371.2 to +371.2) | 1/1 | +371.2 | – | too few pairs |
| reader open median ms | 802.0 | 866.2 | 1 | +64.2 (+64.2 to +64.2) | 1/1 | +64.2 | – | too few pairs |
| switch median ms | 330.1 | 351.1 | 1 | +21.0 (+21.0 to +21.0) | 1/1 | +21.0 | – | too few pairs |
| terminal open median ms | 463.2 | 638.3 | 1 | +175.1 (+175.1 to +175.1) | 1/1 | +175.1 | – | too few pairs |
| terminal print median ms | 195.6 | 181.2 | 1 | -14.4 (-14.4 to -14.4) | 1/1 | -14.4 | – | too few pairs |
| terminal return median ms | 246.2 | 218.7 | 1 | -27.5 (-27.5 to -27.5) | 1/1 | -27.5 | – | too few pairs |
| switch p95 ms | 947.7 | 591.4 | 1 | -356.3 (-356.3 to -356.3) | 1/1 | -356.3 | – | too few pairs |
| backend_pdf frame gap p95 ms | 1533.4 | 116.7 | 1 | -1416.7 (-1416.7 to -1416.7) | 1/1 | -1416.7 | – | too few pairs |
| backend_pdf frame gap max ms | 2733.3 | 1150.0 | 1 | -1583.3 (-1583.3 to -1583.3) | 1/1 | -1583.3 | – | too few pairs |
| graph_pan_zoom frame gap p95 ms | 33.4 | 33.4 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| graph_pan_zoom frame gap max ms | 149.9 | 154.3 | 1 | +4.4 (+4.4 to +4.4) | 1/1 | +4.4 | – | too few pairs |
| lesson_scroll frame gap p95 ms | 83.3 | 83.3 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| lesson_scroll frame gap max ms | 366.6 | 100.0 | 1 | -266.6 (-266.6 to -266.6) | 1/1 | -266.6 | – | too few pairs |
| pdf_scroll frame gap p95 ms | 66.7 | 99.9 | 1 | +33.2 (+33.2 to +33.2) | 1/1 | +33.2 | – | too few pairs |
| pdf_scroll frame gap max ms | 266.6 | 600.0 | 1 | +333.4 (+333.4 to +333.4) | 1/1 | +333.4 | – | too few pairs |
| stream frame gap p95 ms | 766.6 | 1050.0 | 1 | +283.4 (+283.4 to +283.4) | 1/1 | +283.4 | – | too few pairs |
| stream frame gap max ms | 799.9 | 1067.3 | 1 | +267.4 (+267.4 to +267.4) | 1/1 | +267.4 | – | too few pairs |
| terminal_print frame gap p95 ms | 50.0 | 50.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| terminal_print frame gap max ms | 50.0 | 50.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| long tasks total ms | 25416.0 | 28494.0 | 1 | +3078.0 (+3078.0 to +3078.0) | 1/1 | +3078.0 | – | too few pairs |
| JS heap after close MB | 30.8 | 31.3 | 1 | +0.5 (+0.5 to +0.5) | 1/1 | +0.5 | – | too few pairs |
| backend-pdf backend process footprint before MB | n/a | n/a | 0 |  |  |  |  | not measured |
| backend-pdf backend process footprint sampled peak MB | n/a | n/a | 0 |  |  |  |  | not measured |
| backend-pdf backend process footprint after settle MB | n/a | n/a | 0 |  |  |  |  | not measured |

## cef (B) against qt-nosandbox (A)

| metric | A median | B median | pairs | B−A median (range) | same sign | B−A, A first | B−A, B first | verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| startup server_answers ms | 4701.0 | 3337.0 | 1 | -1364.0 (-1364.0 to -1364.0) | 1/1 | -1364.0 | – | too few pairs |
| startup lifespan_log ms | 4721.0 | 3359.0 | 1 | -1362.0 (-1362.0 to -1362.0) | 1/1 | -1362.0 | – | too few pairs |
| startup navigated ms | 4721.0 | 3359.0 | 1 | -1362.0 (-1362.0 to -1362.0) | 1/1 | -1362.0 | – | too few pairs |
| startup interactive ms | 5929.0 | 4288.0 | 1 | -1641.0 (-1641.0 to -1641.0) | 1/1 | -1641.0 | – | too few pairs |
| idle footprint MB | 587.5 | 566.4 | 1 | -21.1 (-21.1 to -21.1) | 1/1 | -21.1 | – | too few pairs |
| sampled peak footprint MB | 1171.1 | 1199.5 | 1 | +28.5 (+28.5 to +28.5) | 1/1 | +28.5 | – | too few pairs |
| pdf open footprint MB | 907.4 | 797.2 | 1 | -110.2 (-110.2 to -110.2) | 1/1 | -110.2 | – | too few pairs |
| graph open footprint MB | 834.3 | 724.9 | 1 | -109.4 (-109.4 to -109.4) | 1/1 | -109.4 | – | too few pairs |
| closed footprint MB | 934.1 | 909.1 | 1 | -25.0 (-25.0 to -25.0) | 1/1 | -25.0 | – | too few pairs |
| closed+5s footprint MB | 828.4 | 809.2 | 1 | -19.2 (-19.2 to -19.2) | 1/1 | -19.2 | – | too few pairs |
| idle all-in footprint MB | 587.5 | 566.4 | 1 | -21.1 (-21.1 to -21.1) | 1/1 | -21.1 | – | too few pairs |
| sampled peak all-in footprint MB | 1171.2 | 1199.6 | 1 | +28.4 (+28.4 to +28.4) | 1/1 | +28.4 | – | too few pairs |
| pdf open all-in footprint MB | 907.4 | 797.2 | 1 | -110.2 (-110.2 to -110.2) | 1/1 | -110.2 | – | too few pairs |
| graph open all-in footprint MB | 834.3 | 724.9 | 1 | -109.4 (-109.4 to -109.4) | 1/1 | -109.4 | – | too few pairs |
| closed all-in footprint MB | 934.3 | 909.3 | 1 | -25.0 (-25.0 to -25.0) | 1/1 | -25.0 | – | too few pairs |
| closed+5s all-in footprint MB | 828.5 | 809.3 | 1 | -19.2 (-19.2 to -19.2) | 1/1 | -19.2 | – | too few pairs |
| idle PSS MB | 587.5 | 566.4 | 1 | -21.1 (-21.1 to -21.1) | 1/1 | -21.1 | – | too few pairs |
| sampled peak PSS MB | 1171.1 | 1199.5 | 1 | +28.5 (+28.5 to +28.5) | 1/1 | +28.5 | – | too few pairs |
| pdf open PSS MB | 907.4 | 797.2 | 1 | -110.2 (-110.2 to -110.2) | 1/1 | -110.2 | – | too few pairs |
| graph open PSS MB | 834.3 | 724.9 | 1 | -109.4 (-109.4 to -109.4) | 1/1 | -109.4 | – | too few pairs |
| closed PSS MB | 934.1 | 909.1 | 1 | -25.0 (-25.0 to -25.0) | 1/1 | -25.0 | – | too few pairs |
| closed+5s PSS MB | 828.4 | 809.2 | 1 | -19.2 (-19.2 to -19.2) | 1/1 | -19.2 | – | too few pairs |
| idle SwapPss MB | 0.0 | 0.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| sampled peak SwapPss MB | 0.0 | 0.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| pdf open SwapPss MB | 0.0 | 0.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| graph open SwapPss MB | 0.0 | 0.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| closed SwapPss MB | 0.0 | 0.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| closed+5s SwapPss MB | 0.0 | 0.0 | 1 | +0.0 (+0.0 to +0.0) | 0/1 | +0.0 | – | too few pairs |
| idle private MB | 477.0 | 397.7 | 1 | -79.3 (-79.3 to -79.3) | 1/1 | -79.3 | – | too few pairs |
| sampled peak private MB | 1039.5 | 993.7 | 1 | -45.7 (-45.7 to -45.7) | 1/1 | -45.7 | – | too few pairs |
| pdf open private MB | 758.3 | 587.9 | 1 | -170.4 (-170.4 to -170.4) | 1/1 | -170.4 | – | too few pairs |
| graph open private MB | 714.3 | 547.6 | 1 | -166.7 (-166.7 to -166.7) | 1/1 | -166.7 | – | too few pairs |
| closed private MB | 801.3 | 713.1 | 1 | -88.2 (-88.2 to -88.2) | 1/1 | -88.2 | – | too few pairs |
| closed+5s private MB | 704.4 | 623.3 | 1 | -81.1 (-81.1 to -81.1) | 1/1 | -81.1 | – | too few pairs |
| idle RSS−shared MB | 347.1 | 343.9 | 1 | -3.2 (-3.2 to -3.2) | 1/1 | -3.2 | – | too few pairs |
| sampled peak RSS−shared MB | 900.1 | 931.5 | 1 | +31.4 (+31.4 to +31.4) | 1/1 | +31.4 | – | too few pairs |
| pdf open RSS−shared MB | 618.4 | 524.3 | 1 | -94.1 (-94.1 to -94.1) | 1/1 | -94.1 | – | too few pairs |
| graph open RSS−shared MB | 579.9 | 489.4 | 1 | -90.5 (-90.5 to -90.5) | 1/1 | -90.5 | – | too few pairs |
| closed RSS−shared MB | 663.9 | 654.3 | 1 | -9.6 (-9.6 to -9.6) | 1/1 | -9.6 | – | too few pairs |
| closed+5s RSS−shared MB | 558.5 | 554.8 | 1 | -3.6 (-3.6 to -3.6) | 1/1 | -3.6 | – | too few pairs |
| idle cgroup MB | n/a | n/a | 0 |  |  |  |  | not measured |
| sampled peak cgroup MB | n/a | n/a | 0 |  |  |  |  | not measured |
| pdf open cgroup MB | n/a | n/a | 0 |  |  |  |  | not measured |
| graph open cgroup MB | n/a | n/a | 0 |  |  |  |  | not measured |
| closed cgroup MB | n/a | n/a | 0 |  |  |  |  | not measured |
| closed+5s cgroup MB | n/a | n/a | 0 |  |  |  |  | not measured |
| backend-pdf host footprint before MB | 449.1 | 274.1 | 1 | -175.0 (-175.0 to -175.0) | 1/1 | -175.0 | – | too few pairs |
| backend-pdf host footprint sampled peak MB | 735.6 | 575.6 | 1 | -159.9 (-159.9 to -159.9) | 1/1 | -159.9 | – | too few pairs |
| backend-pdf host footprint after settle MB | 469.2 | 304.3 | 1 | -164.9 (-164.9 to -164.9) | 1/1 | -164.9 | – | too few pairs |
| backend-pdf app footprint before MB | 941.9 | 896.0 | 1 | -45.9 (-45.9 to -45.9) | 1/1 | -45.9 | – | too few pairs |
| backend-pdf app footprint sampled peak MB | 1171.1 | 1199.5 | 1 | +28.5 (+28.5 to +28.5) | 1/1 | +28.5 | – | too few pairs |
| backend-pdf app footprint after settle MB | 926.5 | 885.6 | 1 | -40.8 (-40.8 to -40.8) | 1/1 | -40.8 | – | too few pairs |
| backend-pdf input→paint p50 ms | 94.8 | 52.7 | 1 | -42.1 (-42.1 to -42.1) | 1/1 | -42.1 | – | too few pairs |
| backend-pdf input→paint p95 ms | 240.5 | 192.4 | 1 | -48.1 (-48.1 to -48.1) | 1/1 | -48.1 | – | too few pairs |
| idle CPU % | 13.9 | 9.1 | 1 | -4.7 (-4.7 to -4.7) | 1/1 | -4.7 | – | too few pairs |
| app CPU s | 196.5 | 172.8 | 1 | -23.7 (-23.7 to -23.7) | 1/1 | -23.7 | – | too few pairs |
| input→paint p50 ms | 18.9 | 38.5 | 1 | +19.6 (+19.6 to +19.6) | 1/1 | +19.6 | – | too few pairs |
| input→paint p95 ms | 142.3 | 185.2 | 1 | +42.9 (+42.9 to +42.9) | 1/1 | +42.9 | – | too few pairs |
| backend pdf job median ms | 27473.3 | 41229.4 | 1 | +13756.1 (+13756.1 to +13756.1) | 1/1 | +13756.1 | – | too few pairs |
| backend text to visible median ms | 2024.0 | 915.6 | 1 | -1108.4 (-1108.4 to -1108.4) | 1/1 | -1108.4 | – | too few pairs |
| click to backend text median ms | 434.9 | 289.8 | 1 | -145.1 (-145.1 to -145.1) | 1/1 | -145.1 | – | too few pairs |
| click to visible text median ms | 2458.9 | 1205.4 | 1 | -1253.5 (-1253.5 to -1253.5) | 1/1 | -1253.5 | – | too few pairs |
| demo open median ms | 233.5 | 208.7 | 1 | -24.8 (-24.8 to -24.8) | 1/1 | -24.8 | – | too few pairs |
| graph open median ms | 542.4 | 239.8 | 1 | -302.6 (-302.6 to -302.6) | 1/1 | -302.6 | – | too few pairs |
| lesson open median ms | 1061.5 | 806.3 | 1 | -255.2 (-255.2 to -255.2) | 1/1 | -255.2 | – | too few pairs |
| pdf open median ms | 1153.4 | 639.1 | 1 | -514.3 (-514.3 to -514.3) | 1/1 | -514.3 | – | too few pairs |
| reader open median ms | 802.0 | 632.7 | 1 | -169.3 (-169.3 to -169.3) | 1/1 | -169.3 | – | too few pairs |
| switch median ms | 330.1 | 192.1 | 1 | -138.1 (-138.1 to -138.1) | 1/1 | -138.1 | – | too few pairs |
| terminal open median ms | 463.2 | 240.1 | 1 | -223.1 (-223.1 to -223.1) | 1/1 | -223.1 | – | too few pairs |
| terminal print median ms | 195.6 | 127.2 | 1 | -68.4 (-68.4 to -68.4) | 1/1 | -68.4 | – | too few pairs |
| terminal return median ms | 246.2 | 99.4 | 1 | -146.8 (-146.8 to -146.8) | 1/1 | -146.8 | – | too few pairs |
| switch p95 ms | 947.7 | 334.7 | 1 | -613.0 (-613.0 to -613.0) | 1/1 | -613.0 | – | too few pairs |
| backend_pdf frame gap p95 ms | 1533.4 | 33.4 | 1 | -1500.0 (-1500.0 to -1500.0) | 1/1 | -1500.0 | – | too few pairs |
| backend_pdf frame gap max ms | 2733.3 | 716.7 | 1 | -2016.6 (-2016.6 to -2016.6) | 1/1 | -2016.6 | – | too few pairs |
| graph_pan_zoom frame gap p95 ms | 33.4 | 16.8 | 1 | -16.6 (-16.6 to -16.6) | 1/1 | -16.6 | – | too few pairs |
| graph_pan_zoom frame gap max ms | 149.9 | 133.4 | 1 | -16.5 (-16.5 to -16.5) | 1/1 | -16.5 | – | too few pairs |
| lesson_scroll frame gap p95 ms | 83.3 | 33.3 | 1 | -50.0 (-50.0 to -50.0) | 1/1 | -50.0 | – | too few pairs |
| lesson_scroll frame gap max ms | 366.6 | 366.7 | 1 | +0.1 (+0.1 to +0.1) | 1/1 | +0.1 | – | too few pairs |
| pdf_scroll frame gap p95 ms | 66.7 | 33.4 | 1 | -33.3 (-33.3 to -33.3) | 1/1 | -33.3 | – | too few pairs |
| pdf_scroll frame gap max ms | 266.6 | 400.1 | 1 | +133.5 (+133.5 to +133.5) | 1/1 | +133.5 | – | too few pairs |
| stream frame gap p95 ms | 766.6 | 150.0 | 1 | -616.6 (-616.6 to -616.6) | 1/1 | -616.6 | – | too few pairs |
| stream frame gap max ms | 799.9 | 900.0 | 1 | +100.1 (+100.1 to +100.1) | 1/1 | +100.1 | – | too few pairs |
| terminal_print frame gap p95 ms | 50.0 | 33.3 | 1 | -16.7 (-16.7 to -16.7) | 1/1 | -16.7 | – | too few pairs |
| terminal_print frame gap max ms | 50.0 | 33.3 | 1 | -16.7 (-16.7 to -16.7) | 1/1 | -16.7 | – | too few pairs |
| long tasks total ms | 25416.0 | 16035.0 | 1 | -9381.0 (-9381.0 to -9381.0) | 1/1 | -9381.0 | – | too few pairs |
| JS heap after close MB | 30.8 | 32.3 | 1 | +1.5 (+1.5 to +1.5) | 1/1 | +1.5 | – | too few pairs |
| backend-pdf backend process footprint before MB | n/a | n/a | 0 |  |  |  |  | not measured |
| backend-pdf backend process footprint sampled peak MB | n/a | n/a | 0 |  |  |  |  | not measured |
| backend-pdf backend process footprint after settle MB | n/a | n/a | 0 |  |  |  |  | not measured |
