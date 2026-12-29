# Attribution on Pixal, unchanged code

`scripts/window/probe.py`, one run, headless Xvfb with software rendering, variant `qt`. It only
says where memory goes; the laptop decides. Raw figures: [attr-before.json](attr-before.json).

Renderer PSS+swap in MB. Allocator rows overlap, so they do not add up.

| | idle | open | after forced GC | streamed, after GC | closed + 10 s, after GC |
|---|---|---|---|---|---|
| renderer | 135 | 291 | 275 | 349 (peak 496) | 258 |
| DOM and layout (`blink_gc`) | 4 | 58 | 49 | 82 | 37 |
| JS (`v8`) | 12 | 73 | 64 | 66 | 29 |
| tiles (`cc` / `shared_memory`) | 4 / 18 | 28 / 41 | 28 / 41 | 20 / 33 | 11 / 24 |
| `partition_alloc` + `malloc` | 17 | 34 | 34 | 37 | 30 |
| DOM nodes | 2.3k | 88k | 88k | 91k | 93k |

- Entries request: 190 KB, 1 ms to parse, 0.2 MB of heap. Paginating the data is not worth it.
- Markdown trees of the lesson's text are about 12 MB (1,126 blocks, the same texts parsed in Node).
- Garbage after opening is about 17 MB, so opening is mostly live DOM and component state.
- Streaming: a forced collection mid-reply takes 496 to 358 MB (heap 131 to 63), so most of the
  spike is uncollected garbage. Left to `exp/app-streaming`.
- After closing the lesson about 93k nodes survive two forced collections here. The laptop run
  falls to about 7,500, so this is specific to Pixal and unexplained.
