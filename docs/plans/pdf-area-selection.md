# PDF area selection

Drag a rectangle on a PDF page and use that picture in a question. LearnHarness has no in-app PDF
viewer, so this is Verstehen-only. Requested by the user on 2026-12-27.

## Overview

- **New:** a **Select area** toggle in the PDF toolbar, a rectangle over the page, and a small action
  bar: **Ask**, **Side chat**, **Send to Drawing Pad**.
- **Reused:** composer, dock and Side chat image attachments (`attachToActiveInput`,
  `attachToSideChat`), page citations (`FileReference`), the Side chat source line (`sideQuote`), and
  `SendToPadButton`.
- **Unchanged:** the backend, stored data, sync, text selection, and **Ask p. N**.

## Behavior

1. **Select area** shows as pressed while on. Text selection is off then; wheel scrolling still works.
   Mouse, pen and touch can draw (`touch-action: none` on the drawing surface).
2. One rectangle, within the page where the drag began (clamped to its edges). A new drag replaces
   it; a tiny drag (a click) clears it.
3. The rectangle is stored relative to the page, so it stays on the same content after zoom, panel
   resize, scroll, and page unload/reload. The action bar stays inside the viewer's visible area.
4. Esc clears the rectangle first, then leaves the mode; it must not also trigger outer Esc actions.
   Turning the toggle off clears the rectangle.
5. The crop is rendered again from the PDF page, not copied from the screen canvas: longest side about
   1600 px, at most 300 dpi, PNG, white background, original colors even with Invert on, correct on
   rotated pages.
6. **Ask** attaches the crop to the open question or problem dock, else the composer, and adds the
   citation `{path, name, page, quote: null}`. Nothing is sent. Attach first: when the image is
   refused, add no citation, keep the rectangle, and show the reason.
7. **Side chat** opens the current segment's thread with the crop attached and the source line
   `[name · p. N]` as its pending quote, with the same refusal rule (the reason must be visible).
8. Ask and Side chat are disabled, with the reason, when the model that would receive the picture does
   not accept images (`composerAcceptsImages`, `acceptsImages`), and for the reasons text selection
   already has (5 quotes; no side segment yet).
9. **Send to Drawing Pad** appears only while the pad is available, and works with a text-only model.
   The rectangle stays, so the feedback can be read and another action chosen.
10. After a successful Ask or Side chat the rectangle clears and the mode ends.
11. Code sessions and syllabus pages have no Ask or Side chat, so the toggle appears there only while
    Drawing Pad is available, with only that action.
12. A failed crop render shows an error in the bar; the rectangle stays.

## Structure

- `app/src/lib/files/pdf-area.ts`: pure geometry (normalize, clamp, minimum size, crop scale) and the
  crop render.
- `app/src/lib/files/pdf-area-actions.svelte`: the action bar.
- `pdf-viewer.svelte`: the toggle and the drawing surface. `renderPage` calls
  `element.replaceChildren` on the page element, so the overlay must be a sibling in a wrapper, never
  a child. Extract the drawing surface into its own component if the viewer would grow much.
- `files-panel.svelte` and `(lesson)/+layout.svelte`: the callbacks, next to `onask`/`onsidechat`.
- `message-image.svelte` has a private `readDataUrl`: share it rather than copy it.

## Tests

- Vitest (browser): geometry; crop pixels and size (including a rotated page, invert, low zoom); drag,
  Esc order, zoom keeps the content; disabled reasons; refusal keeps the rectangle; pad item.
- Controller or layout tests for Ask to composer, Ask to an open dock, Side chat, and refusal.
- Verify flow `app/verify/session/pdf-area-selection.flow.ts`: draw an area; Ask shows a thumbnail and
  a citation and sends; Side chat shows a thumbnail; the pad receives the picture. Screenshots of the
  selection with its bar, the composer, Side chat, and a narrow panel.

## Docs

Feature map entry, `docs/status.md`, `docs/architecture/frontend-shell.md`, and
`docs/architecture/sidechat.md` where it mentions snipping. In `docs/decisions.md`: replace the
deferred "visual PDF snipping" entries with the built difference from LearnHarness, and list the
defaults in items 2, 7, 8 and 11 under *Waiting for your review*. In-chat snipping of tutor messages
(LH's Cite) stays unbuilt.
