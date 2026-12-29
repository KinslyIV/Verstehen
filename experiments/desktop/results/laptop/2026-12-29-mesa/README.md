# Mesa EGL alone: peak and after close

`compare qt qt-mesa-egl --pairs 3 --cycles 2 --idle 20 --settle 10 60`, alternating, all counted
runs clean, AMD GPU. Full table: `report.md`. Mappings at closed +60 s of the last cycle:
`mappings-closed60.txt` (PSS+SwapPss; one launch with 125 MB swapped was retried).

| App PSS, median MB | qt | Mesa EGL | B−A (range), pairs agreeing |
| --- | ---: | ---: | --- |
| Idle | 549 | 518 | −33 (−35 to −4), 3/3 |
| Sampled peak | 1,292 | 1,279 | +8 (−42 to +28): no difference |
| PDF open | 925 | 916 | 0 (−36 to +2): no difference |
| Closed +60 s | 921 | 814 | −103 (−107 to −101), 3/3 |

At closed +60 s the NVIDIA libraries account for 20 to 24 MB in every pair (all in the main
process). The rest is mostly the renderer (−69 to −71 MB, mainly its glibc heap); why Mesa EGL
would change renderer retention is not explained, and the earlier combined-settings run showed no
gain at this point. Start to interactive was slower in all three pairs (+79, +565, +969 ms), while
the startup-only round found no difference. Outside load per run (A/B): 0.17/0.71, 0.92/0.18,
0.36/2.02. Pair 3 differs by 1.7 cores and was not repeated (time box); memory agrees with the
other two pairs.

## A safe version (read only, nothing built)

Qt renders on the AMD iGPU; the NVIDIA libraries load only because EGL lists NVIDIA's vendor first.
Set the variable before Qt starts only if `50_mesa.json` exists, the user set neither it nor a
PRIME override, and every connected output in `/sys/class/drm` belongs to a non-NVIDIA card (a few
file reads; untested with a monitor on the NVIDIA port). `build_terminal_env` copies the whole app
environment, so remove the variable once the window is up (check that later renderers do not need
it), which also keeps it from provider CLIs.
