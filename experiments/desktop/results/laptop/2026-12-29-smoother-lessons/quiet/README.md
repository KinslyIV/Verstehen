# Quiet repeat: `dev` against the final lesson fixes, 2026-12-29

`old` is 0c4cb419, `new` is fix/smoother-lessons at c140cf96. Four alternating pairs of
`measure.py --short` (open, scroll, stream), with no tests or builds running: each launch held the
heavy and the checks lock, and the last five ran as one block under both. Outside load stayed under
0.8 cores. The `checks_at_start` fields are true only because the harness itself held that lock.

Medians of four, with the range where it matters:

| figure | old | new |
|---|---|---|
| streaming frame gap p95 | 16.8 ms (16.8–33.4) | 16.8 ms (all four) |
| streaming frame gap max | 267 ms (267–333) | 217 ms (217–233) |
| share of streaming gaps of 2+ / 3+ / 4+ refreshes | 4.8 / 3.6 / 3.3 % | 4.1 / 1.9 / 1.4 % |
| streaming long tasks: number / total / longest | 7.5 / 1021 / 270 ms | 3 / 406 / 233 ms |
| scroll: max gap | 33 ms (17–33) | 17 ms (all four) |
| reading just after open: max gap | 133 ms | 75 ms |
| click to lesson visible | 724 ms | 724 ms |
| Send to first text | 837 ms | 473 ms |
| first text to last | 2631 ms | 3026 ms |
| Send to last text | 3459 ms | 3492 ms |
| characters added by the reply | 4092 | 4092 |
| renderer PSS+swap after open / scroll / stream | 313 / 318 / 542 MB | 295 / 312 / 479 MB |

- p95 sits on the edge between one and two refreshes: about 5 % of gaps are longer than one, so a
  single run can read 33 ms (old.2, 6.1 %). The shares show the difference better.
- The text starts sooner and ends at the same time.
- The high "after open" memory seen with a9e6ca30's predecessor (448 MB) did not occur.
- No bisect was run: `new` is not worse at p95 or in scrolling.
