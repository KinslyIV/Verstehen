# Mounting only the transcript rows near the view (laptop, 2026-12-29)

**Verdict: do not ship.** It saves much memory and makes opening and streaming better, but fast
scrolling gets clearly less smooth, and the goal was scrolling as smooth as before or better.

## What was compared

Three alternating pairs each, one launch of the 150-exchange seeded lesson per run, GPU on, in the
invisible compositor (`../../../scripts/window/`). Both sides use the same backend.

- **Today:** the SPA with the shipped lesson fixes (`c140cf96`).
- **Windowed:** the same plus windowing, as first built (`a6591e43`, files in `untuned/`).
- **Tuned:** view first, neighbours over frames without scrolling, far rows emptied after a pause
  (`2479b38d`, files in this folder, paired with its own "today" runs).

Medians. "Late" is a frame gap over one refresh (17 ms).

## Memory (renderer PSS + SwapPss, MB)

| point | today | windowed | tuned |
|---|---|---|---|
| idle | 130 | 132 | 123 |
| long lesson open | 294 | 175 | 174 |
| after scrolling | 310 | 215 | 213 |
| after fling, drag, Page Up, then typing | 322 | 366 | **551** |
| peak while streaming | 471 | 367 | **555** |
| after the reply | 487 | 367 | **554** |
| lesson closed | 211 | 181 | 192 |

With the lesson open: whole app 337 → 218 MB, DOM nodes 88.6k → 15.0k, JS heap 59 → 27 MB.
Ten seconds after closing: nodes 93.3k → 20.1k (2.3k before opening; not investigated further).

## Smoothness

| figure | today | windowed | tuned (today beside it) |
|---|---|---|---|
| lesson open | 719 ms | 615 ms | 672 ms (740) |
| first text after Send | 556 ms | 331 ms | 369 ms (567) |
| Send to last text | 3.48 s | 3.49 s | 3.48 s (3.46) |
| streaming, worst gap | 150 ms | 33 ms | 50 ms (150) |
| reading across the cleanup, worst gap | 83 ms | 67 ms | 50 ms (100) |
| wheel scroll, late / worst | 0% / 17 ms | 1.5% / 50 ms | 3.6% / 50 ms (0% / 17 ms) |
| fling, late / p95 / worst | 0.4% / 17 / 67 ms | 31% / 67 / 100 ms | 48% / 50 / 100 ms (0.4% / 17 / 67) |
| scrollbar drag, late / p95 / worst | 1% / 17 / 33 ms | 47% / 117 / 150 ms | 27% / 33 / 50 ms (0% / 17 / 17) |
| Page Up and Down, worst gap | 67 ms | 33 ms | 33 ms (83) |

No run showed a blank row in a frame, a page error, or a gap from the end after opening.

## Why fast scrolling is slower

Today every row already exists, so a jump only paints it. Windowed, a jump builds the rows from
scratch: a CDP profile put scripting for one drag (ten jumps) at 60 ms today, 870 ms windowed and
580 ms tuned. One screen of rows costs about 50 ms of script here, several frames.

## Why the tuned build holds more memory after fast scrolling

Emptying rows only after a pause lets the discarded DOM pile up: up to 155k nodes right after
typing, against 15k live ones. It is collected by the time the lesson is closed. Whether the idle
cleanup (5 s without input) would have collected it sooner was not measured.
