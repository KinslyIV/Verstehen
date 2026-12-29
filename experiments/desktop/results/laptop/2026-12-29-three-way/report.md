# qt-nosandbox vs split-qt-nosandbox vs cef

Every variant against **qt-nosandbox** (A), round by round.
- revision: 06a33fb1ba9970afb25ad12c860a8992aa02e23f
- app_build: 7faf93532cf56326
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
| startup lifespan_log ms | 3392.0 | 2733.0 | 3 | -674.0 (-745.0 to -98.0) | 3/3 | -421.5 | -674.0 | differs |
| startup server_answers ms | 3577.0 | 2713.0 | 3 | -927.0 (-951.0 to -289.0) | 3/3 | -620.0 | -927.0 | differs |
| startup navigated ms | 3597.0 | 2733.0 | 3 | -928.0 (-950.0 to -289.0) | 3/3 | -619.5 | -928.0 | differs |
| startup interactive ms | 4487.0 | 3376.0 | 3 | -1162.0 (-1202.0 to -567.0) | 3/3 | -884.5 | -1162.0 | differs |
| idle footprint MB | 544.9 | 520.6 | 3 | -16.5 (-29.3 to -3.5) | 3/3 | -10.0 | -29.3 | differs |
| sampled peak footprint MB | 1372.3 | 1303.2 | 3 | +24.9 (-90.3 to +131.1) | 2/3 | +78.0 | -90.3 | unclear |
| pdf open footprint MB | 971.1 | 910.6 | 3 | -8.8 (-74.1 to -6.1) | 3/3 | -7.5 | -74.1 | no difference seen |
| graph open footprint MB | 921.8 | 862.7 | 3 | -9.2 (-71.5 to -7.9) | 3/3 | -8.6 | -71.5 | no difference seen |
| closed footprint MB | 1055.1 | 947.2 | 3 | -57.3 (-111.5 to +19.9) | 2/3 | -18.7 | -111.5 | unclear |
| closed+10s footprint MB | 896.2 | 834.2 | 3 | -38.8 (-75.3 to +6.4) | 2/3 | -16.2 | -75.3 | unclear |
| closed+60s footprint MB | 896.3 | 834.2 | 3 | -38.8 (-76.6 to +6.4) | 2/3 | -16.2 | -76.6 | unclear |
| growth first→last cycle footprint MB | 35.0 | 42.0 | 3 | +14.7 (-26.6 to +36.1) | 2/3 | -6.0 | +36.1 | unclear |
| idle all-in footprint MB | 544.9 | 520.6 | 3 | -16.5 (-29.3 to -3.5) | 3/3 | -10.0 | -29.3 | differs |
| sampled peak all-in footprint MB | 1373.4 | 1304.2 | 3 | +24.9 (-90.4 to +131.1) | 2/3 | +78.0 | -90.4 | unclear |
| pdf open all-in footprint MB | 971.6 | 911.1 | 3 | -8.8 (-74.1 to -6.1) | 3/3 | -7.5 | -74.1 | no difference seen |
| graph open all-in footprint MB | 922.3 | 863.3 | 3 | -9.2 (-71.6 to -7.9) | 3/3 | -8.6 | -71.6 | no difference seen |
| closed all-in footprint MB | 1056.1 | 948.2 | 3 | -57.2 (-111.5 to +19.9) | 2/3 | -18.7 | -111.5 | unclear |
| closed+10s all-in footprint MB | 897.3 | 835.2 | 3 | -38.8 (-75.3 to +6.4) | 2/3 | -16.2 | -75.3 | unclear |
| closed+60s all-in footprint MB | 897.4 | 835.2 | 3 | -38.8 (-76.6 to +6.4) | 2/3 | -16.2 | -76.6 | unclear |
| growth first→last cycle all-in footprint MB | 35.0 | 42.0 | 3 | +14.7 (-26.6 to +36.2) | 2/3 | -6.0 | +36.2 | unclear |
| idle PSS MB | 544.9 | 520.6 | 3 | -16.5 (-29.3 to -3.5) | 3/3 | -10.0 | -29.3 | differs |
| sampled peak PSS MB | 1372.3 | 1303.2 | 3 | +24.9 (-90.4 to +131.1) | 2/3 | +78.0 | -90.4 | unclear |
| pdf open PSS MB | 971.1 | 910.6 | 3 | -8.8 (-74.2 to -6.1) | 3/3 | -7.5 | -74.2 | no difference seen |
| graph open PSS MB | 921.8 | 862.7 | 3 | -9.2 (-71.6 to -7.9) | 3/3 | -8.6 | -71.6 | no difference seen |
| closed PSS MB | 1055.1 | 947.2 | 3 | -57.3 (-111.6 to +19.9) | 2/3 | -18.7 | -111.6 | unclear |
| closed+10s PSS MB | 896.2 | 834.2 | 3 | -38.8 (-75.4 to +6.4) | 2/3 | -16.2 | -75.4 | unclear |
| closed+60s PSS MB | 896.3 | 834.2 | 3 | -38.8 (-76.7 to +6.4) | 2/3 | -16.2 | -76.7 | unclear |
| growth first→last cycle PSS MB | 35.0 | 42.0 | 3 | +14.7 (-26.6 to +36.1) | 2/3 | -6.0 | +36.1 | unclear |
| idle SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| sampled peak SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.1) | 0/3 | +0.0 | +0.1 | no difference seen |
| pdf open SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.1) | 0/3 | +0.0 | +0.1 | no difference seen |
| graph open SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.1) | 0/3 | +0.0 | +0.1 | no difference seen |
| closed SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.1) | 0/3 | +0.0 | +0.1 | no difference seen |
| closed+10s SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.1) | 0/3 | +0.0 | +0.1 | no difference seen |
| closed+60s SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.1) | 0/3 | +0.0 | +0.1 | no difference seen |
| growth first→last cycle SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| idle private MB | 457.6 | 423.3 | 3 | -17.7 (-34.3 to -7.6) | 3/3 | -12.6 | -34.3 | differs |
| sampled peak private MB | 1265.9 | 1178.5 | 3 | +20.5 (-87.4 to +128.0) | 2/3 | +74.2 | -87.4 | unclear |
| pdf open private MB | 870.2 | 794.4 | 3 | -14.7 (-75.9 to -12.4) | 3/3 | -13.6 | -75.9 | differs |
| graph open private MB | 822.5 | 749.1 | 3 | -15.1 (-73.4 to -14.2) | 3/3 | -14.7 | -73.4 | differs |
| closed private MB | 969.1 | 840.4 | 3 | -63.6 (-128.7 to +12.0) | 2/3 | -25.8 | -128.7 | unclear |
| closed+10s private MB | 810.4 | 717.8 | 3 | -45.2 (-92.6 to -1.5) | 3/3 | -23.4 | -92.6 | differs |
| closed+60s private MB | 810.4 | 717.3 | 3 | -45.2 (-93.1 to -1.5) | 3/3 | -23.4 | -93.1 | differs |
| growth first→last cycle private MB | 34.9 | 41.9 | 3 | +14.7 (-26.6 to +22.6) | 2/3 | -6.0 | +22.6 | unclear |
| idle RSS−shared MB | 318.6 | 307.7 | 3 | -6.1 (-18.2 to -3.4) | 3/3 | -12.1 | -3.4 | no difference seen |
| sampled peak RSS−shared MB | 1084.9 | 1058.6 | 3 | +19.8 (-54.3 to +139.6) | 2/3 | +79.7 | -54.3 | unclear |
| pdf open RSS−shared MB | 703.4 | 672.5 | 3 | -13.0 (-43.3 to -8.2) | 3/3 | -10.6 | -43.3 | differs |
| graph open RSS−shared MB | 658.1 | 627.3 | 3 | -14.9 (-40.7 to -8.6) | 3/3 | -11.7 | -40.7 | differs |
| closed RSS−shared MB | 802.6 | 714.2 | 3 | -64.3 (-118.3 to +23.6) | 2/3 | -20.3 | -118.3 | unclear |
| closed+10s RSS−shared MB | 664.4 | 591.6 | 3 | -45.9 (-82.3 to +10.1) | 2/3 | -17.9 | -82.3 | unclear |
| closed+60s RSS−shared MB | 664.4 | 591.6 | 3 | -45.9 (-82.3 to +10.1) | 2/3 | -17.9 | -82.3 | unclear |
| growth first→last cycle RSS−shared MB | 34.9 | 41.9 | 3 | +0.6 (-26.6 to +14.7) | 2/3 | -6.0 | +0.6 | no difference seen |
| idle cgroup MB | 624.4 | 333.9 | 3 | -150.1 (-290.5 to +41.6) | 2/3 | -220.3 | +41.6 | unclear |
| sampled peak cgroup MB | 1453.9 | 1300.7 | 3 | -104.0 (-153.2 to -32.7) | 3/3 | -128.6 | -32.7 | differs |
| pdf open cgroup MB | 1057.1 | 756.3 | 3 | -146.8 (-300.7 to -12.9) | 3/3 | -223.8 | -12.9 | differs |
| graph open cgroup MB | 999.1 | 698.6 | 3 | -148.4 (-300.5 to -13.6) | 3/3 | -224.4 | -13.6 | differs |
| closed cgroup MB | 1159.0 | 884.3 | 3 | -196.2 (-274.7 to -107.8) | 3/3 | -235.5 | -107.8 | differs |
| closed+10s cgroup MB | 1017.8 | 728.5 | 3 | -178.2 (-289.3 to -71.1) | 3/3 | -233.8 | -71.1 | differs |
| closed+60s cgroup MB | 1017.1 | 728.5 | 3 | -178.1 (-288.6 to -71.4) | 3/3 | -233.4 | -71.4 | differs |
| growth first→last cycle cgroup MB | 38.4 | 46.8 | 3 | -2.9 (-24.4 to +15.8) | 2/3 | -4.3 | -2.9 | no difference seen |
| backend-pdf host footprint before MB | 435.8 | 408.6 | 3 | -12.0 (-40.7 to -5.6) | 3/3 | -8.8 | -40.7 | differs |
| backend-pdf host footprint sampled peak MB | 710.5 | 692.2 | 3 | -9.7 (-31.2 to -8.6) | 3/3 | -9.2 | -31.2 | no difference seen |
| backend-pdf host footprint after settle MB | 442.3 | 425.7 | 3 | -15.7 (-27.0 to -6.4) | 3/3 | -11.0 | -27.0 | differs |
| backend-pdf app footprint before MB | 1040.4 | 970.4 | 3 | -18.4 (-88.5 to -15.7) | 3/3 | -17.1 | -88.5 | differs |
| backend-pdf app footprint sampled peak MB | 1269.4 | 1256.1 | 3 | +32.6 (-13.3 to +108.8) | 2/3 | +70.7 | -13.3 | unclear |
| backend-pdf app footprint after settle MB | 1032.6 | 910.2 | 3 | -50.3 (-126.5 to -23.5) | 3/3 | -36.9 | -126.5 | differs |
| backend-pdf input→paint p50 ms | 47.5 | 41.3 | 3 | -6.5 (-6.9 to +1.3) | 2/3 | -2.8 | -6.5 | unclear |
| backend-pdf input→paint p95 ms | 124.9 | 117.4 | 3 | -7.5 (-378.1 to +23.0) | 2/3 | -177.5 | -7.5 | unclear |
| idle CPU % | 2.2 | 2.4 | 3 | +0.2 (-0.3 to +0.3) | 2/3 | -0.0 | +0.2 | no difference seen |
| app CPU s | 178.8 | 203.6 | 3 | +24.8 (+21.5 to +26.3) | 3/3 | +23.1 | +26.3 | differs |
| input→paint p50 ms | 19.0 | 26.3 | 3 | +7.0 (+7.0 to +8.2) | 3/3 | +7.0 | +8.2 | differs |
| input→paint p95 ms | 85.7 | 103.2 | 3 | +20.3 (+2.2 to +22.6) | 3/3 | +12.4 | +20.3 | differs |
| backend pdf job median ms | 15233.1 | 19580.8 | 3 | +5684.2 (+4185.9 to +6668.8) | 3/3 | +5427.3 | +5684.2 | differs |
| backend text to visible median ms | 767.1 | 762.5 | 3 | -4.5 (-35.2 to +128.5) | 2/3 | -19.8 | +128.5 | no difference seen |
| click to backend text median ms | 163.2 | 157.5 | 3 | -5.1 (-42.4 to +39.5) | 2/3 | +17.2 | -42.4 | no difference seen |
| click to visible text median ms | 930.3 | 934.6 | 3 | +4.3 (-9.6 to +86.2) | 2/3 | -2.6 | +86.2 | no difference seen |
| demo open median ms | 136.4 | 142.4 | 3 | +7.4 (-3.8 to +11.8) | 2/3 | +9.6 | -3.8 | no difference seen |
| graph open median ms | 284.2 | 215.1 | 3 | -49.4 (-69.2 to -42.5) | 3/3 | -59.3 | -42.5 | no difference seen |
| lesson open median ms | 659.1 | 637.6 | 3 | -6.2 (-97.0 to +22.2) | 2/3 | +8.0 | -97.0 | no difference seen |
| pdf open median ms | 585.5 | 579.2 | 3 | -25.0 (-76.1 to +60.4) | 2/3 | -7.8 | -25.0 | no difference seen |
| reader open median ms | 483.2 | 492.9 | 3 | +16.3 (-30.3 to +30.7) | 2/3 | +23.5 | -30.3 | no difference seen |
| switch median ms | 155.3 | 157.0 | 3 | +7.1 (+1.7 to +8.8) | 3/3 | +4.4 | +8.8 | no difference seen |
| terminal open median ms | 281.2 | 195.4 | 3 | -67.8 (-85.9 to -51.2) | 3/3 | -76.8 | -51.2 | differs |
| terminal print median ms | 141.9 | 103.2 | 3 | -38.8 (-45.1 to -14.8) | 3/3 | -41.9 | -14.8 | no difference seen |
| terminal return median ms | 104.5 | 100.2 | 3 | -11.2 (-17.6 to +1.5) | 2/3 | -14.4 | +1.5 | no difference seen |
| switch p95 ms | 332.4 | 294.1 | 3 | -41.5 (-57.9 to +11.9) | 2/3 | -49.7 | +11.9 | no difference seen |
| backend_pdf frame gap p95 ms | 1566.6 | 16.8 | 3 | -1549.8 (-1550.0 to -1533.2) | 3/3 | -1541.5 | -1550.0 | differs |
| backend_pdf frame gap max ms | 2266.5 | 300.0 | 3 | -1983.2 (-2033.3 to -1350.0) | 3/3 | -1691.7 | -1983.2 | differs |
| graph_pan_zoom frame gap p95 ms | 16.8 | 16.8 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| graph_pan_zoom frame gap max ms | 149.9 | 150.0 | 3 | +0.0 (+0.0 to +33.3) | 0/3 | +16.6 | +0.0 | no difference seen |
| lesson_scroll frame gap p95 ms | 33.3 | 16.8 | 3 | -16.5 (-16.5 to +7.8) | 2/3 | -16.5 | +7.8 | no difference seen |
| lesson_scroll frame gap max ms | 200.0 | 199.9 | 3 | -0.1 (-16.7 to +0.1) | 2/3 | -8.4 | +0.1 | no difference seen |
| pdf_scroll frame gap p95 ms | 33.4 | 33.4 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| pdf_scroll frame gap max ms | 316.6 | 266.7 | 3 | +0.0 (-99.9 to +16.7) | 0/3 | -50.0 | +16.7 | no difference seen |
| stream frame gap p95 ms | 66.7 | 66.6 | 3 | -0.1 (-16.8 to +23.1) | 2/3 | -8.5 | +23.1 | no difference seen |
| stream frame gap max ms | 600.0 | 681.2 | 3 | +81.2 (-70.2 to +333.3) | 2/3 | +5.5 | +333.3 | unclear |
| terminal_print frame gap p95 ms | 66.6 | 50.1 | 3 | -16.5 (-16.7 to +0.1) | 2/3 | -8.2 | -16.7 | no difference seen |
| terminal_print frame gap max ms | 66.6 | 50.1 | 3 | -16.5 (-16.7 to +0.1) | 2/3 | -8.2 | -16.7 | no difference seen |
| long tasks total ms | 18728.0 | 18214.0 | 3 | -514.0 (-865.0 to +2483.0) | 2/3 | -689.5 | +2483.0 | unclear |
| JS heap after close MB | 32.5 | 33.0 | 3 | +0.5 (-5.7 to +0.5) | 2/3 | -2.6 | +0.5 | no difference seen |
| backend-pdf backend process footprint before MB | n/a | n/a | 0 |  |  |  |  | not measured |
| backend-pdf backend process footprint sampled peak MB | n/a | n/a | 0 |  |  |  |  | not measured |
| backend-pdf backend process footprint after settle MB | n/a | n/a | 0 |  |  |  |  | not measured |

