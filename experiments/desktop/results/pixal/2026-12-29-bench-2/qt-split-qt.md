# qt vs split-qt

Every variant against **qt** (A), round by round.
- revision: b338edc58002e7fa43912888885b293a5e86e62b
- app_build: 0dbd0cfb83cafda7
- engine: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) QtWebEngine/6.140.0 Chrome/140.0.0.0 Safari/537.36
- compositor: xvfb
- window_system: x11
- gpu_renderer: ANGLE (Mesa, llvmpipe (LLVM 20.1.2 256 bits), OpenGL 4.5 (Core Profile) Mesa 25.2.8-0ubuntu0.24.04.5)
- width: 1280
- height: 800
- scale: 1
- `differs`: all pairs (at least 3) agree in sign and the median difference is above the floor (input→paint 5, frame gap 17, long tasks 500, CPU % 1, CPU s 2, MB 10, ms 50).

## split-qt (B) against qt (A)

| metric | A median | B median | pairs | B−A median (range) | same sign | B−A, A first | B−A, B first | verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| startup lifespan_log ms | 3916.0 | 3229.5 | 2 | -686.5 (-1222.0 to -151.0) | 2/2 | -1222.0 | -151.0 | too few pairs |
| startup server_answers ms | 4225.0 | 3452.5 | 2 | -772.5 (-1287.0 to -258.0) | 2/2 | -1287.0 | -258.0 | too few pairs |
| startup navigated ms | 4245.0 | 3472.5 | 2 | -772.5 (-1287.0 to -258.0) | 2/2 | -1287.0 | -258.0 | too few pairs |
| startup interactive ms | 5496.0 | 4509.0 | 2 | -987.0 (-1567.0 to -407.0) | 2/2 | -1567.0 | -407.0 | too few pairs |
| idle footprint MB | 593.1 | 594.9 | 2 | +1.8 (-1.6 to +5.2) | 1/2 | +5.2 | -1.6 | too few pairs |
| sampled peak footprint MB | 1254.9 | 1247.1 | 2 | -7.8 (-10.0 to -5.7) | 2/2 | -10.0 | -5.7 | too few pairs |
| pdf open footprint MB | 933.7 | 934.6 | 2 | +0.9 (+0.8 to +1.0) | 2/2 | +0.8 | +1.0 | too few pairs |
| graph open footprint MB | 860.5 | 860.9 | 2 | +0.4 (-6.8 to +7.6) | 1/2 | -6.8 | +7.6 | too few pairs |
| closed footprint MB | 963.7 | 969.8 | 2 | +6.1 (-1.3 to +13.5) | 1/2 | +13.5 | -1.3 | too few pairs |
| closed+5s footprint MB | 854.9 | 854.5 | 2 | -0.4 (-0.5 to -0.3) | 2/2 | -0.5 | -0.3 | too few pairs |
| idle all-in footprint MB | 593.1 | 594.9 | 2 | +1.8 (-1.6 to +5.2) | 1/2 | +5.2 | -1.6 | too few pairs |
| sampled peak all-in footprint MB | 1255.1 | 1247.2 | 2 | -7.8 (-10.0 to -5.7) | 2/2 | -10.0 | -5.7 | too few pairs |
| pdf open all-in footprint MB | 933.7 | 934.6 | 2 | +0.9 (+0.8 to +1.0) | 2/2 | +0.8 | +1.0 | too few pairs |
| graph open all-in footprint MB | 860.5 | 860.9 | 2 | +0.4 (-6.8 to +7.6) | 1/2 | -6.8 | +7.6 | too few pairs |
| closed all-in footprint MB | 963.8 | 970.0 | 2 | +6.1 (-1.3 to +13.5) | 1/2 | +13.5 | -1.3 | too few pairs |
| closed+5s all-in footprint MB | 855.0 | 854.6 | 2 | -0.4 (-0.5 to -0.3) | 2/2 | -0.5 | -0.3 | too few pairs |
| idle PSS MB | 593.1 | 594.9 | 2 | +1.8 (-1.6 to +5.2) | 1/2 | +5.2 | -1.6 | too few pairs |
| sampled peak PSS MB | 1254.9 | 1247.1 | 2 | -7.8 (-10.0 to -5.7) | 2/2 | -10.0 | -5.7 | too few pairs |
| pdf open PSS MB | 933.7 | 934.6 | 2 | +0.9 (+0.8 to +1.0) | 2/2 | +0.8 | +1.0 | too few pairs |
| graph open PSS MB | 860.5 | 860.9 | 2 | +0.4 (-6.8 to +7.6) | 1/2 | -6.8 | +7.6 | too few pairs |
| closed PSS MB | 963.7 | 969.8 | 2 | +6.1 (-1.3 to +13.5) | 1/2 | +13.5 | -1.3 | too few pairs |
| closed+5s PSS MB | 854.9 | 854.5 | 2 | -0.4 (-0.5 to -0.3) | 2/2 | -0.5 | -0.3 | too few pairs |
| idle SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| sampled peak SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| pdf open SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| graph open SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| closed SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| closed+5s SwapPss MB | 0.0 | 0.0 | 2 | +0.0 (+0.0 to +0.0) | 0/2 | +0.0 | +0.0 | too few pairs |
| idle private MB | 481.4 | 481.9 | 2 | +0.4 (-2.6 to +3.5) | 1/2 | +3.5 | -2.6 | too few pairs |
| sampled peak private MB | 1120.7 | 1101.8 | 2 | -18.9 (-24.1 to -13.7) | 2/2 | -24.1 | -13.7 | too few pairs |
| pdf open private MB | 784.3 | 782.3 | 2 | -2.1 (-2.9 to -1.2) | 2/2 | -2.9 | -1.2 | too few pairs |
| graph open private MB | 739.3 | 736.9 | 2 | -2.4 (-8.2 to +3.4) | 1/2 | -8.2 | +3.4 | too few pairs |
| closed private MB | 831.0 | 833.7 | 2 | +2.7 (-5.4 to +10.7) | 1/2 | +10.7 | -5.4 | too few pairs |
| closed+5s private MB | 729.8 | 727.9 | 2 | -2.0 (-2.2 to -1.7) | 2/2 | -1.7 | -2.2 | too few pairs |
| idle RSS−shared MB | 358.6 | 359.0 | 2 | +0.4 (-2.5 to +3.4) | 1/2 | +3.4 | -2.5 | too few pairs |
| sampled peak RSS−shared MB | 988.1 | 972.6 | 2 | -15.5 (-22.9 to -8.2) | 2/2 | -22.9 | -8.2 | too few pairs |
| pdf open RSS−shared MB | 651.0 | 649.0 | 2 | -2.0 (-4.3 to +0.4) | 1/2 | -4.3 | +0.4 | too few pairs |
| graph open RSS−shared MB | 612.5 | 610.1 | 2 | -2.5 (-8.3 to +3.4) | 1/2 | -8.3 | +3.4 | too few pairs |
| closed RSS−shared MB | 700.4 | 704.2 | 2 | +3.8 (-3.9 to +11.4) | 1/2 | +11.4 | -3.9 | too few pairs |
| closed+5s RSS−shared MB | 592.4 | 589.1 | 2 | -3.3 (-4.2 to -2.4) | 2/2 | -4.2 | -2.4 | too few pairs |
| idle cgroup MB | 398.2 | 380.3 | 2 | -17.9 (-33.3 to -2.4) | 2/2 | -33.3 | -2.4 | too few pairs |
| sampled peak cgroup MB | 1054.3 | 1025.7 | 2 | -28.6 (-48.9 to -8.3) | 2/2 | -48.9 | -8.3 | too few pairs |
| pdf open cgroup MB | 741.7 | 721.2 | 2 | -20.5 (-40.7 to -0.3) | 2/2 | -40.7 | -0.3 | too few pairs |
| graph open cgroup MB | 667.8 | 646.8 | 2 | -20.9 (-48.3 to +6.5) | 1/2 | -48.3 | +6.5 | too few pairs |
| closed cgroup MB | 763.2 | 748.3 | 2 | -15.0 (-27.7 to -2.3) | 2/2 | -27.7 | -2.3 | too few pairs |
| closed+5s cgroup MB | 654.2 | 632.9 | 2 | -21.3 (-41.7 to -1.0) | 2/2 | -41.7 | -1.0 | too few pairs |
| backend-pdf host footprint before MB | 445.1 | 437.6 | 2 | -7.5 (-9.7 to -5.4) | 2/2 | -9.7 | -5.4 | too few pairs |
| backend-pdf host footprint sampled peak MB | 741.5 | 735.3 | 2 | -6.2 (-7.3 to -5.1) | 2/2 | -7.3 | -5.1 | too few pairs |
| backend-pdf host footprint after settle MB | 472.8 | 462.7 | 2 | -10.1 (-10.8 to -9.5) | 2/2 | -9.5 | -10.8 | too few pairs |
| backend-pdf app footprint before MB | 959.9 | 968.3 | 2 | +8.4 (-2.2 to +19.0) | 1/2 | -2.2 | +19.0 | too few pairs |
| backend-pdf app footprint sampled peak MB | 1254.9 | 1247.1 | 2 | -7.8 (-10.0 to -5.7) | 2/2 | -10.0 | -5.7 | too few pairs |
| backend-pdf app footprint after settle MB | 959.6 | 961.9 | 2 | +2.3 (-4.2 to +8.8) | 1/2 | +8.8 | -4.2 | too few pairs |
| backend-pdf input→paint p50 ms | 107.9 | 54.9 | 2 | -53.0 (-53.5 to -52.5) | 2/2 | -52.5 | -53.5 | too few pairs |
| backend-pdf input→paint p95 ms | 934.8 | 187.3 | 2 | -747.5 (-1008.4 to -486.6) | 2/2 | -1008.4 | -486.6 | too few pairs |
| idle CPU % | 12.9 | 12.6 | 2 | -0.3 (-1.5 to +1.0) | 1/2 | +1.0 | -1.5 | too few pairs |
| app CPU s | 202.1 | 293.8 | 2 | +91.7 (+90.5 to +92.9) | 2/2 | +90.5 | +92.9 | too few pairs |
| input→paint p50 ms | 19.7 | 43.1 | 2 | +23.4 (+22.1 to +24.8) | 2/2 | +22.1 | +24.8 | too few pairs |
| input→paint p95 ms | 178.2 | 179.0 | 2 | +0.8 (-16.3 to +18.0) | 1/2 | +18.0 | -16.3 | too few pairs |
| backend pdf job median ms | 27454.8 | 51980.6 | 2 | +24525.8 (+22693.3 to +26358.4) | 2/2 | +22693.3 | +26358.4 | too few pairs |
| backend text to visible median ms | 2287.1 | 2168.7 | 2 | -118.4 (-236.8 to +0.0) | 1/2 | -236.8 | +0.0 | too few pairs |
| click to backend text median ms | 472.1 | 362.9 | 2 | -109.2 (-175.3 to -43.0) | 2/2 | -175.3 | -43.0 | too few pairs |
| click to visible text median ms | 2759.1 | 2531.6 | 2 | -227.6 (-412.1 to -43.0) | 2/2 | -412.1 | -43.0 | too few pairs |
| demo open median ms | 371.0 | 346.9 | 2 | -24.1 (-25.5 to -22.7) | 2/2 | -25.5 | -22.7 | too few pairs |
| graph open median ms | 570.0 | 406.9 | 2 | -163.1 (-171.2 to -155.0) | 2/2 | -171.2 | -155.0 | too few pairs |
| lesson open median ms | 1228.8 | 1017.7 | 2 | -211.1 (-237.8 to -184.3) | 2/2 | -184.3 | -237.8 | too few pairs |
| pdf open median ms | 1032.9 | 1196.6 | 2 | +163.7 (+144.0 to +183.3) | 2/2 | +183.3 | +144.0 | too few pairs |
| reader open median ms | 792.8 | 853.8 | 2 | +60.9 (-62.5 to +184.4) | 1/2 | +184.4 | -62.5 | too few pairs |
| switch median ms | 335.3 | 333.8 | 2 | -1.5 (-12.9 to +9.9) | 1/2 | -12.9 | +9.9 | too few pairs |
| terminal open median ms | 566.5 | 514.5 | 2 | -52.0 (-61.5 to -42.5) | 2/2 | -61.5 | -42.5 | too few pairs |
| terminal print median ms | 235.8 | 178.4 | 2 | -57.3 (-88.1 to -26.6) | 2/2 | -26.6 | -88.1 | too few pairs |
| terminal return median ms | 278.5 | 252.2 | 2 | -26.3 (-175.3 to +122.6) | 1/2 | +122.6 | -175.3 | too few pairs |
| switch p95 ms | 953.1 | 745.5 | 2 | -207.6 (-422.9 to +7.7) | 1/2 | -422.9 | +7.7 | too few pairs |
| backend_pdf frame gap p95 ms | 2124.9 | 116.7 | 2 | -2008.2 (-2583.2 to -1433.2) | 2/2 | -2583.2 | -1433.2 | too few pairs |
| backend_pdf frame gap max ms | 2616.6 | 941.6 | 2 | -1674.9 (-1716.5 to -1633.3) | 2/2 | -1716.5 | -1633.3 | too few pairs |
| graph_pan_zoom frame gap p95 ms | 41.7 | 33.4 | 2 | -8.3 (-16.6 to +0.0) | 1/2 | -16.6 | +0.0 | too few pairs |
| graph_pan_zoom frame gap max ms | 151.4 | 174.8 | 2 | +23.3 (+13.3 to +33.4) | 2/2 | +33.4 | +13.3 | too few pairs |
| lesson_scroll frame gap p95 ms | 75.1 | 66.7 | 2 | -8.4 (-16.7 to -0.1) | 2/2 | -16.7 | -0.1 | too few pairs |
| lesson_scroll frame gap max ms | 333.4 | 291.6 | 2 | -41.7 (-266.8 to +183.3) | 1/2 | -266.8 | +183.3 | too few pairs |
| pdf_scroll frame gap p95 ms | 75.0 | 66.7 | 2 | -8.3 (-16.6 to +0.0) | 1/2 | -16.6 | +0.0 | too few pairs |
| pdf_scroll frame gap max ms | 308.4 | 341.6 | 2 | +33.3 (-16.7 to +83.3) | 1/2 | -16.7 | +83.3 | too few pairs |
| stream frame gap p95 ms | 973.2 | 808.2 | 2 | -165.0 (-366.7 to +36.7) | 1/2 | -366.7 | +36.7 | too few pairs |
| stream frame gap max ms | 1025.0 | 999.8 | 2 | -25.2 (-150.4 to +100.0) | 1/2 | -150.4 | +100.0 | too few pairs |
| terminal_print frame gap p95 ms | 66.7 | 50.0 | 2 | -16.6 (-33.2 to +0.0) | 1/2 | +0.0 | -33.2 | too few pairs |
| terminal_print frame gap max ms | 66.7 | 50.0 | 2 | -16.6 (-33.2 to +0.0) | 1/2 | +0.0 | -33.2 | too few pairs |
| long tasks total ms | 27697.0 | 32320.5 | 2 | +4623.5 (+3971.0 to +5276.0) | 2/2 | +5276.0 | +3971.0 | too few pairs |
| JS heap after close MB | 30.7 | 31.1 | 2 | +0.3 (+0.2 to +0.5) | 2/2 | +0.2 | +0.5 | too few pairs |
| backend-pdf backend process footprint before MB | n/a | n/a | 0 |  |  |  |  | not measured |
| backend-pdf backend process footprint sampled peak MB | n/a | n/a | 0 |  |  |  |  | not measured |
| backend-pdf backend process footprint after settle MB | n/a | n/a | 0 |  |  |  |  | not measured |
