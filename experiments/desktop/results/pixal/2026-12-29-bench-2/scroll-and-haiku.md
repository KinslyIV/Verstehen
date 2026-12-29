# Two diagnoses: the thread that did not follow, and the haiku lesson turn

2026-12-29, Pixal. Headless Playwright Chromium, scripted model, the app code of `origin/dev` (the
branch differs by two lines in the PDF viewer). Throwaway flows; no app code changed.

## 1. After a long reply, the next send can leave the view on the previous exchange

**The stuck view did not reproduce.** The row collapse that matches the study's jump did.

Later the same day the release was traced in QtWebEngine to a different cause:
[release-cause-and-codex.md](release-cause-and-codex.md).

### Reproduced: an older long reply collapses

History: one reply about 3000 px tall, then enough entries that it leaves the newest 12 on the next
send or reply. Its row went from 3023 px to 160 px and `scrollTop` fell by about 2,863 px (the study
saw 2,965 px).

| case | runs | row collapsed | view left off the end |
|---|---|---|---|
| leaves the newest 12 | 10, plus 9 at CPU ×4 or ×12 | 19/19 | 0 |
| stays in the newest 12 | 5, plus 3 at ×12 | 0/8 | 0 |
| leaves, `contain-intrinsic-size` kept (CSS stand-in for the fix) | 10, plus 6 at ×12 | 0/16 | 0 |

Cause, in `app/`:
- `src/lib/components/session-thread.svelte:508`: `eager={index >= entries.length - FIRST_ROWS}`
  (12, line 153).
- `src/lib/components/ui/message-scroller/message-scroller-item.svelte:22`: only rows that are not
  eager get `contain-intrinsic-size: auto 10rem`. A row leaving the newest 12 gets
  `content-visibility: auto` with no remembered height, so off screen it takes the 10rem placeholder.

### Not reproduced: the release of follow mode

`reconcileFollowMode` (`@shadcn-svelte/primitives`, `message-scroller.svelte.js:416`) stops
following when `scrollTop` falls while content lies below, outside its own autoscroll, whether or
not the learner did it. That would turn the collapse into a stuck view, but in these runs the fall
came during an autoscroll or clamped at the end, so follow held. This half is a hypothesis.

Also ruled out as enough on their own:
- 600 short never-drawn rows with a send right after opening (`measureRows` shrinking them).
- The study's own long lesson (309 entries, pictures dropped), two long replies in a row, at CPU ×4,
  and once at normal speed with the right panel open. Both replies ended at the bottom.

Not tried: QtWebEngine, software rendering, a PDF open in the panel.

### Other facts
- No component sets `scrollAnchor`, so a send never scrolls to the new message by itself. The view
  moves only while it is still following.
- The harness did not cause it: in the QtWebEngine two-reply probe, follow stopped about 3 s into a
  long reply with no scrolling of the thread by the harness.
- LearnHarness's docs (`docs/learnharness/`) say nothing about scrolling on send.
- `origin/fix/smoother-lessons` changes neither the eager rule nor the release rule (read, not run).

### Smallest fix (not applied)
Give every row `[contain-intrinsic-size:auto_10rem]` and keep only `content-visibility: auto`
conditional. That removes the collapse; it is not shown to remove the stuck view. To guarantee a
learner sees what they sent, call the scroller's `scrollToEnd` on send: a behavior decision.

## 2. The haiku lesson turn

**The failed pass is unexplained and was not seen again.** Its data and log were deleted with its
temporary folder. The one repeat of that turn, with data and log kept:

- One teacher request, 10 s, 25k input tokens: a thinking block and one well-formed
  `ask_user_question` call. No prose, no rejected call, no retry, no error in the log.
- The dock shows it with four options, "Your thinking" and "Submit answer", and the harness's own
  selector matches it.

So a normal question is recognised. In the failed pass no question dock was on screen at the answer
step or at the later jobs step, which points to no pending question then (haiku replying in prose is
one way), not to a selector missing a shown question. That is an inference.

Correction to the earlier report: 6 teacher requests and 155k input tokens were the whole pass (about
25k each), not the lesson turn.

The 2 errors per pass were not inspected (log deleted); the repeat logged none. The study runs logged
two lines at shutdown ("Cancel 1 running task(s)…", "Exception in ASGI application"), probably the
same.
