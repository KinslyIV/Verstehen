# Audits

## Neon, on the laptop baseline (29 December 2026)

Read-only audit by Gemini Neon of the [baseline](../results/laptop/2026-12-29-baseline/SUMMARY.md).
Gains are its estimates until a branch measures them.

**Verdict on the original question:** the evidence says no large saving needs Qt replaced or the
backend split. CEF saved about 5% in the rough Pixal test; the split helps stalls caused by Python,
not memory.

| # | Proposal | Estimated gain | Branch |
|---|---|---|---|
| 1 | Keep NVIDIA's EGL libraries out when Mesa renders | 20-23 MB idle | `exp/desktop-knobs` |
| 2 | Allocator settings or another allocator for the renderer heap; fewer raster threads | 50-120 MB after closing | `exp/desktop-knobs` |
| 3 | Shorter terminal scrollback, earlier eviction | 15-30 MB per heavy terminal | later; changes what the learner keeps |
| 4 | Lighter math, prose and code DOM | 60-140 MB at the peak | `exp/app-light-dom` |
| 5 | Streamed text stops re-deriving the whole thread; first text without a full refresh | stream gap 683 to under 100 ms, first text 200-450 ms sooner | `exp/app-streaming` |
| 6 | Mount only the rows near the viewport | 150-300 MB at the peak | after 4; breaks find-in-page, needs the user |
| 7 | Defer backend imports | 30-55 MB idle, faster start | later |

**Correction:** the audit expects glibc's mmap threshold to grow dynamically. `configure_heap_limits`
sets `MALLOC_TRIM_THRESHOLD_`, which turns that off, so 131072 would change nothing; the branch
tests lower values.

**Rejected by the audit:** trimming the renderer from outside (sandboxed, no hook), DevTools memory
pressure (needs a debugging port), discarding the page (loses live terminals), a separate GPU process,
and more frequent backend trims (measured: frees nothing).

## Long lessons: advice before building (29 December 2026)

Neon's read-only advice for `exp/session-window`, with what was checked against the laptop run
`results/laptop/2026-12-29-knobs/screen/qt/run.json`.

| Advice | Status |
|---|---|
| The 133 ms scroll hitch is our own idle cleanup: a synchronous full GC 5 s after opening | Supported by the run: the longest frame falls where the renderer drops from 373 to 263 MB. Fix assigned |
| The +330 MB while streaming comes from rebuilding `entries` on each update, so every settled row recomputes | The rebuild is in the code; but cutting allocation by 22% left the peak unchanged. A forced GC mid-reply frees 138 of 496 MB, so much of the spike is garbage V8 has not collected yet |
| Window the rows' inner content, about -140 to -190 MB when a lesson opens | Supported: opening is mostly live DOM and component state, only ~17 MB garbage (Pixal). `exp/session-window` builds it |
| Do not paginate the session request: about 1 MB, and the page's summaries need the full history | Confirmed: 190 KB, parsed in 1 ms. No pagination |

## Separate PDF process: performance review (29 December 2026)

Neon's verdict on PR #199: good to ship.

| Suggestion | Decision |
|---|---|
| The packaged PDF process loads app modules it never uses | Fixed. Measured from source on Pixal: those imports cost about 14 MB and 0.65 s |
| Hand the child an open file instead of the bytes: a 200 MB textbook is copied on every call | Later, if large PDFs matter in real use |
| Longer idle time than 5 s, so the model's thinking does not restart it | Later: a restart costs about 0.15 s |
| Trim the child's caches between calls, keep documents open, return pages one at a time | Not now: small gain |

## Smoother lessons: performance review (29 December 2026)

Neon's verdict on `fix/smoother-lessons`: good to ship, no regression expected in realistic use.

| Suggestion | Decision |
|---|---|
| Keep 1 parsed tree of a growing reply instead of 32; the old ones may outlive the quick collections | Shipped in PR #200 |
| Text-only updates re-run whole-lesson summaries 40 times a second | Profile first on `exp/app-streaming-2`; build only if the cost is real |
| An asynchronous full `gc()` at turn end instead of the blocking one | Later, if the blocking one is still felt after the 5 s idle wait |
| Smaller young-generation limits | Rejected: they push more garbage into old space. A larger limit costs baseline memory |
| The idle cleanup is not cancelled when a new turn starts | Accepted: it could already fire mid-turn before this change |

## What stays in memory after closing (29 December 2026)

| Closed | What stays | Decision |
|---|---|---|
| A lesson after sending a message | the whole lesson, ~93,800 nodes: `prosemirror-history` keeps the last edited editor's plugins | Fixed in PR #201: ~6,200 nodes |
| A lesson without typing | ~6,200 nodes and ~39 MB, the same after 5 reopened or 5 different lessons | Not growing; not pursued |
| A note | one note, ~555 nodes, the same after 1 or 40 notes: the same history plugin, and `@milkdown/utils` keeps the last plugin it built | Not fixed: bounded, and the workaround rewrites library internals |

## Final normal-use numbers (30 December 2026)

Neon read the final comparison and the code. The savings hold in every pair.

| Finding | Decision |
|---|---|
| "Grows 50 MB in 6 minutes" is too strong: most is one-time loading | Accepted after checking the raw checkpoints; both READMEs corrected |
| One 1080p RAM peak is higher in `combined`, 3 of 3 pairs | Accepted, recorded |
| One long run kept a left lesson until a forced collection | Recorded; one run of three, ~13 MB |
| Highlight, parse and Mermaid caches are only cleared when the window is hidden | Not pursued: growth is already 3-6 MB, and clearing them costs re-rendering |
| Preload to win back 13-28 ms on the first reply or 29-54 ms on a PDF | Rejected: costs more memory than it is worth |
