# Startup and idle memory: each setting alone

`compare qt qt-mesa-egl qt-mmap-16k --pairs 4 --cycles 0 --idle 20`, rotated, one Python launch
command for all three, invisible Hyprland. Twelve counted runs. Load is the mean cores used outside
the run (another agent was building). No pair differed by more than 1.5 cores, so none was repeated.

| Round | qt: interactive ms / load | Mesa EGL | mmap 16 KiB |
| --- | --- | --- | --- |
| 1 | 5,394 / 2.49 | 4,375 / 2.57 | 4,416 / 1.77 |
| 2 | 4,407 / 2.53 | 5,005 / 2.62 | 3,946 / 1.59 |
| 3 | 3,869 / 1.99 | 3,885 / 1.74 | 4,456 / 2.02 |
| 4 | 4,057 / 0.64 | 4,148 / 2.06 | 4,049 / 1.85 |

| Idle PSS+SwapPss, MB, B−A per round | app | main | renderer |
| --- | --- | --- | --- |
| Mesa EGL | −44, −56, −60, −55 | −42, −49, −51, −53 | −5, −7, −9, −2 |
| mmap 16 KiB | −3, −22, −23, −19 | +10, −3, −2, −6 | −17, −19, −21, −14 |

Medians, qt: app 572, main 401, renderer 129. Startup to interactive shows no consistent
difference for either setting (per-round differences from −1.0 to +0.6 s), so this round can neither
confirm nor rule out the +400 ms seen with both together. One `qt-mmap-16k` launch did not start
and passed on retry; its log was overwritten.
