# qt vs qt-mesa-egl-mmap-16k

Every variant against **qt** (A), round by round.
- revision: 1b72aaa87ebe0863f97f2f3f80525e40b5e94c1d
- app_build: 7faf93532cf56326
- engine: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) QtWebEngine/6.140.0 Chrome/140.0.0.0 Safari/537.36
- compositor: wayland
- window_system: wayland
- gpu_renderer: ANGLE (AMD, AMD Radeon Graphics (radeonsi renoir ACO DRM 3.64 7.3.11-arch1-2), OpenGL ES 3.2 Mesa 26.3.3-arch1.1)
- width: 1920
- height: 1080
- scale: 1
- `differs`: all pairs (at least 3) agree in sign and the median difference is above the floor (input→paint 5, frame gap 17, long tasks 500, CPU % 1, CPU s 2, MB 10, ms 50).

## qt-mesa-egl-mmap-16k (B) against qt (A)

| metric | A median | B median | pairs | B−A median (range) | same sign | B−A, A first | B−A, B first | verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| startup lifespan_log ms | 2646.0 | 3054.0 | 3 | +408.0 (+345.0 to +671.0) | 3/3 | +508.0 | +408.0 | differs |
| startup server_answers ms | 2838.0 | 3241.0 | 3 | +403.0 (+374.0 to +663.0) | 3/3 | +518.5 | +403.0 | differs |
| startup navigated ms | 2858.0 | 3261.0 | 3 | +403.0 (+374.0 to +664.0) | 3/3 | +519.0 | +403.0 | differs |
| startup interactive ms | 3743.0 | 4142.0 | 3 | +463.0 (+399.0 to +802.0) | 3/3 | +632.5 | +399.0 | differs |
| idle footprint MB | 531.9 | 494.8 | 3 | -37.4 (-43.0 to -37.2) | 3/3 | -40.2 | -37.2 | differs |
| sampled peak footprint MB | 1295.6 | 1240.2 | 3 | -63.3 (-102.6 to -3.3) | 3/3 | -33.3 | -102.6 | differs |
| pdf open footprint MB | 916.2 | 876.5 | 3 | -49.1 (-73.1 to -8.4) | 3/3 | -28.7 | -73.1 | differs |
| graph open footprint MB | 871.7 | 829.4 | 3 | -47.8 (-73.0 to -8.8) | 3/3 | -28.3 | -73.0 | differs |
| closed footprint MB | 1005.6 | 1002.3 | 3 | -7.1 (-45.9 to +20.6) | 2/3 | +6.8 | -45.9 | no difference seen |
| closed+10s footprint MB | 841.2 | 860.2 | 3 | +19.0 (-47.4 to +20.1) | 2/3 | +19.6 | -47.4 | unclear |
| closed+60s footprint MB | 841.3 | 860.2 | 3 | +18.9 (-47.4 to +21.1) | 2/3 | +20.0 | -47.4 | unclear |
| growth first→last cycle footprint MB | 33.5 | 102.3 | 3 | +68.8 (-11.5 to +71.4) | 2/3 | +29.9 | +68.8 | unclear |
| idle all-in footprint MB | 531.9 | 494.8 | 3 | -37.4 (-43.0 to -37.2) | 3/3 | -40.2 | -37.2 | differs |
| sampled peak all-in footprint MB | 1296.8 | 1241.3 | 3 | -63.4 (-102.7 to -3.3) | 3/3 | -33.3 | -102.7 | differs |
| pdf open all-in footprint MB | 916.8 | 877.1 | 3 | -49.1 (-73.1 to -8.4) | 3/3 | -28.7 | -73.1 | differs |
| graph open all-in footprint MB | 872.3 | 830.0 | 3 | -47.8 (-73.1 to -8.8) | 3/3 | -28.3 | -73.1 | differs |
| closed all-in footprint MB | 1006.7 | 1003.4 | 3 | -7.1 (-46.0 to +20.6) | 2/3 | +6.8 | -46.0 | no difference seen |
| closed+10s all-in footprint MB | 842.4 | 861.4 | 3 | +19.0 (-47.5 to +20.1) | 2/3 | +19.6 | -47.5 | unclear |
| closed+60s all-in footprint MB | 842.4 | 861.3 | 3 | +18.9 (-47.5 to +21.1) | 2/3 | +20.0 | -47.5 | unclear |
| growth first→last cycle all-in footprint MB | 33.5 | 102.3 | 3 | +68.8 (-11.5 to +71.4) | 2/3 | +29.9 | +68.8 | unclear |
| idle PSS MB | 531.9 | 494.8 | 3 | -37.4 (-43.0 to -37.2) | 3/3 | -40.2 | -37.2 | differs |
| sampled peak PSS MB | 1295.6 | 1240.2 | 3 | -63.3 (-102.6 to -3.3) | 3/3 | -33.3 | -102.6 | differs |
| pdf open PSS MB | 916.2 | 876.5 | 3 | -49.1 (-73.1 to -8.4) | 3/3 | -28.7 | -73.1 | differs |
| graph open PSS MB | 871.7 | 829.4 | 3 | -47.7 (-73.0 to -8.8) | 3/3 | -28.3 | -73.0 | differs |
| closed PSS MB | 1005.6 | 1002.3 | 3 | -7.0 (-45.9 to +20.6) | 2/3 | +6.8 | -45.9 | no difference seen |
| closed+10s PSS MB | 841.2 | 860.2 | 3 | +19.0 (-47.4 to +20.2) | 2/3 | +19.6 | -47.4 | unclear |
| closed+60s PSS MB | 841.3 | 860.2 | 3 | +18.9 (-47.4 to +21.2) | 2/3 | +20.0 | -47.4 | unclear |
| growth first→last cycle PSS MB | 33.5 | 102.3 | 3 | +68.8 (-11.5 to +71.4) | 2/3 | +30.0 | +68.8 | unclear |
| idle SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| sampled peak SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (-0.1 to +0.0) | 0/3 | -0.0 | +0.0 | no difference seen |
| pdf open SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (-0.0 to +0.0) | 0/3 | -0.0 | +0.0 | no difference seen |
| graph open SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (-0.0 to +0.0) | 0/3 | -0.0 | +0.0 | no difference seen |
| closed SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (-0.0 to +0.0) | 0/3 | -0.0 | +0.0 | no difference seen |
| closed+10s SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (-0.0 to +0.0) | 0/3 | -0.0 | +0.0 | no difference seen |
| closed+60s SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (-0.0 to +0.0) | 0/3 | -0.0 | +0.0 | no difference seen |
| growth first→last cycle SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (-0.0 to +0.0) | 0/3 | -0.0 | +0.0 | no difference seen |
| idle private MB | 430.4 | 399.7 | 3 | -31.0 (-31.9 to -30.8) | 3/3 | -31.5 | -30.8 | differs |
| sampled peak private MB | 1167.4 | 1121.7 | 3 | -56.9 (-89.8 to +2.8) | 2/3 | -27.1 | -89.8 | unclear |
| pdf open private MB | 798.6 | 766.2 | 3 | -42.6 (-62.9 to -0.5) | 3/3 | -21.6 | -62.9 | differs |
| graph open private MB | 752.5 | 720.1 | 3 | -41.3 (-63.4 to -0.9) | 3/3 | -21.1 | -63.4 | differs |
| closed private MB | 879.4 | 888.7 | 3 | -0.6 (-33.1 to +31.7) | 2/3 | +15.5 | -33.1 | no difference seen |
| closed+10s private MB | 716.6 | 743.3 | 3 | +26.6 (-34.6 to +30.0) | 2/3 | +28.3 | -34.6 | unclear |
| closed+60s private MB | 715.9 | 743.3 | 3 | +27.4 (-34.6 to +30.0) | 2/3 | +28.7 | -34.6 | unclear |
| growth first→last cycle private MB | 31.3 | 102.2 | 3 | +68.8 (-5.2 to +71.2) | 2/3 | +33.0 | +68.8 | unclear |
| idle RSS−shared MB | 315.3 | 298.9 | 3 | -16.6 (-23.3 to -16.4) | 3/3 | -20.0 | -16.4 | differs |
| sampled peak RSS−shared MB | 1054.0 | 1016.9 | 3 | -43.1 (-75.3 to +11.3) | 2/3 | -15.9 | -75.3 | unclear |
| pdf open RSS−shared MB | 682.0 | 662.3 | 3 | -28.5 (-48.5 to +7.8) | 2/3 | -10.3 | -48.5 | unclear |
| graph open RSS−shared MB | 638.3 | 616.0 | 3 | -27.2 (-49.0 to +7.4) | 2/3 | -9.9 | -49.0 | unclear |
| closed RSS−shared MB | 763.9 | 784.0 | 3 | +13.1 (-18.6 to +40.1) | 2/3 | +26.6 | -18.6 | unclear |
| closed+10s RSS−shared MB | 599.6 | 638.6 | 3 | +38.5 (-20.0 to +40.3) | 2/3 | +39.4 | -20.0 | unclear |
| closed+60s RSS−shared MB | 599.7 | 638.6 | 3 | +38.5 (-20.1 to +40.3) | 2/3 | +39.4 | -20.1 | unclear |
| growth first→last cycle RSS−shared MB | 32.7 | 102.2 | 3 | +68.8 (-4.8 to +69.8) | 2/3 | +32.5 | +68.8 | unclear |
| idle cgroup MB | 346.7 | 326.3 | 3 | -20.4 (-26.7 to +66.2) | 2/3 | +19.8 | -20.4 | unclear |
| sampled peak cgroup MB | 1141.6 | 1121.1 | 3 | +16.9 (-89.8 to +48.2) | 2/3 | +32.5 | -89.8 | unclear |
| pdf open cgroup MB | 751.2 | 740.7 | 3 | +3.1 (-59.2 to +77.0) | 2/3 | +40.0 | -59.2 | no difference seen |
| graph open cgroup MB | 693.2 | 684.3 | 3 | +2.6 (-59.3 to +78.3) | 2/3 | +40.5 | -59.3 | no difference seen |
| closed cgroup MB | 815.0 | 849.7 | 3 | +34.7 (-32.1 to +145.5) | 2/3 | +90.1 | -32.1 | unclear |
| closed+10s cgroup MB | 645.8 | 699.8 | 3 | +34.6 (-34.9 to +172.2) | 2/3 | +103.4 | -34.9 | unclear |
| closed+60s cgroup MB | 645.6 | 700.6 | 3 | +34.8 (-33.5 to +173.0) | 2/3 | +103.9 | -33.5 | unclear |
| growth first→last cycle cgroup MB | 34.5 | 106.8 | 3 | +69.5 (-4.4 to +114.4) | 2/3 | +55.0 | +69.5 | unclear |
| backend-pdf host footprint before MB | 426.1 | 392.3 | 3 | -34.7 (-39.5 to -30.2) | 3/3 | -34.9 | -34.7 | differs |
| backend-pdf host footprint sampled peak MB | 712.3 | 677.3 | 3 | -35.0 (-39.6 to -30.1) | 3/3 | -34.8 | -35.0 | differs |
| backend-pdf host footprint after settle MB | 444.9 | 410.9 | 3 | -34.0 (-43.1 to -29.7) | 3/3 | -36.4 | -34.0 | differs |
| backend-pdf app footprint before MB | 991.6 | 929.6 | 3 | -70.0 (-104.3 to -11.3) | 3/3 | -40.6 | -104.3 | differs |
| backend-pdf app footprint sampled peak MB | 1235.4 | 1174.4 | 3 | -32.6 (-81.2 to -27.6) | 3/3 | -30.1 | -81.2 | differs |
| backend-pdf app footprint after settle MB | 972.6 | 933.1 | 3 | -31.2 (-96.5 to +28.3) | 2/3 | -1.4 | -96.5 | unclear |
| backend-pdf input→paint p50 ms | 39.6 | 40.6 | 3 | -0.2 (-2.5 to +10.9) | 2/3 | -1.4 | +10.9 | no difference seen |
| backend-pdf input→paint p95 ms | 126.9 | 125.1 | 3 | +26.7 (-35.6 to +33.7) | 2/3 | -4.5 | +33.7 | unclear |
| idle CPU % | 2.7 | 2.4 | 3 | -0.5 (-1.0 to -0.2) | 3/3 | -0.6 | -0.5 | no difference seen |
| app CPU s | 181.5 | 179.3 | 3 | -1.1 (-2.2 to +0.4) | 2/3 | -0.9 | -1.1 | no difference seen |
| input→paint p50 ms | 18.9 | 19.8 | 3 | +1.3 (+0.2 to +1.4) | 3/3 | +0.8 | +1.3 | no difference seen |
| input→paint p95 ms | 81.9 | 81.5 | 3 | -0.4 (-4.1 to +4.1) | 2/3 | -0.0 | -0.4 | no difference seen |
| backend pdf job median ms | 14799.8 | 15489.9 | 3 | +1202.1 (+81.2 to +1206.5) | 3/3 | +641.7 | +1206.5 | differs |
| backend text to visible median ms | 719.3 | 751.5 | 3 | +9.0 (-30.0 to +63.0) | 2/3 | +16.5 | +9.0 | no difference seen |
| click to backend text median ms | 171.5 | 172.0 | 3 | -0.6 (-10.1 to +20.3) | 2/3 | +5.1 | -0.6 | no difference seen |
| click to visible text median ms | 890.8 | 900.1 | 3 | +8.5 (-40.1 to +83.3) | 2/3 | +21.6 | +8.5 | no difference seen |
| demo open median ms | 128.6 | 127.5 | 3 | -1.1 (-30.2 to +8.7) | 2/3 | -15.6 | +8.7 | no difference seen |
| graph open median ms | 258.6 | 276.0 | 3 | +21.2 (-18.4 to +22.2) | 2/3 | +21.7 | -18.4 | no difference seen |
| lesson open median ms | 618.8 | 638.5 | 3 | +10.4 (-29.0 to +43.1) | 2/3 | +26.8 | -29.0 | no difference seen |
| pdf open median ms | 624.0 | 634.0 | 3 | +19.8 (-5.4 to +20.5) | 2/3 | +7.6 | +19.8 | no difference seen |
| reader open median ms | 446.9 | 492.6 | 3 | +34.1 (+13.1 to +45.8) | 3/3 | +39.9 | +13.1 | no difference seen |
| switch median ms | 147.4 | 149.1 | 3 | +1.6 (-2.8 to +3.6) | 2/3 | -0.6 | +3.6 | no difference seen |
| terminal open median ms | 232.2 | 275.4 | 3 | +43.9 (+8.2 to +44.8) | 3/3 | +26.5 | +43.9 | no difference seen |
| terminal print median ms | 141.1 | 135.3 | 3 | -2.2 (-19.9 to -1.0) | 3/3 | -11.1 | -1.0 | no difference seen |
| terminal return median ms | 106.4 | 97.5 | 3 | -0.3 (-30.5 to +6.6) | 2/3 | -11.9 | -0.3 | no difference seen |
| switch p95 ms | 349.6 | 363.4 | 3 | +11.8 (-22.1 to +13.8) | 2/3 | -5.2 | +13.8 | no difference seen |
| backend_pdf frame gap p95 ms | 1483.3 | 1500.0 | 3 | +100.0 (-16.6 to +650.0) | 2/3 | +41.7 | +650.0 | unclear |
| backend_pdf frame gap max ms | 1683.3 | 2349.9 | 3 | +583.3 (+0.0 to +683.3) | 2/3 | +633.3 | +0.0 | unclear |
| graph_pan_zoom frame gap p95 ms | 16.8 | 16.8 | 3 | +0.0 (-0.1 to +0.0) | 0/3 | +0.0 | -0.1 | no difference seen |
| graph_pan_zoom frame gap max ms | 150.0 | 150.0 | 3 | +0.0 (+0.0 to +0.1) | 0/3 | +0.0 | +0.1 | no difference seen |
| lesson_scroll frame gap p95 ms | 16.8 | 33.2 | 3 | +16.4 (+0.0 to +16.5) | 2/3 | +8.2 | +16.4 | no difference seen |
| lesson_scroll frame gap max ms | 200.0 | 200.0 | 3 | +0.0 (-0.1 to +16.7) | 0/3 | +8.3 | +0.0 | no difference seen |
| pdf_scroll frame gap p95 ms | 33.4 | 33.4 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| pdf_scroll frame gap max ms | 333.3 | 316.6 | 3 | -16.7 (-50.0 to -0.1) | 3/3 | -8.4 | -50.0 | no difference seen |
| stream frame gap p95 ms | 61.3 | 50.1 | 3 | -1.3 (-16.7 to +0.1) | 2/3 | -9.0 | +0.1 | no difference seen |
| stream frame gap max ms | 716.5 | 700.0 | 3 | -16.7 (-116.5 to +66.5) | 2/3 | +24.9 | -116.5 | no difference seen |
| terminal_print frame gap p95 ms | 66.7 | 66.6 | 3 | -0.1 (-16.8 to +0.0) | 2/3 | -8.4 | -0.1 | no difference seen |
| terminal_print frame gap max ms | 66.7 | 66.6 | 3 | -0.1 (-16.8 to +0.0) | 2/3 | -8.4 | -0.1 | no difference seen |
| long tasks total ms | 18231.0 | 18009.0 | 3 | -73.0 (-598.0 to +823.0) | 2/3 | +112.5 | -73.0 | no difference seen |
| JS heap after close MB | 32.5 | 32.4 | 3 | -0.1 (-0.3 to +0.0) | 2/3 | -0.0 | -0.3 | no difference seen |
