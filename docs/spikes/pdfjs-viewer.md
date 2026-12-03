# PDF.js viewer spike (session files, Task 1)

Throwaway; nothing is shipped. Tested `pdfjs-dist` **6.5.438** (latest at test time), Vite 8.4.1, a copy of
`app/` (SvelteKit + `adapter-static`, unchanged config), headless Chromium via Playwright, and offscreen
PySide6 **6.12.0** QtWebEngine (Chromium **140.0.7339.225**). The test pages were served from `127.0.0.1`
with the exact `DESKTOP_CSP` from `backend/src/verstehen/app.py` plus `X-Content-Type-Options: nosniff`,
and Playwright aborted every non-loopback request.

## Result: works under unchanged `DESKTOP_CSP`, but use the legacy build

- **Playwright Chromium, modern build:** pass. Zero console messages, zero page errors, zero
  `securitypolicyviolation` events, zero blocked external requests.
- **QtWebEngine 140, modern build:** **fails.** `page.render()` throws
  `this[#n].getOrInsertComputed is not a function` (`Map.prototype.getOrInsertComputed` is newer than
  Chromium 140). `getDocument`, `getOutline` and `getTextContent` still work; only canvas rendering breaks.
- **QtWebEngine 140, legacy build** (`pdfjs-dist/legacy/build/pdf.min.mjs` +
  `legacy/build/pdf.worker.min.mjs`, polyfilled): pass. Both pages render, text layer, selection,
  outline and search all work. The app must import from `pdfjs-dist/legacy/...`.
- **Offscreen QtWebEngine needs `view.show()`.** Without it `requestAnimationFrame` is suspended and
  `page.render()` never resolves (no error). Not an issue in the real window; matters for any
  Qt-side test harness.

## Test PDF

Made with PyMuPDF: 2 pages, DejaVu Sans embedded for the Unicode line (Greek `αβγδ λ`, `Σ ∫ ∞ ≤ ≥ ∂ √ ∀ ∃ ∈ ℝ ∇ ∑`),
Helvetica (non-embedded) body line, outline `Intro > Euler`, `Optimisation`. A second PDF used the
non-embedded base-14 fonts plus `china-s`/`japan` CJK fonts to force standard-font and CMap loads.

## What was checked

| Check | Result |
| --- | --- |
| Worker: `new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url).href` as `GlobalWorkerOptions.workerSrc` | Vite and SvelteKit emit it as a same-origin hashed asset; loads under `default-src 'self'` (no `worker-src`, no `blob:`). No config needed. |
| Canvas per page (`page.render`, devicePixelRatio transform) | Page 1 and 2 render; Unicode/math glyphs visible, text layer aligned with the canvas in the screenshot. |
| `TextLayer` (`streamTextContent`, `pdf_viewer.css`, `--total-scale-factor` on the container) | Spans line up with the canvas. |
| Selection: programmatic `Range` over a span and a real mouse drag | Both return the full line, math/Unicode intact. |
| `range.getClientRects()` | `{left:124, top:144, width:680, height:18}` for an 892x1263 page at scale 1.5: usable anchor for a floating toolbar. |
| `getOutline()` | `Intro > Euler`, `Optimisation` with destinations. |
| Search: `getTextContent()` per page, substring match | `needle` -> pages 1,2; `αβγδ` -> 1; `λ-calculus` -> 2; `zzz` -> none. |
| CMaps (`cMapUrl`, `cMapPacked: true`) | Requested and loaded (`UniGB-UTF16-H.bcmap`, `Adobe-GB1-UCS2.bcmap`, `UniJIS-UTF16-H.bcmap`, `Adobe-Japan1-UCS2.bcmap`) from the same origin; CJK renders. |
| Standard fonts (`standardFontDataUrl`) | `FoxitSymbol.pfb` requested and loaded; base-14 text renders. |
| `eval` | None needed. `isEvalSupported` is not used by the code paths exercised, and no `unsafe-eval` violation occurred. |

## `DESKTOP_CSP`: no change needed, one caveat

No change for text, fonts, CMaps, canvas, worker or the text layer. **WebAssembly is blocked:**
`WebAssembly.compile()` of `openjpeg.wasm`, `jbig2.wasm`, `qcms_bg.wasm` and `quickjs-eval.wasm`
fails under the current `script-src` (no `'wasm-unsafe-eval'`). PDF.js catches that and falls back to
JS (`openjpeg_nowasm_fallback.js`, `jbig2_nowasm_fallback.js`, loaded from `wasmUrl`, which is
same-origin and allowed). I confirmed the fallback file imports under the CSP and read the fallback path in
`pdf.worker.mjs`; I could not build a JPX or JBIG2 test image here (no encoder), so the fallback was
not exercised end to end. Decision for the plan: ship `wasm/` (the `*_nowasm_fallback.js` files are what is
used) and leave the CSP alone, or add `'wasm-unsafe-eval'` to `script-src` for faster JPX/JBIG2 decode.

## Vite / SvelteKit

`app/vite.config.ts` needs no change. In the `app/` copy, a route importing `pdfjs-dist` and
`pdf.worker.min.mjs?url` built cleanly with `adapter-static`; the worker came out at
`build/_app/immutable/assets/pdf.worker.min.<hash>.mjs` and the viewer chunk is split into its own node
chunk. `cmaps/`, `standard_fonts/`, `wasm/`, `iccs/` are not emitted by Vite; copying them into
`app/static/pdfjs/` puts them verbatim in `build/pdfjs/` (what I tested, with
`cMapUrl: '/pdfjs/cmaps/'` etc.), which PyInstaller already bundles with the SPA. Use absolute URLs from the
SPA root. `pdf_viewer.css` is 177 kB because it carries the full viewer UI; the text layer needs only a
small part of it.

## Sizes (modern build; legacy in brackets)

| Asset | Raw | Gzip |
| --- | --- | --- |
| Viewer chunk (`pdf.min` + `TextLayer`) | 444 kB [504 kB] | 132 kB [155 kB] |
| `pdf.worker.min.mjs` | 1.27 MB [1.33 MB] | 379 kB |
| `cmaps/` (169 files) | 1.17 MB | |
| `standard_fonts/` (16 files) | 0.80 MB | |
| `iccs/` | 15 kB | |
| `wasm/` (4 `.wasm` + 2 fallback `.js` + `quickjs-eval`) | 1.4 MB (fallbacks 471 kB) | |
| `pdf_viewer.css` | 177 kB | 22 kB |

Total static assets about 3.9 MB; if the CSP stays as is, `*.wasm` and `quickjs-eval.*` (scripting is
off) can be left out, saving about 0.9 MB.

## For the plan

1. Import from `pdfjs-dist/legacy/build/pdf.min.mjs` and `legacy/build/pdf.worker.min.mjs`.
2. Copy `cmaps`, `standard_fonts`, `iccs` and the wasm fallbacks into `app/static/pdfjs/`; pass
   `cMapUrl`, `cMapPacked: true`, `standardFontDataUrl`, `iccUrl`, `wasmUrl`.
3. No `DESKTOP_CSP` change required; `'wasm-unsafe-eval'` is optional.
4. Any QtWebEngine-driven test must show the view before rendering.
5. `getClientRects()` of a `Range` is the anchor for the selection toolbar.
