# Page memory in a normal lesson

Branch `exp/lighter-lesson-text`, baseline `a5962290`. Pixal, software rendering under Xvfb, the
real Qt shell with a scripted model and a temporary data dir. The lesson: 20 exchanges, a question
card every fourth one, math, code, a table, and a saved side thread. Memory is PSS+SwapPss in MB.
The laptop still has to confirm totals and smoothness.

## Verdicts

| Change | Measured (renderer, MB) | Verdict |
|---|---|---|
| Abort with a reason that records no stack (`885a7ce0`) | −10 to −20 after one pass of ordinary work; DOM nodes 43,837 → 14,471 | **keep** |
| Collect after a side answer and a panel change (`b94aef81`) | −15 to −18 after the side answer (−70 in one run of three) | **keep** |
| A streaming reply postpones the cleanup (`bd40f82a`) | no memory change; removes a 400 ms stall inside a reply | **keep** |
| Shiki without WebAssembly (`3f7d517c`) | opening peak −7 to −10, settled ±0 | **keep, your decision**: code is now colored in the desktop app and in light mode |
| Plain prose as one sanitized HTML block | about −1, nodes −1,492 | **drop** (not committed) |
| KaTeX `output: 'html'` | about −1 to −3, nodes −941 (one run) | **leave off** |
| V8 flags | none | **drop** |
| Regular `gc()` instead of `last-resort` | +50 kept, 50–75 ms instead of 150–300 ms | **not recommended** |

## What holds the memory

One lesson, one feature removed at a time (`probe.py split`, one run each):

| Lesson | Renderer, settled | Opening peak | JS heap | DOM nodes |
|---|---|---|---|---|
| no lesson open | 122.5 | | 13.1 | 2,041 |
| one exchange | 132.1 | 153.2 | 11.6 | 3,057 |
| full | 155.5 | 229.9 | 18.0 | 12,573 |
| without math | 144.7 | 203.0 | 16.6 | 9,293 |
| without code | 151.0 | 204.8 | 17.6 | 12,423 |
| without question cards | 153.6 | 229.2 | 18.3 | 13,210 |
| without the saved side thread | 152.7 | 226.3 | 18.0 | 12,573 |

The page itself (composer, thread chrome) is about 10 MB, the lesson's content about 23: math 11,
code 4.5, cards 2. An open side panel adds about 7. Removing cards adds nodes, because more rows fit
in what a lesson shows on opening. The composer editor was not removed on its own.

DOM census with the side panel open (nodes): page chrome 5,088, Markdown prose 2,353 (of them 936
comments and 1,026 empty texts), KaTeX HTML 2,243, KaTeX MathML 1,177, table 846, question cards
792, sidebar 643, side chat 600, code 96, composer 6.

Renderer mappings, no lesson → lesson open: V8 6 → 19, PartitionAlloc 6.6 → 9.7, glibc heap
4.7 → 8.7, glibc arenas 14 → 16, other anonymous 14 → 17, libraries 71 → 72, shared memory
4.6 → 7.5. The JS heap of the whole lesson is only 5 MB over no lesson.

## What a longer session keeps

Ordinary work over four lessons (`probe.py use`: replies, side questions, panels, a note, a PDF),
then back to an untouched lesson. Before the fix: 23,080 → 43,837 nodes, surviving a forced GC.
15,538 of the 16,438 new detached nodes were whole closed transcripts, held like this:

`window.saveNotesForClose` → a stale `$derived` in its closure → a disposed
`SessionFilesController` or `SessionNotesController` → its `AbortController`'s reason, a
`DOMException` → the stack it captured (`CallSiteInfo`) → the thread's `fill` closure →
`TranscriptFill.held.row` → the transcript.

A bare `abort()` creates that exception and keeps what the caller's frames reach. All 52 calls now
pass `ABORTED`, and ESLint rejects a bare one. The harness and DevTools hold nothing: the retainer paths
end at the app's own `window`.

