# Light lesson DOM on Pixal

The experiment compares the SPA at `9b4cb61f` with settled Markdown rendered as a single sanitized HTML insertion for blocks without custom controls. QtWebEngine 140 ran in a 1280 × 800 window on Xvfb, with Chromium GPU acceleration off. Times and PSS describe this software-rendered comparison on Pixal.

## Node census

The census walks the live lesson scroller after all 150 exchanges are mounted. Each node is counted once. Comments and empty text nodes are counted separately as markers and anchors. Block or component boundary markers count under the nearest matching source, so some wrappers and anchors are grouped together. Chromium's separate **Nodes** counter includes nodes outside the scroller and can include detached nodes.

| Source | Baseline nodes | Baseline comments | Baseline empty text | Settled prose trial nodes |
| --- | ---: | ---: | ---: | ---: |
| Markdown prose and recursive wrappers | 28,763 | 11,322 | 12,884 | 15,977 |
| KaTeX visual HTML | 17,550 | 0 | 0 | 17,550 |
| Thread and other lesson UI | 14,942 | 7,986 | 3,382 | 14,942 |
| Message and block chrome | 14,081 | 5,486 | 3,641 | 14,081 |
| KaTeX MathML | 8,250 | 0 | 0 | 8,250 |
| Code lines and tokens | 720 | 180 | 30 | 720 |
| KaTeX outer wrappers | 450 | 0 | 0 | 450 |
| Plan SVG | 93 | 30 | 9 | 93 |
| Mermaid SVG | 0 | 0 | 0 | 0 |
| **Live nodes** | **84,849** | **25,004** | **19,946** | **72,063** |

The 309 entries include one inline formula and one display formula in each of 150 explanations, 30 three-line Python fences, 15 tables, seven learner images, one plan SVG and one demo. The prose is templated. This is a plausible math-heavy lesson, with more regular math and shorter code than a varied transcript. The scripted derivative lesson `teach-predict-check` uses some math and a Mermaid diagram, and the scripted code comprehension question has a single long Python line. Actual transcript frequencies are unknown.

The desktop CSP blocked `wasm-eval` and Shiki fell back to plain lines for all 30 fences. The node census therefore reflects the code markup that Pixal's desktop actually mounted. The Chromium Vitest fixtures rendered highlighted tokens.

## Trials

- **Settled prose.** 12,786 live nodes removed (15.1%), all comments or empty-text anchors. The first corrected diagnostic run went from 1,203 to 1,014 ms for first visible lesson text, and 5,843 to 5,142 ms to mount all exchanges. Peak lesson PSS went from 793 to 777 MiB. The paired measurements below exclude the diagnostic tree walk.
- **KaTeX HTML only.** The compact renderer preserved the visual KaTeX HTML and stored TeX for the math label and copy. Removing the MathML subtree in the baseline reduced the mounted lesson by 8,250 nodes. Chromium's search for `∫` reached both the MathML and the visual HTML of the baseline. After removal the matches were all in visual HTML. Dropped to preserve find-in-page and structured math access.

- **Message chrome.** Using native Copy and Revert buttons with the same button classes removed 1,510 anchors (72,063 to 70,553 live nodes). First visible lesson text took 1,014 versus 1,031 ms and peak lesson PSS was 777 versus 804 MiB. Dropped for lack of a clear memory or latency gain.

## Paired result

Three alternating pairs without the tree walk, whole-run peak in MiB. Pair 2's baseline ran while
other work used the machine, so it does not count as a clean pair.

| Pair | First lesson text, before / after | Full mount, before / after | Peak, before / after |
| --- | ---: | ---: | ---: |
| 1 | 1,298 / 1,088 ms | 5,887 / 5,149 ms | 791 / 781 |
| 2 (contended) | 1,165 / 1,135 ms | 5,298 / 5,068 ms | 834 / 792 |
| 3 | 1,136 / 1,460 ms | 5,168 / 5,331 ms | 817 / 791 |

The page has 15% fewer nodes and the peak was lower each time, by 10 to 42 MiB. The faster opening
of the first run did not repeat, so no speed gain is shown. The laptop decides whether to keep it.

## Learner behavior

The before and after Playwright runs passed `lesson-quotes`, `markdown-composer`,
`session-files-attach-view`, `question-layout-stacked`, and `teach-predict-check`. Both plan and
Mermaid expanded captures matched exactly. The selection, code, Markdown file and learner bubble
captures had the same layout and text with different message timestamps. The four Vitest Markdown
captures matched pixel for pixel in light and dark themes. The focused Markdown and selection suites
passed 137 tests, including settled prose selection, clipboard Markdown, link confirmation and literal
markup escaping.

## Reproduce

The initial census used the base harness while that revision was unpublished. The raw census and timed results here use the corrected revision. Build each SPA with `npm run build --prefix app` and save a separate copy of each `app/build`. The driver reuses the harness seed, process sampler, visible-text open, scroll and switch steps. It waits for the full lesson before scrolling and samples the renderer ten seconds after switching out of it. [Corrected harness at `8838e497`](https://github.com/KinslyIV/Verstehen/tree/8838e497/experiments/desktop/bench)

From the repo root, set `PYTHONPATH` to the corrected revision's `experiments/desktop` directory and copy this directory's `qt-softgl.toml` into that harness's `variants/` directory. Set `LIGHT_DOM_SPA` to the saved build. Run one fresh app per measurement.

```sh
flock -w 900 /tmp/verstehen-heavy.lock timeout -k 10 150 \
  xvfb-run -a -s '-screen 0 1920x1080x24' backend/.venv/bin/python \
  experiments/desktop/results/pixal/2026-12-29-light-dom/probe.py /tmp/lesson-run
```

Set `LIGHT_DOM_PROFILE=1` for the node census. Set `LIGHT_DOM_FIND=1 LIGHT_DOM_STRIP_MATHML=1` to repeat the search probe and the in-page MathML removal after the timed phases.
