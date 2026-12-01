# Option letters, PyMuPDF, and PDF figure annotation

Three tasks from the [LH catch-up list](../roadmap.md#lh-catch-up), approved by the user on
2026-12-01. **Copy TeX** needs no work: display equations already have **Copy TeX**
(`app/src/lib/markdown/nodes.svelte`, tested in `app/src/routes/markdown.svelte.test.ts`); LH
`44bae34a` only repairs LH's own HTML-only KaTeX change, and `399d6a74` is LH's rich-code-blocks
plugin (deferred plugin API).

| Task | Branch (off `dev`) | LH commits |
|---|---|---|
| A. Single-select option letters | `option-letters` | `c3ff55ff`, `7fa9e1fc` |
| B. PyMuPDF replaces pypdfium2 | `pymupdf` | none (Verstehen-only) |
| C. PDF figure annotation | `pdf-figures`, stacked on `pymupdf` | `00316ab1`, `6123decd`, `f20aff1c`; runner `runner.ts:480-507` at `069a6a11` |

A runs in parallel with B. C starts once B is committed and opens its PR after B merges (or as a
PR stacked on B). Each branch gets its own PR into `dev`.

## A. Single-select option letters

**Behavior (LH `question-core.ts` `questionDisplayOptions`, `displayedOptionLetter`,
`optionLetterAt`; `answer-presentation.ts` `answeredOptionLetters`):**

- Letters `A`–`Z` label options in **display order** (after the quiz shuffle; ask questions are
  not shuffled). Only single-select `quiz`/`probe`/`ask_user_question` questions with 1–26
  options are lettered; multi-select, `explain`/`recall`, and text questions are not.
- `optionOrder`: displayed letter → **one-based position in the authored `options` array**. Built
  once when the dock reads the call; the shuffle seed and grading keys are unchanged.
- The answer saves `optionOrder` (only when lettered). The model's compact result adds
  `optionOrder`, and each selected answer adds its displayed `letter`.
- Pending dock: the letter sits inside the round mark (`text-[0.625rem] font-medium`), muted when
  unselected, on the filled primary mark when selected; the letter replaces the selected dot.
  Option rows and marks are vertically centered (LH `7fa9e1fc`).
- Answered cards: a letter column before the quiz check mark. Letters come from the saved
  `optionOrder`; an older answer without it is lettered only when it is not dismissed, its option
  indices are exactly `1..n` with `n ≤ 26`, and its call is single-select with the same option
  count. Never re-shuffle, never invent an `optionOrder` for the model.
- Side chat: open questions list `- A. label` (unlettered keep `1. label`); answered questions
  prefix `A. ` to each lettered option.
- Tool descriptions: `ask_user_question`, `quiz`, and `probe` append LH's
  `optionLetterDescription` sentence verbatim.
- LearnHarness import keeps `optionOrder` (today `DROPPED_ANSWER_KEYS` drops it).

**Files:** `app/src/lib/questions/question-core.ts`, `question-input.ts`, `question-dock.svelte`,
`answered-card.svelte`, `answer-presentation.ts` (and `question-preview.ts` if it draws the
stand-in); `backend/src/verstehen/teaching/questions/inputs.py` (`QuestionAnswer.option_order`,
`compact_answer_for_model`), the question tool descriptions (`teaching/questions/tools.py` or
`schemas.py`, wherever the LH strings live), `sidechat/lesson.py`, `lh_import/entries.py`.
No migration: `option_order` is optional in the stored `details`.

**Tests:** Vitest for lettering rules (single vs multi, explain, >26, shuffled mapping, historical
derivation, dismissed); pytest for the compact result (`optionOrder`, `letter`), old answers
without the field, side-chat markdown, and the import keeping `optionOrder`. Verify flows:
`question-probe-answer`, `question-ask`, `question-reload` (letters survive reload); attach the dock
and answered-card screenshots. Feature map: the question dock and answered card rows.

## B. PyMuPDF replaces pypdfium2

User decision (2026-12-01): one PDF library, PyMuPDF (AGPL, fits the repo), switched before C.
It costs roughly 20–30 MB of package size; PDF text output changes.

- Replace pypdfium2 everywhere: `jobs/workers/pdf_ops.py` (`open_pdf`, `pdf_info` with page
  image counts, `pdf_extract`, `pdf_search`, `pdf_render`), `graph/pdf_markdown.py` (`scan_page`
  per-character size, position, and rotation via `rawdict`; `convert_pdf`), `self_check.py`
  (create, reopen, and render a one-page PDF), `teaching/pdfium.py` (rename the lock to
  `PDF_LOCK`; MuPDF documents are not thread-safe either), `pyproject.toml` and `uv.lock`, the
  PyInstaller collection if PyMuPDF needs one, and `test_startup_imports.py` (PyMuPDF stays a
  function-level import).
- Keep every behavior: page specs, the six-page render cap, page accounting, notes-import headings,
  lists, page markers, and the page limit. Expected-text fixtures that change only because the
  extractor changed are updated, each named in the PR.
- Docs: drop "Planned: PyMuPDF" from [decisions](../decisions.md#background-jobs) and say PDF text
  comes from PyMuPDF; update the jobs and graph area docs and the roadmap known gap.

**Tests:** the existing PDF tests in `backend/tests/jobs/test_workers.py` and
`backend/tests/graph/test_extraction.py` pass on PyMuPDF; `test_self_check.py`. `make app`
builds and `verstehen --self-check` passes in the package.

## C. PDF figure annotation

**Behavior (LH `pdf-figure.ts`, `visual-maker.ts`, `jobs.ts`, `55-images.md` at `069a6a11`):**

- `visual` gains optional `pdf: {path, page}` (path: min length 1; page: integer ≥ 1), never
  together with `image`. Tool and field descriptions are LH's text.
- Dispatch (new calls only): both set → `Pass either image or pdf, not both.`; the path goes
  through File access; the file must be a regular, non-empty file ≤ 64 MiB; the PDF must open and
  the page must exist (`PDF <path> has N pages; page P does not exist`). Any failure fails the
  call; no job is created.
- Job start: read the file once (bounded, detect a file that changes during the read), recheck the
  page, render it with the long side ≈1600 px and at most 300 dpi. The page and every crop come
  from that one opened snapshot; the path is never reopened.
- The maker's system prompt adds LH's `PDF_INSTRUCTIONS` after the image instructions; its first
  message is the PDF brief heading and the page line, with the page image.
- `crop_page(x, y, width, height)` in page-image pixels: clamp to the page, require at least
  16×16 px, convert to page fractions (rounded to 4 decimals), re-render that region sharp from the
  PDF (long side ≈1600, ≤300 dpi), show it back with LH's crop message, and make it the picture to
  annotate. A successful crop discards the current SVG; in one reply only the last successful crop
  is shown, earlier ones get LH's "superseded" result. Errors return `ERROR: crop failed — …`.
- The figure fills the page → the maker may annotate the whole page; the figure is not on the
  page → no SVG, notes say so (a failed visual, as LH).
- `VisualImage` gains optional `page` and `crop` (page fractions); the card is unchanged.
- **Save only on success, photos included (user decision 2026-12-01, matches LH
  `runner.ts:499`):** photos, pages, and crops stay in memory during the job; the annotated
  picture is written to `<data dir>/images/` only when the result has an SVG and the job is still
  running. A failed or aborted visual job leaves no file. This closes the roadmap known gap.
- The teacher prompt `teaching/prompts/teacher/55-images.md` takes LH's PDF wording.

**Files:** `teaching/job_tools.py`, `jobs/contracts.py`, `jobs/runner.py`,
`jobs/workers/visual.py`, a new PDF figure module next to `pdf_ops.py`, `teaching/images.py`
(split loading from saving), `teaching/prompts/teacher/55-images.md`.

**Tests:** offline with a generated PDF and `FunctionModel`: dispatch refusals (both set, refused
path, not a PDF, missing page), crop then annotate, re-crop discards the SVG, two crops in one reply,
too-small crop, figure not on the page, the stored file is only the final crop, a failed or
aborted photo or PDF job leaves no file in `images/`. Verify flow `job-visual-pdf` (scripted
teacher → PDF visual → annotated card, zoom) plus `job-visual-annotate`. Feature map: the four
workers and job result cards rows.

## Decisions for the implementer

Anything the plan does not settle goes to the orchestrator, who decides and records it under
[waiting for your review](../decisions.md#waiting-for-your-review).
