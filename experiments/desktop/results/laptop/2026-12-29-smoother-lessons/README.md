# The lesson fixes on the Arch laptop, 2026-12-29

`dev` is 0c4cb419, `fix` is fix/smoother-lessons at 1a29139a, `fixsize` is `fix` with
`--js-flags=--optimize-for-size`. All three run against the same backend (this branch). Three
alternating rounds of `scripts/window/pair.sh`, 1920×1080 at 60 Hz with the GPU, in the invisible
compositor. Raw runs are the JSON files; medians, with the range where the runs disagree:

| figure | dev | fix | fixsize |
|---|---|---|---|
| click to lesson visible | 826 ms | 740 ms | 962 ms |
| click Send to first text | 879 ms | 697 ms (438–731) | 572 ms |
| streaming frame gap p50 / p95 / max | 17 / 33 / 367 ms | 17 / 50 / 217 ms | 17 / 83 / 183 ms |
| streaming long tasks: number / total / longest | 8 / 1053 / 362 ms | 4 / 526 / 232 ms | 11 / 1225 / 171 ms |
| reading just after open: max gap / gaps over 50 ms | 133 ms / 3 | 83 ms / 1 | 100 ms / 15 |
| scroll: max gap | 17 ms (17–83) | 33 ms (33–183) | 117 ms (83–200) |
| renderer PSS+swap idle | 123 MB | 123 MB | 131 MB |
| renderer after open | 319 MB | 448 MB (294–451) | 309 MB |
| renderer after scroll | 322 MB | 310 MB (306–466) | 313 MB |
| renderer streaming peak | 571 MB | 480 MB (474–633) | 331 MB |
| renderer after stream | 581 MB | 474 MB (347–481) | 302 MB |
| renderer after close | 291 MB | 214 MB (211–245) | 203 MB |
| whole app streaming peak | 613 MB | 522 MB | 373 MB |

- Against `dev`, `fix` lowers the streaming maximum, long tasks, first-text time and memory after
  streaming and closing. Its streaming p95 is worse here (33 to 50 ms), unlike on Pixal.
- The two high "after open" readings of `fix` carry 115 MB of JS heap against 60 MB: garbage not
  yet collected when read, not retained memory.
- `optimize-for-size` saves about 150 MB while streaming and is not hidden by this CPU: p95, open
  time, long tasks and reading smoothness are all worse.
- Every build keeps about 93,000 DOM nodes 10 s after closing the lesson (1,365 elements).
- The view opened exactly at the end (`gap_from_end_px` 0) and no page error was logged.

**Disturbance.** Tests or builds ran beside almost every launch, capped at three cores. Outside
load during a run was 1.3–2.6 cores. Sampled just before launch it differed by up to 1.8 cores
between sides in rounds 1 and 2; during the runs the sides differed by at most 0.8, so no round
was repeated. No run was suspended.
