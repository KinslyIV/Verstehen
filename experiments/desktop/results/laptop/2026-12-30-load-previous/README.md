# "Load previous messages": does it pay off? (laptop, 2026-12-30)

A = `dev` 1efaf4d0, B = `exp/load-previous` c0b7f9e5 (branched from A). Only the two page builds
differ; both were served by this branch's backend (dev's backend plus the split desktop and the fake
model's `chunks`; dev's own fake model rejects the harness's scripted replies). So the Qt shell and
server are the compare branch's, the same for both sides.

Laptop, Qt, invisible compositor, 1920x1080, fake model, temporary data dir, 3 alternating pairs.
No run failed, none was contended (other load 0.05-0.13 cores). Values are pair 1/2/3.
All figures, per pair: [`tables.txt`](tables.txt); raw runs: [`pairs/`](pairs/).

**Total** is PSS+swap of every app process. **Late** is the share of frames over 17 ms.
**Visible** is click to painted; **settled** is click to the last DOM change or long task.

The reworked fill (05579068) is measured in [`fill-05579068/`](fill-05579068/README.md).

## 150-exchange lesson

| | A | B |
|---|---|---|
| open, visible text ms | 694/728/768 | 578/584/573 |
| open, settled ms | 9712/9544/9793 | 1554/1577/1549 |
| open, longest freeze ms | 400/417/450 | 300/283/283 |
| rows / DOM nodes after open | 306 / 88.7k | 41 / 14.5k |
| page memory open MB | 300/301/293 | 161/158/160 |
| total memory open MB | 713/714/708 | 571/567/573 |
| page / total after streamed reply | 480/480/471 and 907/909/900 | 252/251/251 and 674/673/677 |
| total peak while streaming | 868/901/888 | 674/673/676 |
| first text of reply ms | 594/428/622 | 347/322/318 |
| long tasks while streaming (count, longest) | 3, 156/183/205 ms | 0 |
| frames while streaming: late %, max ms | 4.4/4.2/4.3, 150/167/183 | 0.9/0.9/0.9, 33 |
| page memory closed+60 s | 204/171/166 | 161/160/160 |
| total memory closed+60 s | 628/597/592 | 583/581/585 |

Reply duration after first text was 2.9-3.0 s in A and 3.1 s in B.

## Scrolling (late %, max frame gap ms; p95 was 16.7-16.8 ms everywhere)

| | A | B, opening rows | B, everything loaded |
|---|---|---|---|
| fling, first pass | 0.8/1.6/0.8, 67 | 0.4, 33 | 0.7, 33/67/67 |
| fling, second | 0.4, 83/50/67 | 0, 17 | 0, 17 |
| drag, first | 1.4/4.2/4.2, 33 | 0, 17 | 2.8/2.8/1.4, 33 |
| drag, second | 1.4/0/0, 83/17/17 | 0, 17 | 2.8/2.8/2.8, 33 |

A drag pass is about 73 frames, so one late frame is 1.4 %. B's opening rows are 10.7k px of
scrolling against 79k px for A and for B fully loaded.

## Loading older rows (B)

| | B |
|---|---|
| first press: visible / settled / freeze ms | 444/443/436, 1117/1102/1119, 400/417/417 |
| page / total after one press MB | 195/195/202, 606/607/614 |
| presses to load everything | 7; visible 261-468 ms, freeze 217-433 ms each |
| minimap jump to oldest: visible ms | 2013/2114/2019 (A: 56/58/54) |
| minimap jump: settled ms | 6560/6683/6587 (A: 42/40/50) |
| minimap jump: longest freeze ms | 1917/2017/1933 (A: 33-50) |
| page / total after jump MB | 398/395/399, 813/811/815 (A: 303/302/305, 716/713/719) |
| page / total, everything loaded by pressing MB | 302/306/305, 721/722/721 (A open: 300/301/293, 713/714/708) |
| page / total, everything loaded and scrolled MB | 395/402/400, 817/820/819 (A scrolled: 320/320/314, 736/738/733) |

The jump was made after one press, leaving the chat and reopening it (41 rows again). It ends with
303 of 306 rows: the three rows before the first minimap tick stay unloaded.

## Short lesson (11 rows)

| | A | B |
|---|---|---|
| open, visible ms | 424/418/431 | 451/449/488 |
| open, settled ms | 714/662/718 | 733/708/709 |
| page / total MB | 143/143/147, 553/555/555 | 141/152/147, 551/564/557 |

Open time did not come out identical. B minus A per pair: first run -25/-3/0 ms, main run
+27/+31/+57 ms, five extra pairs ([`short-extra/`](short-extra/)) -33/+13/+40/+20/+34 ms. Median of
the 11 pairs: +20 ms, B slower in 7. Memory differences go both ways.

## What disagreed between pairs

- Short lesson open time, above.
- A, closed+60 s: pair 1 kept 204 MB of page memory, pairs 2 and 3 171 and 166.
- A, first text of the reply: 428 to 622 ms.

## The first run

[`first-run-page-only-memory/`](first-run-page-only-memory/) is a complete earlier set. Its `app_mb`
left out the main Qt and backend process (about 371 MB), so the three pairs were repeated. Its page
memory, DOM and timing figures agree with the tables above except the short lesson.

## Not measured

- A jump from the plan panel (only the minimap).
- Whether the reading position stays put when the button is pressed, and anything visual: no
  screenshots were taken or checked.
- Streaming, or closed+60 s memory, after older rows were loaded.
- Whether the memory after a jump or after loading everything falls if left longer than 8 s.
- Scripts that wait for a demo or diagram near the start of a lesson were not updated for B.