## cef (B) against qt-nosandbox (A)

| metric | A median | B median | pairs | B−A median (range) | same sign | B−A, A first | B−A, B first | verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| startup lifespan_log ms | 3392.0 | 2440.0 | 3 | -952.0 (-1350.0 to -499.0) | 3/3 | -499.0 | -1151.0 | differs |
| startup server_answers ms | 3577.0 | 2567.0 | 3 | -1010.0 (-1603.0 to -690.0) | 3/3 | -690.0 | -1306.5 | differs |
| startup navigated ms | 3597.0 | 2587.0 | 3 | -1010.0 (-1604.0 to -690.0) | 3/3 | -690.0 | -1307.0 | differs |
| startup interactive ms | 4487.0 | 3133.0 | 3 | -1354.0 (-1962.0 to -1049.0) | 3/3 | -1049.0 | -1658.0 | differs |
| idle footprint MB | 544.9 | 548.6 | 3 | -4.0 (-6.9 to +11.5) | 2/3 | +11.5 | -5.4 | no difference seen |
| sampled peak footprint MB | 1372.3 | 1311.1 | 3 | -71.9 (-121.1 to +55.5) | 2/3 | +55.5 | -96.5 | unclear |
| pdf open footprint MB | 971.1 | 825.8 | 3 | -139.8 (-162.8 to -90.9) | 3/3 | -90.9 | -151.3 | differs |
| graph open footprint MB | 921.8 | 776.0 | 3 | -137.2 (-160.5 to -94.7) | 3/3 | -94.7 | -148.8 | differs |
| closed footprint MB | 1055.1 | 934.0 | 3 | -122.3 (-143.3 to -70.4) | 3/3 | -70.4 | -132.8 | differs |
| closed+10s footprint MB | 896.2 | 817.8 | 3 | -93.2 (-98.0 to -55.2) | 3/3 | -55.2 | -95.6 | differs |
| closed+60s footprint MB | 896.3 | 815.1 | 3 | -92.9 (-101.7 to -57.9) | 3/3 | -57.9 | -97.3 | differs |
| growth first→last cycle footprint MB | 35.0 | 22.1 | 3 | -12.9 (-53.8 to +39.6) | 2/3 | -53.8 | +13.3 | unclear |
| idle all-in footprint MB | 544.9 | 548.6 | 3 | -4.0 (-6.9 to +11.5) | 2/3 | +11.5 | -5.4 | no difference seen |
| sampled peak all-in footprint MB | 1373.4 | 1312.1 | 3 | -71.9 (-121.3 to +55.5) | 2/3 | +55.5 | -96.6 | unclear |
| pdf open all-in footprint MB | 971.6 | 826.4 | 3 | -139.8 (-162.8 to -90.9) | 3/3 | -90.9 | -151.3 | differs |
| graph open all-in footprint MB | 922.3 | 776.5 | 3 | -137.2 (-160.6 to -94.7) | 3/3 | -94.7 | -148.9 | differs |
| closed all-in footprint MB | 1056.1 | 935.1 | 3 | -122.3 (-143.5 to -70.4) | 3/3 | -70.4 | -132.9 | differs |
| closed+10s all-in footprint MB | 897.3 | 818.9 | 3 | -93.3 (-98.0 to -55.1) | 3/3 | -55.1 | -95.7 | differs |
| closed+60s all-in footprint MB | 897.4 | 816.2 | 3 | -93.0 (-101.6 to -57.9) | 3/3 | -57.9 | -97.3 | differs |
| growth first→last cycle all-in footprint MB | 35.0 | 22.1 | 3 | -12.9 (-53.8 to +39.7) | 2/3 | -53.8 | +13.4 | unclear |
| idle PSS MB | 544.9 | 548.6 | 3 | -4.0 (-6.9 to +11.5) | 2/3 | +11.5 | -5.4 | no difference seen |
| sampled peak PSS MB | 1372.3 | 1311.0 | 3 | -72.0 (-121.3 to +55.5) | 2/3 | +55.5 | -96.6 | unclear |
| pdf open PSS MB | 971.1 | 825.8 | 3 | -139.8 (-162.9 to -90.9) | 3/3 | -90.9 | -151.4 | differs |
| graph open PSS MB | 921.8 | 776.0 | 3 | -137.2 (-160.7 to -94.7) | 3/3 | -94.7 | -148.9 | differs |
| closed PSS MB | 1055.1 | 934.0 | 3 | -122.4 (-143.5 to -70.4) | 3/3 | -70.4 | -132.9 | differs |
| closed+10s PSS MB | 896.2 | 817.8 | 3 | -93.3 (-98.0 to -55.2) | 3/3 | -55.2 | -95.7 | differs |
| closed+60s PSS MB | 896.3 | 815.1 | 3 | -93.1 (-101.7 to -57.9) | 3/3 | -57.9 | -97.4 | differs |
| growth first→last cycle PSS MB | 35.0 | 22.0 | 3 | -13.0 (-53.8 to +39.6) | 2/3 | -53.8 | +13.3 | unclear |
| idle SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| sampled peak SwapPss MB | 0.0 | 0.1 | 3 | +0.1 (+0.0 to +0.2) | 2/3 | +0.0 | +0.1 | no difference seen |
| pdf open SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.1) | 2/3 | +0.0 | +0.1 | no difference seen |
| graph open SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.2) | 2/3 | +0.0 | +0.1 | no difference seen |
| closed SwapPss MB | 0.0 | 0.1 | 3 | +0.1 (+0.0 to +0.2) | 2/3 | +0.0 | +0.1 | no difference seen |
| closed+10s SwapPss MB | 0.0 | 0.1 | 3 | +0.1 (+0.0 to +0.2) | 2/3 | +0.0 | +0.1 | no difference seen |
| closed+60s SwapPss MB | 0.0 | 0.1 | 3 | +0.1 (+0.0 to +0.2) | 2/3 | +0.0 | +0.1 | no difference seen |
| growth first→last cycle SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.1) | 0/3 | +0.0 | +0.0 | no difference seen |
| idle private MB | 457.6 | 402.9 | 3 | -56.7 (-59.1 to -32.3) | 3/3 | -32.3 | -57.9 | differs |
| sampled peak private MB | 1265.9 | 1159.3 | 3 | -121.8 (-169.0 to +9.9) | 2/3 | +9.9 | -145.4 | unclear |
| pdf open private MB | 870.2 | 662.1 | 3 | -193.7 (-217.3 to -137.5) | 3/3 | -137.5 | -205.5 | differs |
| graph open private MB | 822.5 | 613.4 | 3 | -191.5 (-214.2 to -141.3) | 3/3 | -141.3 | -202.8 | differs |
| closed private MB | 969.1 | 766.4 | 3 | -177.6 (-211.4 to -117.9) | 3/3 | -117.9 | -194.5 | differs |
| closed+10s private MB | 810.4 | 650.5 | 3 | -153.3 (-161.2 to -102.4) | 3/3 | -102.4 | -157.3 | differs |
| closed+60s private MB | 810.4 | 647.8 | 3 | -156.4 (-163.5 to -105.1) | 3/3 | -105.1 | -160.0 | differs |
| growth first→last cycle private MB | 34.9 | 22.6 | 3 | -12.3 (-53.6 to +22.9) | 2/3 | -53.6 | +5.3 | unclear |
| idle RSS−shared MB | 318.6 | 354.6 | 3 | +38.0 (+31.6 to +42.5) | 3/3 | +31.6 | +40.3 | differs |
| sampled peak RSS−shared MB | 1084.9 | 1062.4 | 3 | -22.4 (-68.8 to +73.8) | 2/3 | +73.8 | -45.6 | unclear |
| pdf open RSS−shared MB | 703.4 | 605.7 | 3 | -97.7 (-117.3 to -74.6) | 3/3 | -74.6 | -107.5 | differs |
| graph open RSS−shared MB | 658.1 | 560.0 | 3 | -95.7 (-113.9 to -78.3) | 3/3 | -78.3 | -104.8 | differs |
| closed RSS−shared MB | 802.6 | 713.1 | 3 | -79.5 (-134.0 to -54.0) | 3/3 | -54.0 | -106.7 | differs |
| closed+10s RSS−shared MB | 664.4 | 597.2 | 3 | -55.1 (-83.9 to -38.5) | 3/3 | -38.5 | -69.5 | differs |
| closed+60s RSS−shared MB | 664.4 | 594.4 | 3 | -58.2 (-86.5 to -41.3) | 3/3 | -41.3 | -72.3 | differs |
| growth first→last cycle RSS−shared MB | 34.9 | 24.3 | 3 | -9.2 (-53.9 to -0.8) | 3/3 | -53.9 | -5.0 | no difference seen |
| idle cgroup MB | 624.4 | 636.4 | 3 | -6.2 (-83.9 to +37.6) | 2/3 | -83.9 | +15.7 | no difference seen |
| sampled peak cgroup MB | 1453.9 | 1419.2 | 3 | -34.7 (-39.2 to +40.7) | 2/3 | +40.7 | -37.0 | unclear |
| pdf open cgroup MB | 1057.1 | 963.7 | 3 | -127.3 (-187.3 to -74.0) | 3/3 | -187.3 | -100.6 | differs |
| graph open cgroup MB | 999.1 | 863.4 | 3 | -154.8 (-169.5 to -72.0) | 3/3 | -154.8 | -120.7 | differs |
| closed cgroup MB | 1159.0 | 1052.8 | 3 | -106.2 (-111.4 to -91.8) | 3/3 | -91.8 | -108.8 | differs |
| closed+10s cgroup MB | 1017.8 | 921.1 | 3 | -75.9 (-96.8 to -59.8) | 3/3 | -75.9 | -78.3 | differs |
| closed+60s cgroup MB | 1017.1 | 883.7 | 3 | -78.1 (-133.4 to -62.7) | 3/3 | -78.1 | -98.0 | differs |
| growth first→last cycle cgroup MB | 38.4 | 90.6 | 3 | +19.4 (-78.5 to +144.9) | 2/3 | +19.4 | +33.2 | unclear |
| backend-pdf host footprint before MB | 435.8 | 307.7 | 3 | -132.7 (-159.1 to -106.4) | 3/3 | -106.4 | -145.9 | differs |
| backend-pdf host footprint sampled peak MB | 710.5 | 589.9 | 3 | -122.0 (-158.5 to -108.6) | 3/3 | -108.6 | -140.3 | differs |
| backend-pdf host footprint after settle MB | 442.3 | 323.9 | 3 | -122.0 (-163.8 to -107.9) | 3/3 | -107.9 | -142.9 | differs |
| backend-pdf app footprint before MB | 1040.4 | 950.1 | 3 | -100.1 (-115.7 to -38.7) | 3/3 | -38.7 | -107.9 | differs |
| backend-pdf app footprint sampled peak MB | 1269.4 | 1254.8 | 3 | -40.7 (-52.9 to +37.9) | 2/3 | +37.9 | -46.8 | unclear |
| backend-pdf app footprint after settle MB | 1032.6 | 915.0 | 3 | -123.8 (-145.6 to -45.5) | 3/3 | -45.5 | -134.7 | differs |
| backend-pdf input→paint p50 ms | 47.5 | 38.4 | 3 | -9.4 (-9.7 to -1.6) | 3/3 | -1.6 | -9.5 | differs |
| backend-pdf input→paint p95 ms | 124.9 | 107.3 | 3 | -17.6 (-376.7 to +18.4) | 2/3 | +18.4 | -197.1 | unclear |
| idle CPU % | 2.2 | 2.8 | 3 | +0.5 (+0.5 to +0.6) | 3/3 | +0.6 | +0.5 | no difference seen |
| app CPU s | 178.8 | 199.7 | 3 | +22.3 (+20.2 to +23.9) | 3/3 | +20.2 | +23.1 | differs |
| input→paint p50 ms | 19.0 | 25.3 | 3 | +7.1 (+4.6 to +7.2) | 3/3 | +7.1 | +5.9 | differs |
| input→paint p95 ms | 85.7 | 100.2 | 3 | +12.3 (+0.2 to +24.1) | 3/3 | +24.1 | +6.2 | differs |
| backend pdf job median ms | 15233.1 | 20025.2 | 3 | +5742.2 (+4554.9 to +7113.2) | 3/3 | +7113.2 | +5148.6 | differs |
| backend text to visible median ms | 767.1 | 475.0 | 3 | -292.0 (-319.2 to -284.7) | 3/3 | -319.2 | -288.4 | differs |
| click to backend text median ms | 163.2 | 147.7 | 3 | -17.0 (-28.7 to -14.9) | 3/3 | -28.7 | -16.0 | no difference seen |
| click to visible text median ms | 930.3 | 622.6 | 3 | -307.0 (-347.9 to -301.6) | 3/3 | -347.9 | -304.3 | differs |
| demo open median ms | 136.4 | 155.2 | 3 | +11.4 (+9.0 to +24.2) | 3/3 | +11.4 | +16.6 | no difference seen |
| graph open median ms | 284.2 | 181.8 | 3 | -102.4 (-107.8 to -99.8) | 3/3 | -99.8 | -105.1 | differs |
| lesson open median ms | 659.1 | 533.3 | 3 | -105.7 (-201.2 to -80.1) | 3/3 | -105.7 | -140.7 | differs |
| pdf open median ms | 585.5 | 503.6 | 3 | -67.9 (-108.5 to -48.1) | 3/3 | -67.9 | -78.3 | differs |
| reader open median ms | 483.2 | 386.6 | 3 | -95.2 (-96.7 to -65.1) | 3/3 | -65.1 | -95.9 | differs |
| switch median ms | 155.3 | 139.2 | 3 | -9.2 (-26.2 to -8.6) | 3/3 | -26.2 | -8.9 | no difference seen |
| terminal open median ms | 281.2 | 145.8 | 3 | -137.5 (-138.8 to -117.4) | 3/3 | -117.4 | -138.2 | differs |
| terminal print median ms | 141.9 | 84.7 | 3 | -57.4 (-67.3 to -33.0) | 3/3 | -57.4 | -50.1 | differs |
| terminal return median ms | 104.5 | 87.3 | 3 | -27.0 (-36.0 to -3.4) | 3/3 | -27.0 | -19.7 | no difference seen |
| switch p95 ms | 332.4 | 258.8 | 3 | -73.6 (-122.0 to -25.7) | 3/3 | -122.0 | -49.6 | differs |
| backend_pdf frame gap p95 ms | 1566.6 | 32.3 | 3 | -1542.4 (-1551.0 to -1516.7) | 3/3 | -1542.4 | -1533.8 | differs |
| backend_pdf frame gap max ms | 2266.5 | 229.1 | 3 | -2008.0 (-2104.2 to -1466.5) | 3/3 | -2104.2 | -1737.2 | differs |
| graph_pan_zoom frame gap p95 ms | 16.8 | 16.8 | 3 | +0.0 (+0.0 to +0.1) | 0/3 | +0.0 | +0.1 | no difference seen |
| graph_pan_zoom frame gap max ms | 149.9 | 83.5 | 3 | -49.8 (-66.5 to -33.2) | 3/3 | -49.8 | -49.9 | differs |
| lesson_scroll frame gap p95 ms | 33.3 | 24.9 | 3 | -8.3 (-8.9 to +8.1) | 2/3 | -8.9 | -0.1 | no difference seen |
| lesson_scroll frame gap max ms | 200.0 | 166.8 | 3 | -33.1 (-36.7 to -24.9) | 3/3 | -36.7 | -29.0 | differs |
| pdf_scroll frame gap p95 ms | 33.4 | 33.4 | 3 | +0.0 (+0.0 to +3.1) | 0/3 | +0.0 | +1.6 | no difference seen |
| pdf_scroll frame gap max ms | 316.6 | 216.8 | 3 | -129.2 (-149.8 to -75.2) | 3/3 | -129.2 | -112.5 | differs |
| stream frame gap p95 ms | 66.7 | 66.6 | 3 | -0.1 (-26.7 to +6.4) | 2/3 | -26.7 | +3.1 | no difference seen |
| stream frame gap max ms | 600.0 | 615.5 | 3 | +0.6 (-84.4 to +116.7) | 2/3 | -84.4 | +58.7 | no difference seen |
| terminal_print frame gap p95 ms | 66.6 | 20.6 | 3 | -46.0 (-46.3 to -43.8) | 3/3 | -43.8 | -46.1 | differs |
| terminal_print frame gap max ms | 66.6 | 20.6 | 3 | -46.0 (-46.3 to -43.8) | 3/3 | -43.8 | -46.1 | differs |
| long tasks total ms | 18728.0 | 14294.0 | 3 | -4261.0 (-6679.0 to -4049.0) | 3/3 | -6679.0 | -4155.0 | differs |
| JS heap after close MB | 32.5 | 33.7 | 3 | +1.2 (-5.0 to +1.3) | 2/3 | -5.0 | +1.2 | no difference seen |
| backend-pdf backend process footprint before MB | n/a | n/a | 0 |  |  |  |  | not measured |
| backend-pdf backend process footprint sampled peak MB | n/a | n/a | 0 |  |  |  |  | not measured |
| backend-pdf backend process footprint after settle MB | n/a | n/a | 0 |  |  |  |  | not measured |
