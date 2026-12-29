# Mesa EGL pairs on the merged tree, 2026-12-29

`qt` against `qt-mesa-egl`, 3 alternating pairs, 1 cycle, idle 20 s, settle 60 s. Outside load
differed by at most 0.22 cores within a pair. All 6 runs counted.

| pair | closed+60 s total MB | main | renderer | startup interactive ms |
| --- | --- | --- | --- | --- |
| 1 | -21.7 | -28.3 | +6.7 | +176 |
| 2 | -29.6 | -32.3 | +4.6 | -283 |
| 3 | -34.1 | -27.1 | -7.1 | +515 |

Rule for proposing it (closed+60 s at least 50 MB lower in 3/3, startup not consistently more than
200 ms slower): **not met**, the memory gain is 22-34 MB. Idle: -25 MB (-38 to -18), 3/3.
