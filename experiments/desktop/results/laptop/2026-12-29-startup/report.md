# qt vs qt-mesa-egl vs qt-mmap-16k

Every variant against **qt** (A), round by round.
- revision: bfeac50afd0a69792dad18974faeb3da54276a0f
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
| startup lifespan_log ms | 3080.5 | 3175.5 | 4 | +112.0 (-879.0 to +618.0) | 3/4 | +74.0 | +618.0 | unclear |
| startup server_answers ms | 3319.0 | 3383.0 | 4 | +90.5 (-913.0 to +556.0) | 3/4 | +44.0 | +556.0 | unclear |
| startup navigated ms | 3339.0 | 3403.0 | 4 | +90.5 (-913.0 to +556.0) | 3/4 | +44.0 | +556.0 | unclear |
| startup interactive ms | 4232.0 | 4261.5 | 4 | +53.5 (-1019.0 to +598.0) | 3/4 | +16.0 | +598.0 | unclear |
| idle footprint MB | 570.9 | 514.4 | 4 | -55.4 (-58.3 to -42.0) | 4/4 | -54.8 | -56.1 | differs |
| sampled peak footprint MB | 579.4 | 522.8 | 4 | -55.2 (-59.8 to -47.2) | 4/4 | -54.1 | -56.2 | differs |
| idle all-in footprint MB | 570.9 | 514.4 | 4 | -55.4 (-58.3 to -42.0) | 4/4 | -54.8 | -56.1 | differs |
| sampled peak all-in footprint MB | 579.4 | 522.8 | 4 | -55.2 (-59.8 to -47.2) | 4/4 | -54.1 | -56.2 | differs |
| idle PSS MB | 570.9 | 514.4 | 4 | -55.4 (-58.3 to -42.0) | 4/4 | -54.8 | -56.1 | differs |
| sampled peak PSS MB | 579.4 | 522.8 | 4 | -55.2 (-59.8 to -47.2) | 4/4 | -54.1 | -56.2 | differs |
| idle SwapPss MB | 0.0 | 0.0 | 4 | +0.0 (+0.0 to +0.0) | 0/4 | +0.0 | +0.0 | no difference seen |
| sampled peak SwapPss MB | 0.0 | 0.0 | 4 | +0.0 (+0.0 to +0.0) | 0/4 | +0.0 | +0.0 | no difference seen |
| idle private MB | 472.8 | 417.4 | 4 | -54.2 (-57.7 to -23.5) | 4/4 | -53.1 | -55.4 | differs |
| sampled peak private MB | 480.8 | 425.4 | 4 | -54.1 (-58.3 to -24.6) | 4/4 | -53.3 | -55.0 | differs |
| idle RSS−shared MB | 327.8 | 312.9 | 4 | -13.3 (-17.6 to -10.7) | 4/4 | -12.3 | -14.3 | differs |
| sampled peak RSS−shared MB | 336.3 | 321.4 | 4 | -13.3 (-17.7 to -10.1) | 4/4 | -12.8 | -13.9 | differs |
| idle cgroup MB | 341.1 | 407.8 | 4 | -10.3 (-88.1 to +145.5) | 3/4 | -13.2 | +145.5 | unclear |
| sampled peak cgroup MB | 353.5 | 419.8 | 4 | -10.1 (-211.1 to +145.1) | 3/4 | -13.3 | +145.1 | unclear |
| idle CPU % | 2.3 | 2.2 | 4 | -0.1 (-0.9 to -0.0) | 4/4 | -0.1 | -0.1 | no difference seen |
| app CPU s | 6.1 | 6.0 | 4 | -0.1 (-0.6 to +0.4) | 2/4 | -0.1 | +0.4 | no difference seen |
| long tasks total ms | 25.0 | 0.0 | 4 | -25.0 (-63.0 to +0.0) | 2/4 | -50.0 | +0.0 | no difference seen |

## qt-mmap-16k (B) against qt (A)

| metric | A median | B median | pairs | B−A median (range) | same sign | B−A, A first | B−A, B first | verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| startup lifespan_log ms | 3080.5 | 3067.5 | 4 | -226.5 (-894.0 to +527.0) | 3/4 | -472.5 | +62.5 | unclear |
| startup server_answers ms | 3319.0 | 3297.5 | 4 | -241.0 (-914.0 to +536.0) | 3/4 | -473.5 | +43.5 | unclear |
| startup navigated ms | 3339.0 | 3318.0 | 4 | -241.0 (-913.0 to +536.0) | 3/4 | -473.0 | +43.5 | unclear |
| startup interactive ms | 4232.0 | 4232.5 | 4 | -234.5 (-978.0 to +587.0) | 3/4 | -493.0 | +63.0 | unclear |
| idle footprint MB | 570.9 | 551.3 | 4 | -20.0 (-21.6 to -2.4) | 4/4 | -10.5 | -21.5 | differs |
| sampled peak footprint MB | 579.4 | 559.5 | 4 | -19.7 (-23.7 to -6.5) | 4/4 | -12.3 | -22.5 | differs |
| idle all-in footprint MB | 570.9 | 551.3 | 4 | -20.0 (-21.6 to -2.4) | 4/4 | -10.5 | -21.5 | differs |
| sampled peak all-in footprint MB | 579.4 | 559.5 | 4 | -19.7 (-23.7 to -6.5) | 4/4 | -12.3 | -22.5 | differs |
| idle PSS MB | 570.9 | 551.3 | 4 | -20.0 (-21.6 to -2.4) | 4/4 | -10.5 | -21.5 | differs |
| sampled peak PSS MB | 579.4 | 559.5 | 4 | -19.7 (-23.7 to -6.5) | 4/4 | -12.3 | -22.5 | differs |
| idle SwapPss MB | 0.0 | 0.0 | 4 | +0.0 (+0.0 to +0.0) | 0/4 | +0.0 | +0.0 | no difference seen |
| sampled peak SwapPss MB | 0.0 | 0.0 | 4 | +0.0 (+0.0 to +0.0) | 0/4 | +0.0 | +0.0 | no difference seen |
| idle private MB | 472.8 | 453.0 | 4 | -19.8 (-22.1 to +15.4) | 3/4 | -1.1 | -22.1 | unclear |
| sampled peak private MB | 480.8 | 461.2 | 4 | -19.2 (-22.8 to +15.3) | 3/4 | -0.9 | -22.1 | unclear |
| idle RSS−shared MB | 327.8 | 308.0 | 4 | -19.3 (-22.6 to -15.7) | 4/4 | -16.2 | -22.3 | differs |
| sampled peak RSS−shared MB | 336.3 | 317.1 | 4 | -18.7 (-22.3 to -14.3) | 4/4 | -15.2 | -21.7 | differs |
| idle cgroup MB | 341.1 | 324.5 | 4 | -19.4 (-262.1 to -11.8) | 4/4 | -139.4 | -16.9 | differs |
| sampled peak cgroup MB | 353.5 | 336.6 | 4 | -18.6 (-383.1 to -12.2) | 4/4 | -199.4 | -16.9 | differs |
| idle CPU % | 2.3 | 2.3 | 4 | -0.2 (-0.5 to +0.2) | 2/4 | -0.2 | -0.1 | no difference seen |
| app CPU s | 6.1 | 6.0 | 4 | -0.2 (-0.7 to +0.4) | 3/4 | -0.4 | +0.0 | no difference seen |
| long tasks total ms | 25.0 | 50.0 | 4 | +0.0 (-13.0 to +56.0) | 0/4 | -6.5 | +28.0 | no difference seen |
