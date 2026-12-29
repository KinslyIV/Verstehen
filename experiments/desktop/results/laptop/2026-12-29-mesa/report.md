# qt vs qt-mesa-egl

Every variant against **qt** (A), round by round.
- revision: 5d34fa6e46f0b289019bbe5e86902b3c8f37050d
- app_build: 7faf93532cf56326
- engine: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) QtWebEngine/6.140.0 Chrome/140.0.0.0 Safari/537.36
- compositor: wayland
- window_system: wayland
- gpu_renderer: ANGLE (AMD, AMD Radeon Graphics (radeonsi renoir ACO DRM 3.64 7.3.11-arch1-2), OpenGL ES 3.2 Mesa 26.3.3-arch1.1)
- width: 1920
- height: 1080
- scale: 1
- `differs`: all pairs (at least 3) agree in sign and the median difference is above the floor (input→paint 5, frame gap 17, long tasks 500, CPU % 1, CPU s 2, MB 10, ms 50).

## qt-mesa-egl (B) against qt (A)

| metric | A median | B median | pairs | B−A median (range) | same sign | B−A, A first | B−A, B first | verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| startup lifespan_log ms | 2808.0 | 3191.0 | 3 | +453.0 (+301.0 to +909.0) | 3/3 | +605.0 | +453.0 | differs |
| startup server_answers ms | 2993.0 | 3380.0 | 3 | +461.0 (+96.0 to +905.0) | 3/3 | +500.5 | +461.0 | differs |
| startup navigated ms | 3013.0 | 3400.0 | 3 | +461.0 (+96.0 to +905.0) | 3/3 | +500.5 | +461.0 | differs |
| startup interactive ms | 3882.0 | 4345.0 | 3 | +565.0 (+79.0 to +969.0) | 3/3 | +524.0 | +565.0 | differs |
| idle footprint MB | 549.0 | 517.6 | 3 | -32.8 (-34.8 to -3.8) | 3/3 | -19.3 | -32.8 | differs |
| sampled peak footprint MB | 1292.1 | 1279.2 | 3 | +7.8 (-41.1 to +27.7) | 2/3 | -16.6 | +27.7 | no difference seen |
| pdf open footprint MB | 925.0 | 915.7 | 3 | -0.0 (-35.8 to +1.5) | 2/3 | -17.2 | -0.0 | no difference seen |
| graph open footprint MB | 878.2 | 869.4 | 3 | +1.3 (-38.7 to +2.9) | 2/3 | -18.7 | +2.9 | no difference seen |
| closed footprint MB | 1062.3 | 964.8 | 3 | -106.0 (-118.4 to -97.5) | 3/3 | -101.8 | -118.4 | differs |
| closed+10s footprint MB | 921.0 | 814.6 | 3 | -103.1 (-106.4 to -100.8) | 3/3 | -104.8 | -100.8 | differs |
| closed+60s footprint MB | 921.1 | 814.6 | 3 | -102.6 (-106.4 to -100.7) | 3/3 | -104.5 | -100.7 | differs |
| growth first→last cycle footprint MB | 102.4 | 24.1 | 3 | -84.7 (-144.8 to -66.4) | 3/3 | -75.6 | -144.8 | differs |
| idle all-in footprint MB | 549.0 | 517.6 | 3 | -32.8 (-34.8 to -3.8) | 3/3 | -19.3 | -32.8 | differs |
| sampled peak all-in footprint MB | 1293.3 | 1280.3 | 3 | +7.9 (-41.3 to +27.7) | 2/3 | -16.7 | +27.7 | no difference seen |
| pdf open all-in footprint MB | 925.5 | 916.3 | 3 | -0.0 (-35.9 to +1.5) | 2/3 | -17.2 | -0.0 | no difference seen |
| graph open all-in footprint MB | 878.7 | 869.9 | 3 | +1.3 (-38.8 to +2.9) | 2/3 | -18.7 | +2.9 | no difference seen |
| closed all-in footprint MB | 1063.5 | 965.9 | 3 | -106.0 (-118.4 to -97.6) | 3/3 | -101.8 | -118.4 | differs |
| closed+10s all-in footprint MB | 922.3 | 815.7 | 3 | -103.0 (-106.5 to -100.8) | 3/3 | -104.8 | -100.8 | differs |
| closed+60s all-in footprint MB | 922.3 | 815.8 | 3 | -102.5 (-106.5 to -100.7) | 3/3 | -104.5 | -100.7 | differs |
| growth first→last cycle all-in footprint MB | 102.4 | 24.1 | 3 | -84.6 (-144.8 to -66.3) | 3/3 | -75.5 | -144.8 | differs |
| idle PSS MB | 549.0 | 517.6 | 3 | -32.8 (-34.8 to -3.8) | 3/3 | -19.3 | -32.8 | differs |
| sampled peak PSS MB | 1292.1 | 1279.2 | 3 | +7.8 (-41.6 to +27.7) | 2/3 | -16.9 | +27.7 | no difference seen |
| pdf open PSS MB | 925.0 | 915.7 | 3 | -0.0 (-36.1 to +1.5) | 2/3 | -17.3 | -0.0 | no difference seen |
| graph open PSS MB | 878.2 | 869.4 | 3 | +1.3 (-39.0 to +2.9) | 2/3 | -18.9 | +2.9 | no difference seen |
| closed PSS MB | 1062.3 | 964.5 | 3 | -106.0 (-118.4 to -97.8) | 3/3 | -101.9 | -118.4 | differs |
| closed+10s PSS MB | 921.0 | 814.3 | 3 | -103.1 (-106.7 to -100.8) | 3/3 | -104.9 | -100.8 | differs |
| closed+60s PSS MB | 921.1 | 814.3 | 3 | -102.6 (-106.7 to -100.7) | 3/3 | -104.7 | -100.7 | differs |
| growth first→last cycle PSS MB | 102.4 | 24.1 | 3 | -84.7 (-144.8 to -66.7) | 3/3 | -75.7 | -144.8 | differs |
| idle SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| sampled peak SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.5) | 0/3 | +0.3 | +0.0 | no difference seen |
| pdf open SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.3) | 0/3 | +0.1 | +0.0 | no difference seen |
| graph open SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.2) | 0/3 | +0.1 | +0.0 | no difference seen |
| closed SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.3) | 0/3 | +0.1 | +0.0 | no difference seen |
| closed+10s SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.3) | 0/3 | +0.1 | +0.0 | no difference seen |
| closed+60s SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.3) | 0/3 | +0.1 | +0.0 | no difference seen |
| growth first→last cycle SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.3) | 0/3 | +0.1 | +0.0 | no difference seen |
| idle private MB | 436.9 | 423.9 | 3 | -15.6 (-20.2 to +26.4) | 2/3 | +5.4 | -20.2 | unclear |
| sampled peak private MB | 1155.6 | 1192.9 | 3 | +34.8 (-20.0 to +49.6) | 2/3 | +14.8 | +34.8 | unclear |
| pdf open private MB | 797.7 | 810.4 | 3 | +12.7 (-15.7 to +33.8) | 2/3 | +9.1 | +12.7 | unclear |
| graph open private MB | 752.3 | 767.5 | 3 | +15.1 (-17.6 to +34.2) | 2/3 | +8.3 | +15.1 | unclear |
| closed private MB | 930.9 | 865.2 | 3 | -74.9 (-106.3 to -55.6) | 3/3 | -65.3 | -106.3 | differs |
| closed+10s private MB | 789.6 | 728.1 | 3 | -83.8 (-88.6 to -52.6) | 3/3 | -68.2 | -88.6 | differs |
| closed+60s private MB | 789.6 | 728.0 | 3 | -83.8 (-88.6 to -52.7) | 3/3 | -68.2 | -88.6 | differs |
| growth first→last cycle private MB | 102.3 | 24.0 | 3 | -75.4 (-144.8 to -63.7) | 3/3 | -69.5 | -144.8 | differs |
| idle RSS−shared MB | 329.6 | 316.3 | 3 | -9.3 (-13.3 to -9.2) | 3/3 | -9.3 | -13.3 | no difference seen |
| sampled peak RSS−shared MB | 1045.1 | 1073.3 | 3 | +40.9 (-10.0 to +42.6) | 2/3 | +15.4 | +42.6 | unclear |
| pdf open RSS−shared MB | 686.4 | 685.2 | 3 | -0.8 (-6.6 to +20.0) | 2/3 | -3.7 | +20.0 | no difference seen |
| graph open RSS−shared MB | 640.9 | 638.3 | 3 | +0.7 (-8.5 to +22.5) | 2/3 | -3.9 | +22.5 | no difference seen |
| closed RSS−shared MB | 820.3 | 757.0 | 3 | -64.2 (-98.6 to -63.4) | 3/3 | -63.8 | -98.6 | differs |
| closed+10s RSS−shared MB | 679.1 | 610.7 | 3 | -72.3 (-80.8 to -59.2) | 3/3 | -65.7 | -80.8 | differs |
| closed+60s RSS−shared MB | 679.1 | 610.7 | 3 | -72.3 (-80.8 to -59.2) | 3/3 | -65.7 | -80.8 | differs |
| growth first→last cycle RSS−shared MB | 102.3 | 43.4 | 3 | -58.9 (-144.8 to -50.2) | 3/3 | -54.5 | -144.8 | differs |
| idle cgroup MB | 345.5 | 390.6 | 3 | +45.1 (+13.3 to +260.5) | 3/3 | +136.9 | +45.1 | differs |
| sampled peak cgroup MB | 1120.3 | 1216.6 | 3 | +96.3 (-7.3 to +152.4) | 2/3 | +72.5 | +96.3 | unclear |
| pdf open cgroup MB | 750.8 | 821.5 | 3 | +70.6 (+8.8 to +189.1) | 3/3 | +98.9 | +70.6 | differs |
| graph open cgroup MB | 694.1 | 766.5 | 3 | +72.5 (+7.7 to +187.9) | 3/3 | +97.8 | +72.5 | differs |
| closed cgroup MB | 924.8 | 898.8 | 3 | -54.2 (-61.5 to +53.3) | 2/3 | -4.1 | -54.2 | unclear |
| closed+10s cgroup MB | 778.6 | 767.0 | 3 | -37.3 (-70.3 to +61.7) | 2/3 | -4.3 | -37.3 | unclear |
| closed+60s cgroup MB | 778.2 | 767.5 | 3 | -36.8 (-70.0 to +62.6) | 2/3 | -3.7 | -36.8 | unclear |
| growth first→last cycle cgroup MB | 107.2 | 34.5 | 3 | -74.8 (-141.3 to -34.4) | 3/3 | -54.6 | -141.3 | differs |
| backend-pdf host footprint before MB | 430.7 | 404.0 | 3 | -27.4 (-36.0 to -9.9) | 3/3 | -23.0 | -27.4 | differs |
| backend-pdf host footprint sampled peak MB | 715.5 | 688.1 | 3 | -29.8 (-34.9 to -9.8) | 3/3 | -22.3 | -29.8 | differs |
| backend-pdf host footprint after settle MB | 448.4 | 423.2 | 3 | -26.5 (-36.1 to -10.3) | 3/3 | -23.2 | -26.5 | differs |
| backend-pdf app footprint before MB | 980.3 | 970.9 | 3 | -7.7 (-25.1 to -5.7) | 3/3 | -16.4 | -5.7 | no difference seen |
| backend-pdf app footprint sampled peak MB | 1236.9 | 1219.6 | 3 | -17.3 (-50.7 to -1.2) | 3/3 | -25.9 | -17.3 | differs |
| backend-pdf app footprint after settle MB | 1019.0 | 940.8 | 3 | -37.2 (-104.9 to -36.8) | 3/3 | -70.8 | -37.2 | differs |
| backend-pdf input→paint p50 ms | 46.7 | 44.2 | 3 | -0.2 (-2.5 to +4.1) | 2/3 | +2.0 | -2.5 | no difference seen |
| backend-pdf input→paint p95 ms | 168.2 | 107.2 | 3 | -38.7 (-110.2 to -37.9) | 3/3 | -74.0 | -38.7 | differs |
| idle CPU % | 2.7 | 2.7 | 3 | -0.1 (-0.4 to +0.1) | 2/3 | -0.2 | -0.1 | no difference seen |
| app CPU s | 94.2 | 96.6 | 3 | +3.0 (-0.1 to +4.0) | 2/3 | +1.9 | +3.0 | unclear |
| input→paint p50 ms | 14.2 | 13.6 | 3 | -0.6 (-0.7 to -0.4) | 3/3 | -0.5 | -0.6 | no difference seen |
| input→paint p95 ms | 29.4 | 32.1 | 3 | -0.2 (-0.7 to +7.7) | 2/3 | +3.8 | -0.7 | no difference seen |
| backend pdf job median ms | 15007.4 | 16481.4 | 3 | +443.6 (-918.8 to +3467.6) | 2/3 | +1274.4 | +443.6 | unclear |
| backend text to visible median ms | 788.0 | 852.0 | 3 | +64.0 (-42.6 to +146.9) | 2/3 | +105.4 | -42.6 | unclear |
| click to backend text median ms | 160.3 | 171.9 | 3 | +15.5 (-15.4 to +21.3) | 2/3 | +18.4 | -15.4 | no difference seen |
| click to visible text median ms | 944.5 | 1023.9 | 3 | +79.5 (-58.0 to +168.2) | 2/3 | +123.8 | -58.0 | unclear |
| demo open median ms | 136.1 | 134.2 | 3 | -2.7 (-2.8 to -0.1) | 3/3 | -1.4 | -2.8 | no difference seen |
| graph open median ms | 273.8 | 282.6 | 3 | +11.6 (-7.0 to +17.8) | 2/3 | +14.7 | -7.0 | no difference seen |
| lesson open median ms | 634.7 | 663.0 | 3 | +28.3 (-27.3 to +70.6) | 2/3 | +49.5 | -27.3 | no difference seen |
| pdf open median ms | 591.8 | 635.4 | 3 | +21.0 (+2.4 to +44.0) | 3/3 | +32.5 | +2.4 | no difference seen |
| reader open median ms | 486.4 | 484.1 | 3 | +10.6 (-41.3 to +28.5) | 2/3 | +19.6 | -41.3 | no difference seen |
| switch median ms | 152.1 | 154.0 | 3 | +1.9 (-5.9 to +17.8) | 2/3 | +9.8 | -5.9 | no difference seen |
| terminal open median ms | 252.1 | 285.9 | 3 | +33.8 (-3.0 to +34.3) | 2/3 | +15.4 | +34.3 | no difference seen |
| terminal print median ms | 144.2 | 126.2 | 3 | -18.0 (-56.5 to +9.0) | 2/3 | -37.2 | +9.0 | no difference seen |
| terminal return median ms | 110.1 | 106.4 | 3 | -3.7 (-9.9 to -3.3) | 3/3 | -6.8 | -3.3 | no difference seen |
| switch p95 ms | 350.3 | 305.9 | 3 | -40.7 (-61.6 to -29.0) | 3/3 | -34.9 | -61.6 | no difference seen |
| backend_pdf frame gap p95 ms | 1549.9 | 1500.0 | 3 | -49.9 (-66.6 to +766.7) | 2/3 | +358.4 | -66.6 | unclear |
| backend_pdf frame gap max ms | 1566.6 | 1666.7 | 3 | +83.2 (+66.7 to +150.0) | 3/3 | +108.4 | +83.2 | differs |
| graph_pan_zoom frame gap p95 ms | 16.7 | 16.8 | 3 | +0.0 (+0.0 to +0.1) | 0/3 | +0.1 | +0.0 | no difference seen |
| graph_pan_zoom frame gap max ms | 150.0 | 150.0 | 3 | +16.6 (+0.0 to +16.6) | 2/3 | +8.3 | +16.6 | no difference seen |
| lesson_scroll frame gap p95 ms | 16.8 | 33.3 | 3 | +16.5 (+0.0 to +16.5) | 2/3 | +16.5 | +0.0 | no difference seen |
| lesson_scroll frame gap max ms | 183.3 | 233.3 | 3 | +50.0 (+16.7 to +50.0) | 3/3 | +50.0 | +16.7 | differs |
| pdf_scroll frame gap p95 ms | 33.4 | 33.4 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| pdf_scroll frame gap max ms | 316.7 | 333.3 | 3 | +0.0 (-33.4 to +100.0) | 0/3 | +50.0 | -33.4 | no difference seen |
| stream frame gap p95 ms | 50.1 | 66.7 | 3 | +16.6 (+6.6 to +49.9) | 3/3 | +33.2 | +6.6 | no difference seen |
| stream frame gap max ms | 649.9 | 766.6 | 3 | +116.7 (-66.7 to +249.9) | 2/3 | +91.6 | +116.7 | unclear |
| terminal_print frame gap p95 ms | 66.7 | 66.6 | 3 | +0.1 (-16.8 to +16.6) | 2/3 | -8.3 | +16.6 | no difference seen |
| terminal_print frame gap max ms | 66.7 | 66.6 | 3 | +0.1 (-16.8 to +16.6) | 2/3 | -8.3 | +16.6 | no difference seen |
| long tasks total ms | 10323.0 | 10825.0 | 3 | +391.0 (-262.0 to +3219.0) | 2/3 | +1478.5 | +391.0 | no difference seen |
| JS heap after close MB | 32.9 | 32.6 | 3 | -0.4 (-12.1 to -0.1) | 3/3 | -0.3 | -12.1 | no difference seen |
