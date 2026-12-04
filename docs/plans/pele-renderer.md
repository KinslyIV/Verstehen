# Switch Markdown diagram rendering to Pele

Replace the Mermaid.js package with Pele 1.13.0 in the assistant Markdown renderer. The existing
Mermaid source, streaming updates, copy and expand controls, and error recovery carry over.
Pele draws a different layout. Saved lessons need no migration. The teaching plan is a
separate SVG view fed by the existing `plan_init` format.

- Replace the dependency in `app/package.json` and update its lockfile and Vitest prebundling.
- Keep the lazy render entry point in `mermaid-render.ts`. Cache SVG by source, give each SVG
  unique fragment IDs, and check cancellation before rendering. Disable links and images in
  diagrams, and theme the SVG in `mermaid-block.svelte` through CSS.
- LearnHarness uses Mermaid.js in `components/mermaid-render.ts`. Record the renderer
  difference in [decisions](../decisions.md) and update the
  [frontend architecture](../architecture/frontend-shell.md) and [feature map](../feature-map.md).
- Exercise existing Mermaid source, caching, aborted renders, theme changes, and error recovery
  in `markdown.svelte.test.ts`. Run the `markdown-rendering` flow to check the SVG and expand
  controls in a real lesson thread.