After the fix: 12,573 → 14,471, and it stays at 14,471 after a second and third pass. The rest is
one closed Milkdown note editor (about 700 nodes) and Svelte's template cache. JS heap after each
pass: 28.7, 29.7, 30.5.

## Garbage and unused heap

- V8 does not collect by itself in time. With the app's cleanup switched off, three lesson opens
  give a heap of 75 → 163 → 241 MB, a renderer of 221 → 347 → 466, and 18.8k → 57k → 96k nodes.
  Five panel open/close cycles without a collection: heap 18 → 48, 21.7 after a forced one.
- The cleanup (`app/src/lib/layout/idle-cleanup.ts`) does run in real use: 12 calls in one pass of
  ordinary work, each blocking 150–300 ms (200–860 ms in a three-pass run that had also taken a heap
  snapshot). It returns the memory to the system (about 210 → 157 after an opening).
- Simulated critical memory pressure after the cleanup returned nothing more.

| `gc()` variant after an opening | Blocks, ms | Committed heap | Renderer |
|---|---|---|---|
| none | | 76–242 | 219–465 |
| `last-resort`, sync (today) | 145–277 | 18–20 | 155–161 |
| `last-resort`, async | 222–349 | 19–20 | 155–161 |
| regular major, sync | 48–76 | 48–67 | 207–212 |
| regular major, async | 70–77 | 49–61 | 205–210 |

## Raw pairs

Each pair is two fresh apps; the order alternates.

**Abort reason** (`probe.py use`), untouched lesson after one pass and a forced GC:

| Pair | Renderer before → after | Whole app | Nodes |
|---|---|---|---|
| 1 | 214.6 → 194.8 | 637.9 → 618.4 | 43,837 → 14,471 |
| 2 | 211.1 → 197.5 | 634.7 → 621.1 | 43,837 → 14,471 |
| 3 | 207.7 → 197.7 | 631.3 → 621.1 | 43,837 → 14,471 |

Before any work (same pairs): renderer 158.5 → 152.8, 158.7 → 154.3, 158.2 → 154.8.

**Cleanup triggers** (`probe.py panels`: five panel open/close cycles, then a side answer), 7 s
after the side answer:

| Pair | Renderer before → after | Whole app | JS heap |
|---|---|---|---|
| 1 | 189.1 → 170.8 | 609.8 → 592.8 | 29.5 → 25.0 |
| 2 | 187.3 → 172.5 | 608.2 → 593.9 | 30.1 → 25.0 |
| 3 | 239.8 → 169.3 | 661.6 → 589.9 | 68.4 → 25.0 |

After a forced GC both builds are alike (168–172), so this is collection timing, not retention.

**Shiki** (`probe.py split`), while the lesson opens:

| Pair | Renderer peak before → after | Whole app peak | Just opened | Settled |
|---|---|---|---|---|
| 1 | 229.8 → 219.4 | 653.0 → 643.2 | 210.9 → 197.3 | 154.7 → 154.5 |
| 2 | 227.4 → 220.0 | 650.6 → 642.6 | 210.2 → 198.7 | 152.6 → 155.0 |
| 3 | 230.6 → 220.2 | 654.1 → 643.6 | 219.3 → 199.1 | 156.5 → 155.2 |

The desktop's content security policy refuses WebAssembly, so Shiki downloaded and decoded its
18 MB engine on every first code block and then colored nothing (0 → 54 colored spans here).

## Final build against the baseline

`probe.py measure` (open, scroll, side panel, two streamed replies), baseline `a5962290` against
`bd40f82a`:

| Pair | Opening peak, renderer | Whole app | After two replies, renderer | Opening, ms | Longest frame gap in each reply, ms | Typing median / p95, ms |
|---|---|---|---|---|---|---|
| 1 | 231.0 → 218.7 | 653.6 → 643.0 | 180.7 → 180.0 | 728 → 929 | 317, 150 → 133, 133 | 11.2 / 27 → 12.5 / 29 |
| 2 | 229.5 → 220.8 | 653.2 → 644.9 | 178.2 → 181.2 | 691 → 697 | 183, 150 → 133, 133 | 11.4 / 37 → 13.6 / 29 |
| 3 | 230.6 → 218.4 | 655.8 → 642.3 | 179.6 → 179.0 | 673 → 669 | 117, 133 → 283, 133 | 13.2 / 30 → 12.1 / 20 |

