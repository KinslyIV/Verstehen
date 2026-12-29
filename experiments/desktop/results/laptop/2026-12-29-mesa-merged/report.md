# qt vs qt-mesa-egl

Every variant against **qt** (A), round by round.
- revision: f5ccb9b9cae018ea863b513fca63e54c6c9d1b9a
- app_build: a3f2f4f439308369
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
| startup lifespan_log ms | 3047.0 | 3053.0 | 3 | +82.0 (-504.0 to +620.0) | 2/3 | +351.0 | -504.0 | unclear |
| startup server_answers ms | 3171.0 | 3208.0 | 3 | +113.0 (-329.0 to +476.0) | 2/3 | +294.5 | -329.0 | unclear |
| startup navigated ms | 3191.0 | 3228.0 | 3 | +113.0 (-329.0 to +476.0) | 2/3 | +294.5 | -329.0 | unclear |
| startup interactive ms | 4033.0 | 4117.0 | 3 | +176.0 (-283.0 to +515.0) | 2/3 | +345.5 | -283.0 | unclear |
| idle footprint MB | 538.9 | 513.8 | 3 | -25.1 (-38.3 to -17.9) | 3/3 | -28.1 | -25.1 | differs |
| sampled peak footprint MB | 1328.3 | 1319.4 | 3 | -7.7 (-51.8 to +23.8) | 2/3 | +8.0 | -51.8 | no difference seen |
| pdf open footprint MB | 991.1 | 951.9 | 3 | -30.4 (-39.2 to -12.3) | 3/3 | -25.8 | -30.4 | differs |
| graph open footprint MB | 977.2 | 936.5 | 3 | -22.9 (-40.7 to -14.7) | 3/3 | -27.7 | -22.9 | differs |
| closed footprint MB | 822.0 | 788.9 | 3 | -34.2 (-39.8 to -12.2) | 3/3 | -23.2 | -39.8 | differs |
| closed+60s footprint MB | 703.2 | 677.9 | 3 | -29.7 (-34.1 to -21.7) | 3/3 | -27.9 | -29.7 | differs |
| idle all-in footprint MB | 538.9 | 513.8 | 3 | -25.1 (-38.3 to -17.9) | 3/3 | -28.1 | -25.1 | differs |
| sampled peak all-in footprint MB | 1329.6 | 1320.6 | 3 | -7.7 (-51.9 to +23.8) | 2/3 | +8.1 | -51.9 | no difference seen |
| pdf open all-in footprint MB | 991.1 | 951.9 | 3 | -30.4 (-39.2 to -12.3) | 3/3 | -25.8 | -30.4 | differs |
| graph open all-in footprint MB | 977.2 | 936.5 | 3 | -22.9 (-40.7 to -14.7) | 3/3 | -27.7 | -22.9 | differs |
| closed all-in footprint MB | 823.3 | 790.1 | 3 | -34.2 (-39.9 to -12.1) | 3/3 | -23.2 | -39.9 | differs |
| closed+60s all-in footprint MB | 704.5 | 679.1 | 3 | -29.8 (-34.2 to -21.6) | 3/3 | -27.9 | -29.8 | differs |
| idle PSS MB | 538.9 | 513.8 | 3 | -25.1 (-38.3 to -17.9) | 3/3 | -28.1 | -25.1 | differs |
| sampled peak PSS MB | 1328.3 | 1319.4 | 3 | -7.7 (-51.8 to +23.8) | 2/3 | +8.0 | -51.8 | no difference seen |
| pdf open PSS MB | 991.1 | 951.9 | 3 | -30.4 (-39.2 to -12.3) | 3/3 | -25.8 | -30.4 | differs |
| graph open PSS MB | 977.2 | 936.5 | 3 | -22.9 (-40.7 to -14.7) | 3/3 | -27.7 | -22.9 | differs |
| closed PSS MB | 822.0 | 788.9 | 3 | -34.2 (-39.8 to -12.2) | 3/3 | -23.2 | -39.8 | differs |
| closed+60s PSS MB | 703.2 | 677.9 | 3 | -29.7 (-34.1 to -21.7) | 3/3 | -27.9 | -29.7 | differs |
| idle SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| sampled peak SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| pdf open SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| graph open SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| closed SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| closed+60s SwapPss MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| idle private MB | 432.3 | 418.1 | 3 | -14.2 (-27.4 to -7.0) | 3/3 | -17.2 | -14.2 | differs |
| sampled peak private MB | 1204.3 | 1203.9 | 3 | +7.5 (-41.0 to +34.7) | 2/3 | +21.1 | -41.0 | no difference seen |
| pdf open private MB | 877.6 | 850.2 | 3 | -19.6 (-27.5 to -0.4) | 3/3 | -13.9 | -19.6 | differs |
| graph open private MB | 861.7 | 831.7 | 3 | -12.0 (-29.9 to -3.8) | 3/3 | -16.9 | -12.0 | differs |
| closed private MB | 705.1 | 682.8 | 3 | -23.5 (-29.0 to -1.3) | 3/3 | -12.4 | -29.0 | differs |
| closed+60s private MB | 586.4 | 572.8 | 3 | -18.9 (-23.4 to -10.8) | 3/3 | -17.1 | -18.9 | differs |
| idle RSS−shared MB | 323.6 | 318.3 | 3 | -5.3 (-19.0 to +1.4) | 2/3 | -8.8 | -5.3 | no difference seen |
| sampled peak RSS−shared MB | 1089.2 | 1096.6 | 3 | +7.4 (-32.1 to +46.3) | 2/3 | +26.9 | -32.1 | no difference seen |
| pdf open RSS−shared MB | 765.7 | 746.7 | 3 | -10.6 (-19.0 to +7.9) | 2/3 | -5.6 | -10.6 | unclear |
| graph open RSS−shared MB | 749.5 | 728.4 | 3 | -3.1 (-21.1 to +4.5) | 2/3 | -8.3 | -3.1 | no difference seen |
| closed RSS−shared MB | 593.0 | 579.1 | 3 | -14.7 (-20.1 to +7.3) | 2/3 | -3.7 | -20.1 | unclear |
| closed+60s RSS−shared MB | 474.3 | 469.1 | 3 | -10.0 (-14.6 to -2.4) | 3/3 | -8.5 | -10.0 | no difference seen |
| idle cgroup MB | 394.8 | 370.8 | 3 | +2.0 (-120.6 to +32.2) | 2/3 | +17.1 | -120.6 | no difference seen |
| sampled peak cgroup MB | 1189.1 | 1216.4 | 3 | +61.5 (-65.0 to +77.6) | 2/3 | +69.5 | -65.0 | unclear |
| pdf open cgroup MB | 846.6 | 847.9 | 3 | +1.4 (-88.1 to +38.3) | 2/3 | +19.9 | -88.1 | no difference seen |
| graph open cgroup MB | 821.7 | 824.5 | 3 | +2.9 (-64.4 to +37.5) | 2/3 | +20.2 | -64.4 | no difference seen |
| closed cgroup MB | 681.3 | 686.1 | 3 | +39.1 (-54.5 to +39.8) | 2/3 | +39.4 | -54.5 | unclear |
| closed+60s cgroup MB | 565.8 | 573.1 | 3 | +32.4 (-43.8 to +39.1) | 2/3 | +35.8 | -43.8 | unclear |
| backend-pdf host footprint before MB | 408.2 | 380.8 | 3 | -27.3 (-32.0 to -26.0) | 3/3 | -26.6 | -32.0 | differs |
| backend-pdf host footprint sampled peak MB | 723.8 | 696.6 | 3 | -26.0 (-31.3 to -23.3) | 3/3 | -24.7 | -31.3 | differs |
| backend-pdf host footprint after settle MB | 413.4 | 385.8 | 3 | -28.1 (-32.4 to -27.1) | 3/3 | -27.6 | -32.4 | differs |
| backend-pdf backend process footprint before MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| backend-pdf backend process footprint sampled peak MB | 238.1 | 239.9 | 3 | +1.7 (+0.9 to +4.1) | 3/3 | +2.5 | +1.7 | no difference seen |
| backend-pdf backend process footprint after settle MB | 0.0 | 0.0 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| backend-pdf app footprint before MB | 918.9 | 878.6 | 3 | -25.4 (-40.8 to -13.1) | 3/3 | -26.9 | -25.4 | differs |
| backend-pdf app footprint sampled peak MB | 1328.3 | 1319.4 | 3 | -7.7 (-51.8 to +23.8) | 2/3 | +8.0 | -51.8 | no difference seen |
| backend-pdf app footprint after settle MB | 786.2 | 760.5 | 3 | -28.3 (-33.3 to -17.3) | 3/3 | -25.3 | -28.3 | differs |
| backend-pdf input→paint p50 ms | 38.3 | 36.9 | 3 | -1.4 (-2.4 to +0.6) | 2/3 | -0.4 | -2.4 | no difference seen |
| backend-pdf input→paint p95 ms | 90.5 | 88.2 | 3 | -2.3 (-13.8 to +32.4) | 2/3 | +9.3 | -2.3 | no difference seen |
| idle CPU % | 2.4 | 2.6 | 3 | +0.1 (+0.0 to +0.5) | 3/3 | +0.3 | +0.0 | no difference seen |
| app CPU s | 46.6 | 47.4 | 3 | +0.6 (-0.3 to +0.7) | 2/3 | +0.7 | -0.3 | no difference seen |
| input→paint p50 ms | 13.8 | 13.3 | 3 | +0.6 (-3.2 to +1.7) | 2/3 | +1.1 | -3.2 | no difference seen |
| input→paint p95 ms | 31.3 | 31.6 | 3 | +0.3 (-6.3 to +4.2) | 2/3 | -1.1 | +0.3 | no difference seen |
| backend pdf job median ms | 20016.1 | 19980.2 | 3 | -195.6 (-238.8 to +859.9) | 2/3 | +310.6 | -195.6 | unclear |
| backend text to visible median ms | 216.8 | 219.0 | 3 | +2.4 (-46.9 to +10.9) | 2/3 | +6.7 | -46.9 | no difference seen |
| click to backend text median ms | 183.0 | 182.4 | 3 | +16.5 (-13.2 to +44.9) | 2/3 | +1.7 | +44.9 | no difference seen |
| click to visible text median ms | 399.8 | 397.8 | 3 | -2.0 (-2.3 to +18.9) | 2/3 | +8.3 | -2.0 | no difference seen |
| demo open median ms | 134.3 | 134.5 | 3 | +1.6 (-0.6 to +13.1) | 2/3 | +6.2 | +1.6 | no difference seen |
| graph open median ms | 277.7 | 281.4 | 3 | +3.7 (-22.9 to +37.3) | 2/3 | +7.2 | +3.7 | no difference seen |
| lesson open median ms | 681.3 | 722.2 | 3 | +40.9 (-91.4 to +192.2) | 2/3 | -25.2 | +192.2 | no difference seen |
| pdf open median ms | 658.1 | 707.9 | 3 | +75.1 (-34.9 to +125.0) | 2/3 | +100.1 | -34.9 | unclear |
| reader open median ms | 412.3 | 416.2 | 3 | +49.1 (-8.5 to +71.6) | 2/3 | +31.5 | +49.1 | no difference seen |
| switch median ms | 148.4 | 142.2 | 3 | -5.9 (-7.3 to +1.0) | 2/3 | -2.5 | -7.3 | no difference seen |
| terminal open median ms | 365.5 | 375.4 | 3 | +16.3 (-27.4 to +19.7) | 2/3 | +18.0 | -27.4 | no difference seen |
| terminal print median ms | 124.9 | 104.8 | 3 | -20.1 (-58.0 to +33.0) | 2/3 | -39.1 | +33.0 | no difference seen |
| terminal return median ms | 90.4 | 122.2 | 3 | +31.8 (+0.2 to +80.1) | 3/3 | +40.2 | +31.8 | no difference seen |
| switch p95 ms | 304.7 | 328.8 | 3 | +24.1 (-11.5 to +43.5) | 2/3 | +33.8 | -11.5 | no difference seen |
| backend_pdf frame gap p95 ms | 16.8 | 16.8 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| backend_pdf frame gap max ms | 350.0 | 249.9 | 3 | -100.1 (-150.0 to +66.6) | 2/3 | -16.7 | -150.0 | unclear |
| graph_pan_zoom frame gap p95 ms | 16.7 | 16.7 | 3 | +0.0 (-0.1 to +0.1) | 0/3 | -0.1 | +0.1 | no difference seen |
| graph_pan_zoom frame gap max ms | 16.8 | 16.8 | 3 | +0.0 (-16.5 to +0.0) | 0/3 | +0.0 | -16.5 | no difference seen |
| lesson_scroll frame gap p95 ms | 16.8 | 16.8 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| lesson_scroll frame gap max ms | 33.4 | 33.4 | 3 | +0.0 (+0.0 to +0.1) | 0/3 | +0.0 | +0.1 | no difference seen |
| pdf_scroll frame gap p95 ms | 33.4 | 33.4 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| pdf_scroll frame gap max ms | 50.1 | 50.1 | 3 | +0.0 (+0.0 to +33.2) | 0/3 | +0.0 | +33.2 | no difference seen |
| stream frame gap p95 ms | 33.4 | 33.4 | 3 | +0.0 (+0.0 to +0.0) | 0/3 | +0.0 | +0.0 | no difference seen |
| stream frame gap max ms | 483.3 | 499.9 | 3 | +16.6 (-33.3 to +133.5) | 2/3 | -8.4 | +133.5 | no difference seen |
| terminal_print frame gap p95 ms | 16.8 | 16.8 | 3 | +0.0 (-16.6 to +16.7) | 0/3 | -8.3 | +16.7 | no difference seen |
| terminal_print frame gap max ms | 16.8 | 16.8 | 3 | +0.0 (-16.6 to +16.7) | 0/3 | -8.3 | +16.7 | no difference seen |
| long tasks total ms | 2848.0 | 2927.0 | 3 | +79.0 (+17.0 to +263.0) | 3/3 | +48.0 | +263.0 | no difference seen |
| JS heap after close MB | 31.2 | 31.3 | 3 | +0.0 (-0.0 to +0.1) | 2/3 | +0.0 | +0.0 | no difference seen |
