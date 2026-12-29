# Why follow mode releases in QtWebEngine, and the Codex pass

2026-12-29, Pixal, Qt shell under Xvfb (software rendering), one launch per lock hold. No app code
changed.

## Follow mode releasing during a long reply

Two-reply probe: 306 rows, PDF open, two 500-chunk replies, the arrow pressed before each send. All
runs used this branch's backend; only the frontend build differed. A log hook was added to each
throwaway bundle where follow mode is released.

| frontend | runs | replies | ended with follow released |
|---|---|---|---|
| `7a23d6bd` (before the row fix) | 3 | 6 | 0 |
| `a9e6ca30` (with the row fix) | 3 | 6 | 0 |
| this branch, based on `origin/dev` (control) | 3 | 6 | 6 |

**`a9e6ca30` is not what stops it**: the build without it does not release either. What both have
and `dev` lacks is `98beca1b` (`[scrollbar-color:auto]` on the transcript content). `origin/dev` at
`3446966a` does not contain it, so `dev` has this bug.

### Cause

1. While the app scrolls by itself, the viewport sets a `scrollbar-color`
   (`message-scroller-viewport.svelte:16`), and every row inherits it.
2. Chromium then ignores the app's 6 px `::-webkit-scrollbar` (`app/src/routes/layout.css:152`) and
   draws the standard one. A row with a horizontally scrolling block (code, table, formula) grows
   9 px, and shrinks 9 px when the autoscroll flag clears.
3. When such a row above the view shrinks, scroll anchoring moves `scrollTop` up by the same 9 px.
4. If a new line is not yet followed at that moment, the library reads it as the learner scrolling
   up and releases (`message-scroller.svelte.js:428-434`).

Seen at release: the row 6 from the end went 922 → 913 px and `scrollTop` 69280 to 9 px less, with
the flag just cleared and content below. Two such rows give the 18 px case. In a bare page on
Chromium 159 with scrollbars shown, the same block is 21 px, 30 px under an inherited
`scrollbar-color`, and 21 px again with the reset.

**Smallest fix:** the one class already in `98beca1b`
(`message-scroller-content.svelte:17` on `fix/smoother-lessons`). No new change is needed there.
It has no test for this behavior. The library rule is unchanged, so another shrink above the view
could still release it; none was seen.

Not isolated: the control differs from `7a23d6bd` by four frontend commits, and no build with only
`98beca1b` was run. The attribution rests on the three steps above.

My earlier "did not reproduce" runs were headless Chromium, where Playwright hides scrollbars by
default, which would hide this (not rechecked). The row collapse fixed by `a9e6ca30` is a separate,
real jump; it did not cause this release.

## Codex live pass

`gpt-6-luna`, thinking `low` (the lowest the app offers, `providers/codex/catalog.py:15`),
`attention.pdf`, one pass at 18:45 UTC. Numbers in
[../2026-12-29-live-codex](../2026-12-29-live-codex/report.md). No limit was hit.

- All six steps passed. PDF job 10 s (`pdf_info`, `pdf_render`, `pdf_extract`), demo job 37 s.
- 18 model requests: 9 teacher, 4 PDF reader, 3 demo builder, 1 side question, 1 title.
- Processes: two `codex app-server` (124 and 168 MB), `codex debug models` (51 MB) and one `agy`
  (250 MB) although the pass was Codex, presumably from the model refresh. Peak together 374 MB,
  app 755 MB. One `app-server` was alive 30 s after the work; none survived closing.

### The two logged errors

Both are `Task was destroyed but it is pending!` for a `Queue.get()` task.

- `backend/src/verstehen/session/events.py:88` creates `incoming = create_task(queue.get())`. The
  `finally` at line 101 cancels only `closing`, so a disconnect during the wait leaves `incoming`.
- The two `/api/events` streams opened at 18:45:29 were dropped by the harness's page reload at
  18:45:32, and collection logged them at 18:46:19.
- An offline script shows a pending `Queue.get` left after cancelling a subscriber. It did not emit
  the log line itself, so the tie to these two lines rests on the matching count and signature.
- Nothing is lost; it is one ERROR per dropped event stream. Smallest fix: cancel `incoming` in that
  `finally` as well.

The app's stderr also holds one Chromium `Failed to send GpuControl.CreateCommandBuffer` at startup,
probably because Xvfb has no GPU. The scratch folder `/tmp/verstehen-live-day3fdye` and
`~/bench-artifacts/live-codex` are kept.