A single fresh lesson is no smaller once settled; the gains are the opening peak and what a longer
session no longer keeps. Opening time, frame gaps and typing do not differ beyond the noise here
(single gaps of 280–480 ms appear in both builds).

**The stall that was fixed.** In the build before `bd40f82a` the longest gap in a reply was 117–133 ms
at baseline and 167–183 ms in all three pairs (`raw/pairs-final`). The new panel trigger had
scheduled a cleanup that fired 5 s after the learner pressed Send, inside the reply: a 334 ms
collection and a 400 ms gap (`raw/stream/1-triggers.json`). A pending cleanup from a turn's end could
already do this before; streamed text now counts as activity. A reply that runs for more than a
minute after the request can still be interrupted once.

**Coloring while streaming** (`raw/pairs-stream-shiki`, longest gap per reply): without 150, 133 /
117, 133 / 483, 150; with 117, 133 / 167, 167 / 150, 183. No difference beyond the noise on this
machine; the laptop should confirm it.

## The opening spike

`probe.py alloc`, everything allocated while the lesson opens, garbage included (61 MB, before the
Shiki change): 17.7 the Shiki WebAssembly chunk, 20.3 inside `parseMarkdown` (micromark and its
utilities about 14, KaTeX 2.2, unist-visit 1.7, hastscript 1.3), about 10 Svelte, 3.2
`hast-util-to-html`. Only the first was changed. Parsing in smaller pieces was not tried.

## Tried and dropped

- **Prose as sanitized HTML** (the port of `origin/exp/app-light-dom`, `4eb76843`): settled
  154.5 / 154.4 / 153.5 against 154.5 / 155.0 / 155.2, peak −1, heap −1.1, nodes 12,663 → 11,171,
  opening time and frame gaps unchanged.
- **KaTeX `html`**: settled 153.5, peak 216.9, nodes 11,722 (one run; the second lost to the input
  timeout below). Screen readers would lose math, since the HTML is `aria-hidden`, and copying TeX
  breaks: the copy button and selection copy read the MathML annotation.
- **V8 flags** (`--optimize-for-size`, `--heap-growing-percent=30`, `--max-semi-space-size=2`,
  `--memory-saver-mode`): without the cleanup the heap still grows 68 → 156 → 235 MB; settled
  renderer 155–157 against 155.

## Raw results

`raw/<group>/<run>.json` is each run's `run.json`; `raw/single` holds the one-off runs with their
DOM censuses and detached-node reports, `raw/mappings.md` the renderer mappings, and
`prose-as-html.patch` the dropped change. Heap snapshots and `smaps` files are not kept.

## Running it

`HARNESS` is `experiments/desktop` of `origin/exp/normal-use-bench` at `ba162a23`, extracted with
`git archive`. `--spa` takes a built SPA.

```sh
HARNESS=<harness> xvfb-run -a -s '-screen 0 1920x1080x24' backend/.venv/bin/python \
  experiments/desktop/results/pixal/2026-12-30-lesson-text/probe.py split --spa <spa> --out <dir>
```

- `seed.py` writes the lessons, `census.js` counts nodes by owner, `summarize.py` tables the points
  and renderer mappings, `detached.py` groups detached nodes by holder from two heap snapshots, and
  `alloc.mjs` groups an allocation profile (build with `--sourcemap`).
- **Never take a heap snapshot before a memory reading.** It adds 180–230 MB of native memory to
  the renderer that never comes back. Renderer figures from runs with `--snapshots` are not used.
- Under Xvfb, `Input.dispatchMouseEvent` times out in some runs; such a run was repeated.
- Pixal lacks some Qt xcb libraries; they were unpacked locally and found with `LD_LIBRARY_PATH`.
