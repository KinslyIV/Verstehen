# Terminal ligatures spike (code sessions, Task 1)

Throwaway; the page in `docs/spikes/terminal-ligatures/` is not shipped. Tested `@xterm/xterm` **6.0.0**,
`@xterm/addon-webgl` **0.19.0**, `font-ligatures` **1.4.1** (Fira Code 6.2 Regular TTF, 290 kB, not
committed), headless Chromium (Playwright 1.65, SwiftShader WebGL).

## Result: works with the WebGL renderer, without Node

`=>`, `!=`, `->`, `===`, `>=`, `<=`, `www`, `!==` render joined (arrows, slashed equals, triple
bar) with the joiner on, and as separate characters with it off. I looked at the screenshots
(`webgl-off` against `webgl-on`): off shows plain `=> != -> ===`, on shows the Fira Code glyphs.
Run it again with `node docs/spikes/terminal-ligatures/run.mjs <dir with node_modules> <font.ttf> <out dir>`;
the install needs `@xterm/xterm @xterm/addon-webgl font-ligatures esbuild playwright`.

## What the joiner needs

Parse the same font file the page uses in `@font-face`, then hand xterm the ranges:

```js
const font = loadBuffer(await (await fetch("/font.ttf")).arrayBuffer(), {
  cacheSize: 100000,
});
terminal.registerCharacterJoiner((text) =>
  font.findLigatureRanges(text).map(([a, b]) => [a, b]),
);
```

- `findLigatureRanges(text)` returns `[start, end)` index pairs into the line string, which is
  exactly what a joiner callback returns. No conversion; copy each pair (as `@xterm/addon-ligatures`
  does) so xterm cannot mutate the font's cache.
- Call `registerCharacterJoiner` after `terminal.open()` and `await document.fonts.load(...)` for the
  family first, so the WebGL atlas is measured with the real font.
- When the font or the Ligatures switch changes: `deregisterCharacterJoiner(id)` (or register a new
  one), then `terminal.refresh(0, terminal.rows - 1)`. Parsing is synchronous in `loadBuffer`.
- Ligatures off means no joiner. Under WebGL that is enough.

## Renderer limits

- **WebGL: needs the joiner** (above). Without it each cell is drawn alone, so nothing joins.
- **DOM renderer: needs no joiner, and cannot be switched off by omitting it.** The browser shapes
  the text itself, so `=>` joined even in the "off" run. Off needs CSS on the terminal element
  (`font-variant-ligatures: none`, checked: plain characters again). Only relevant if WebGL falls back to DOM.
- The joiner only sees one line at a time; ligatures never span wrapped lines.

## Numbers

|                                                       | Result                                                               |
| ----------------------------------------------------- | -------------------------------------------------------------------- |
| Parse (`loadBuffer`, Fira Code Regular, 290 kB)       | 92 ms WebGL page, 74 ms DOM page (single run, headless, software GL) |
| Bundle without `font-ligatures` (xterm + webgl + css) | 470 kB min, 123 kB gzip                                              |
| Bundle with `font-ligatures`                          | 647 kB min, 175 kB gzip                                              |
| Increase                                              | **+177 kB min, +51 kB gzip** (mostly `opentype.js`)                  |

Parse once per font and keep the `Font`; `findLigatureRanges` itself is cheap per line with the cache.

## Node-only dependencies and how they are avoided

`font-ligatures` is CommonJS. Its `load(name)` and `loadFile(path)` lazily `require('font-finder')`
and `util` (Node, filesystem), but `loadBuffer` uses only `opentype.js` and `lru-cache`. Importing
only `loadBuffer` and aliasing `font-finder` and `util` to an empty module in esbuild
(`stubNodeModules` in `run.mjs`) bundles cleanly for the browser. Vite was not run in this spike; expect it to need the same two
aliases (`resolve.alias`), to be confirmed in Task 8. Nothing else touched Node.

Note: `@xterm/addon-ligatures` 0.10.0 itself has a browser path, but it finds the font through
`queryLocalFonts()` (a permission prompt, Chromium only, unlikely in Qt WebEngine) and otherwise uses
a hard-coded list of ligature strings. That is why we serve the font file from the backend and use
`loadBuffer` ourselves.

## For Task 8

1. Backend serves the chosen font file (TTF/OTF; WOFF2 is not parsed by `opentype.js` 0.8, so serve
   what `fc-match` returns and reject WOFF2).
2. Page declares the `@font-face` from that URL, awaits `document.fonts.load`, fetches the same URL
   for `loadBuffer`.
3. Add `font-ligatures` as a dependency, import `loadBuffer` only, and check the build needs the two aliases.
4. Register or deregister the joiner on the Ligatures switch and on a font change, then refresh.
5. If the WebGL addon is lost (context loss) and xterm falls back to DOM, apply
   `font-variant-ligatures: none` while Ligatures is off.
