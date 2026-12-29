# Study session on the laptop, 2026-12-29: incomplete

No pass completed, and `split-qt-nosandbox` never got past opening the PDF, so it says nothing about
the split. Dropped steps: PDF text selection (small text, see below) and the final `quiet` step (the
note editor's click point goes off screen). `job+note` later failed the same way. Raw runs are not
committed.

Typing delay p95 ms, `qt-nosandbox`, two partial runs (outside load at most 0.2 cores):

| step | run 1 | run 2 | alone, run 1 / run 2 |
| --- | --- | --- | --- |
| reply + PDF scroll | 51 | 45 | reply 25 / 26 |
| reply + side chat | 61 | 56 | side 24 / 23 |
| job + note | 35 | 37 | note 55 / 50, job 24 / 28 |

## PDF text selection

Dragging over PDF text 5.6 px tall (56% zoom, 373 px panel) leaves `getSelection()` empty. The same
line selects at 11 and 17 px, as do double-click, the 10 px heading and lesson text. Same on the
frontend of dev 3446966a (on the merged backend, with the `data-painted` marker added). Synthetic
CDP mouse events only; the cause is not established.
