# Normal use: `dev` (e35fcf90) and `perf/normal-use-memory` (cc96913a), Arch laptop, 30 December 2026

**One run of each. This proves the script; it is not a comparison.** The three alternating rounds
wait for the final list of builds. Script: [`scripts/normal_use`](../../../scripts/normal_use/README.md).

PSS + SwapPss in MB; GPU memory is separate (on the AMD APU it is also system RAM). Every run started
and ended with `app-t3code.slice` under 4 GiB; the highest `some avg10` in a run was 0.14.
Both checkouts were built here from the exact commits.

## Settled totals

| stage (short, 1920x1080) | dev | cc96913a | dev GPU | cc96913a GPU |
|---|---:|---:|---:|---:|
| idle | 534.5 | 477.2 | 160 | 158 |
| lesson | 589.2 | 527.4 | 212 | 214 |
| reply streamed | 593.4 | 540.1 | 228 | 233 |
| reply peak | 674.0 | 618.7 | | |
| PDF on screen | 639.2 | 587.4 | 282 | 285 |
| PDF closed | 595.8 | 543.4 | 251 | 251 |
| after forced GC | 591.7 | 540.4 | 210 | 200 |

The PDF adds 45.8 MB (dev) and 47.3 MB (cc96913a) to the total and about 52 MB of GPU memory.

## Growth in the long session (about 6 minutes)

`checkpoint_0` and `checkpoint_5` show the same lesson, which never gets a reply.

| | dev 0 → 5 | cc96913a 0 → 5 |
|---|---:|---:|
| total | 580.3 → 632.1 (+51.8) | 524.5 → 581.3 (+56.8) |
| renderer | +39.5 | +47.3 |
| window | +7.0 | +4.5 |
| server child | +5.4 | +5.1 |
| zygotes | 0 | -0.1 |

The renderer grows most. Attached DOM nodes are the same at every checkpoint (dev 12454), while all
nodes in memory go from 24k to 47k and stay after a forced GC. That is detached DOM the page or the
harness still references; which, and whether it is a leak or a cache, needs a heap snapshot. The
count also rises and falls between checkpoints, so one run does not show a steady climb.

## 4K (dev only, short, 3840x2160 at 1.5, window 2560x1440)

| stage | total 1080p → 4K | GPU 1080p → 4K |
|---|---|---|
| idle | 534.5 → 557.7 | 160 → 401 |
| side chat | 583.2 → 600.6 | 230 → 746 |
| PDF on screen | 639.2 → 676.1 | 282 → 820 |
| after forced GC | 591.7 → 605.2 | 210 → 453 |

At 4K the process memory rises by 13-37 MB and GPU memory by 240-540 MB. So at the user's screen
size most of the extra is memory PSS does not show. It is not known which part of the user's 821 MB
reading this explains, since their tool's counting of GPU memory is not known.

## Latency (one sample each, so only a large change means anything)

| ms | dev short | cc short | dev long | cc long | dev 4K |
|---|---:|---:|---:|---:|---:|
| startup | 3417 | 3032 | 3379 | 3301 | 3600 |
| lesson open (worst) | 584 | 554 | 588 | 547 | 528 |
| first streamed text (worst) | 280 | 441 | 280 | 332 | 334 |
| longest frame gap, streaming | 50 | 50 | 100 | 117 | 33 |
| longest frame gap, scrolling | 33 | 33 | 33 | 67 | 83 |
| typing, median / worst | 10 / 25 | 10 / 35 | 12 / 37 | 12 / 38 | 12 / 27 |

First streamed text and scrolling are higher for cc96913a in one of two scenarios each. The rounds
should settle whether that repeats.

Tables per run, with every process, are the `.md` files here and in `4k/`; samples are in `raw/`.
