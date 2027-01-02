# Testing demos before showing them

Approved by the user on 2026-12-31. Coding agents and the lesson demo worker see a screenshot of
their demo, and coding agents can probe it. Extraction does not change.

## Overview

```
coding agent -> test_demo -> runs it -> errors + probe result + screenshot -> fixes it
             -> show_demo -> final check -> Demos tab
```

The learner sees nothing new in the app: no UI, route or migration changes.

## Runner (`jobs/workers/headless.py`, `desktop/demo_runner.py`, `local/`)

1. `DemoRunner` gains `screenshot: bool = False`. `DemoRunResult` gains an optional PNG that survives
   the window channel (base64 in JSON). `show_demo`'s check and the deferred checks never ask for one.
2. A sandboxed demo can be probed. The probe runs inside the sandboxed frame; the frame's
   `sandbox` attribute and `DEMO_FRAME_POLICY` stay exactly as they are.
   - Playwright: evaluate in the child frame (proved to work under the policy).
   - Qt: `page.mainFrame().children()[0].runJavaScript`. `eval` is refused there, so the probe's
     source goes into the script directly. A syntax error must be reported as `probe failed: …`
     promptly, not after the 30 s timeout. A probe that is one expression, a function or an async
     function works the same in both engines. Top-level lesson probes keep today's behaviour.
3. The screenshot is taken after the probe, even when there are errors, if the page loaded. It is
   1280 px wide and as tall as the demo, from 720 up to 1600 px, so content below the fold shows.
   The result says when a taller demo was cut. A failed screenshot never fails the check.
4. One fixture table still drives both runners: add sandboxed probes (value, async slider move,
   throwing, syntax error) and screenshots (PNG, size, a pixel that the probe changed, tall, cut).

## `test_demo` (`teaching/chat/demo_tool.py`, `session/code_demos.py`)

1. Offered wherever `show_demo` is. Arguments: `title`, `html` or `before` + `after`, `probe`, `cwd`.
   With none of the document arguments it runs the newest copy again, for another probe.
2. Returns text (passed, or the failure lists; the probe result) and the screenshot as an MCP image.
   The probe result in the text is cut at 4,000 characters.
3. It creates no Code session, saves no demo, and publishes nothing. The tested draft is kept in
   memory by the service, per embedded session or external project and title, at most 50, oldest
   dropped first. Edits start from the tested draft, else the saved demo's newest copy.
4. `show_demo` accepts a title alone when a tested draft exists, applies `before`/`after` to the tested
   draft when there is one, and still runs its own check. A saved `show_demo` drops the tested draft.
   A lost draft (the backend restarted) is a refusal that asks for the complete `html`.
5. No engine: it says the demo could not be tested because no Verstehen window is open (the draft
   is kept), and never claims a pass.
6. The bridge's 60 s request timeout (`agent_client.py`) must exceed the longest test.
7. `mcp_tool_function` passes text and images; the other tools still answer plain text.
8. `code/10-tools.md` and both tool descriptions: test first, look at the screenshot, use a probe to
   work the controls, then `show_demo` with the title alone.

## Lesson demo worker (`jobs/workers/demo.py`)

`run_demo` also returns the screenshot when the model's profile accepts images, and the instructions
then say to look at it before finishing. Otherwise its text and behaviour stay as today. LearnHarness's
worker gets text only: record the difference in decisions.

## Tests and docs

Scoped tests only (`jobs`, `terminal`, `shell`); no verify flows (user, 2026-12-31). Update terminal.md
(including its tool count, which leaves out `show_demo`), jobs.md, the feature map, status, decisions.
