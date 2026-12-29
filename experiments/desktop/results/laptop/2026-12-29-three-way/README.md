# Qt, split Qt and CEF on the laptop

`compare qt-nosandbox split-qt-nosandbox cef --pairs 3 --cycles 2 --idle 20 --settle 10 60`,
rotated, all nine runs counted. All without sandbox, fixtures and scripted replies only. Qt variants
drew as native Wayland windows, CEF as an XWayland window (`windows.log`, by pid; the extra pids are
failed attempts). Qt reported the AMD GPU; the harness records no renderer name for CEF, the same
shell reported the AMD GPU in `../2026-12-29-cef-check/laptop.json`. Full table: `report.md`.

| Median (3 runs) | qt-nosandbox | split Qt | CEF |
| --- | ---: | ---: | ---: |
| Idle PSS+SwapPss, MB | 545 | 521 | 549 |
| Sampled peak, MB | 1,372 | 1,303 | 1,311 |
| PDF open, MB | 971 | 911 | 826 |
| Closed +60 s, MB | 896 | 834 | 815 |
| Start to interactive, ms | 4,487 | 3,376 | 3,133 |
| Click to visible text, ms | 930 | 935 | 623 |
| Backend PDF job, s | 15.2 | 19.6 | 20.0 |
| p95 frame gap during the job, ms | 1,567 | 17 | 32 |
| p50 / p95 input→paint, ms | 19 / 86 | 26 / 103 | 25 / 100 |
| App CPU, s | 179 | 204 | 200 |

CEF against split Qt, per round (same architecture, so this is the engine and window system):
PDF open −85, −89, −131 MB; graph open −87, −89, −128; click to visible −352, −388, −297 ms;
start −482, −800, −152 ms; idle +28, +25, −3 MB; closed +60 s −19, −16, −108 MB. Input delay and
job duration are the same. Round 3 had 1.9 more outside cores for CEF than for split Qt (0.2 to
2.4 in the others); rounds 1 and 2 were balanced and agree. No pair against `qt-nosandbox`
differed by more than 1.5 cores.

Four launches here (two split in a row) ended in an `AssertionError`, then
passed on retry. Their logs were overwritten; the guard now prints the traceback.
