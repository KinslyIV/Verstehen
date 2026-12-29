# Mesa EGL plus 16 KiB mmap threshold, three pairs

`compare qt qt-mesa-egl-mmap-16k`, three alternating pairs, both launched with the same Python
command, invisible Hyprland, AMD GPU, renderer seccomp 2, all six runs clean. Full table: `report.md`.

| App PSS, median | qt | combined | B−A (range), pairs agreeing |
| --- | ---: | ---: | --- |
| Idle | 532 | 495 | −37 (−43 to −37), 3/3 |
| Sampled peak | 1,296 | 1,240 | −63 (−103 to −3), 3/3 |
| Closed +60 s | 841 | 860 | +19 (−47 to +21), 2/3: no confirmed change |

Cost: startup to interactive 3,743 → 4,142 ms (3/3, +399 to +802), server answering +400 ms, and
the backend PDF job 14.8 → 15.5 s (3/3). Stream frame gaps, PDF scroll and lesson opening show no
difference. The screening's −45 MB after close did not hold.
