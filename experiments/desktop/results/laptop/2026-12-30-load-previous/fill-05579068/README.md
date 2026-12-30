# The reworked fill: `exp/load-previous` 05579068 (laptop, 2026-12-30)

A = `dev` 1efaf4d0, C = 05579068 (added rows arrive as placeholders, what will be seen is filled
first, the rest about 7 ms a frame, memory cleanup after filling). Same setup, lesson, backend and
rules as [the first measurement](../README.md) of B (c0b7f9e5). 3 alternating pairs, no failed or
contended runs, no page errors. Values are pair 1/2/3. Raw runs: [`pairs/`](pairs/).

**Total** is PSS+swap of every app process. **Late** is the share of frames over 17 ms. **Visible**
is click to painted with content in view; **filled** is how long placeholders existed; **settled** is
click to the last DOM change or long task, which in C includes the idle memory cleanup.

## Jumps and one press

| | A | C |
|---|---|---|
| minimap jump: visible ms | 73/88/69 | 239/240/234 |
| minimap jump: longest freeze ms | 33 | 200/200/217 |
| minimap jump: filled ms | none | 4728/4780/4706 |
| minimap jump: settled ms | 95/85/88 | 11678/11672/11594 |
| plan jump: visible ms | 99/153/84 | 265/264/256 |
| plan jump: longest freeze ms | 67/67/83 | 233/233/217 |
| plan jump: filled / settled ms | none / 1639/1638/102 | about 5030 / about 12000 |
| one press: visible ms | - | 182/184/184 |
| one press: longest freeze ms | - | 100 |
| one press: filled / settled ms | - | 700/684/675, 1450/1424/1434 |

B's minimap jump was about 2.0 s visible with a 1.9-2.0 s freeze; its press about 440 ms with a
400 ms freeze. Loading everything took 7 presses, each 148-247 ms visible, 100-183 ms freeze,
filled in 0.65-1.1 s.

The plan link is not in the benchmark lesson. For the `plan` mode only, the script adds one
role-less question on plan node `step-1` to the first lesson reply (307 rows instead of 306).

## The row being read, during a press and its fill

Its on-screen position moved at most 0.42 px (0.47 px on the last press) and ended 0.11-0.12 px
from where it started, sampled every frame; the row was never removed. No empty row was ever in
view during any press.

## Fling started the moment a far jump shows

Fling down about 90,000 px and back, same in both.

| | A | C |
|---|---|---|
| late % | 1.4/1.7/2.4 | 9.3/8.2/7.1 |
| frame gap p95 / max ms | 16.8 / 83/67/83 | 33.3 / 50 |
| frames with an empty row in view | 0 | 84/87/87 of 404-413 |
| most empty rows in view | 0 | 7 |
| time with an empty row, total / longest ms | 0 | 1450/1436/1445, 833/806/814 |

In C 125-130 rows were still placeholders when the fling ended (filling pauses while scrolling), and
filling took 6.8-6.9 s in all. A jump without a fling had no empty row in view in any frame.

## Memory with everything loaded

C is loaded by pressing 7 times; A has everything from opening. Waits are after the last input. A's
"8 s" reading was taken at about 11 s, because opening A had not settled by 8 s.

| total MB (page MB) | A | C |
|---|---|---|
| loaded, 8 s | 717/721/724 (299/302/303) | 694/677/695 (269/260/276) |
| loaded, 20 s | 718/722/724 (299/302/303) | 694/678/696 (269/260/276) |
| scrolled through, 8 s | 740/744/747 (318/321/322) | 735/719/737 (307/298/315) |
| scrolled through, 20 s | 740/744/747 (318/321/322) | 735/719/737 (307/298/315) |
| after a minimap jump, 8 s | 722/730/721 (301/305/300) | 714/722/713 (292/297/293), at 13.4 s |
| after a minimap jump, 20 s | 721/729/720 (300/304/299) | 714/722/713 (292/297/293) |

C minus A at 20 s: loaded -24/-44/-28, scrolled -5/-26/-10 MB. B had +80 to +88 MB after scrolling.
The 8 s and 20 s readings are the same to within 1 MB.

## Earlier gains, 150-exchange lesson

| | A | C |
|---|---|---|
| open: visible / settled ms | 698/725/740, 9722/9424/9478 | 527/548/543, 1646/1864/1842 |
| open: longest freeze ms | 400/417/433 | 283/300/317 |
| total / page after open MB | 720/737/726, 302/314/305 | 583/579/583, 167/164/167 |
| total / page after streamed reply MB | 912/931/907, 479/493/473 | 689/687/688, 259/259/259 |
| total peak while streaming MB | 876/918/869 | 688/687/688 |
| total closed+60 s MB | 600/616/641 | 600/600/600 |
| first text ms | 576/568/481 | 371/358/317 |
| frames while streaming: late %, max ms | 5.3/4.2/5.4, 150/150/167 | 0.4/1.3/0.9, 33 |
| long tasks while streaming | 3-4, longest 167-176 ms | 0 |

## Fling and drag (late %, max gap ms)

| | A | C, opening rows | A, after "all" | C, everything loaded |
|---|---|---|---|---|
| fling 1 | 1.6/1.2/1.6, 67 | 0/0.4/0.4, 17-33 | 1.6/1.2/0.8, 67 | 1.6/1.2/0.4, 50/33/67 |
| fling 2 | 0.4, 67 | 0, 17 | 0.8/0.4/0.4, 67 | 0.4/0.7/0.7, 83 |
| drag 1 | 1.4/2.8/2.8, 33 | 1.4/0/0, 33/17/17 | 5.7/0/1.4, 33/17/33 | 2.9/6.0/4.3, 100/83/83 |
| drag 2 | 1.4, 33 | 0, 17 | 2.8/0/0, 33/17/17 | 2.8, 33 |

The first two columns come from the `full` runs, the last two from the `all` runs.

## Screenshots

Fixture data only; taken in a separate launch and looked at.
[`before-press.png`](screens/before-press.png) and [`after-press.png`](screens/after-press.png): the
same rows sit in the same places, with older rows now above.
[`after-jump.png`](screens/after-jump.png): the lesson's first step, fully drawn, no blank row (the
minimap tooltip is open because of the click).

## Disagreements between pairs

- A, closed+60 s: 600/616/641 MB.
- A, plan jump settled: 1.6 s in two pairs, 0.1 s in the third.
- A, first drag with everything loaded: late 5.7/0/1.4 %.

## Not measured

- The short lesson (its opening path is unchanged: all 11 rows mount with content).
- Empty rows in view while a lesson opens, or during the opening-rows fling and drag.
- A fling during the fill that follows a press, or a press or jump during a streaming reply.
- Streaming and closed+60 s after older rows were loaded.
- Screenshots during a fill with empty rows.
- How long the idle cleanup itself freezes the page (it is inside "settled" and the long tasks).
