# Slimmer top bar, auto-hide, and PDF area copy

> The hide setting is replaced by [compact mode](compact-mode.md), which hides the sidebar too; the
> rest of this plan stands.

Approved by the user on 2026-12-30. One PR, frontend only. LearnHarness has neither an auto-hiding
bar nor an in-app PDF viewer, so both are Verstehen-only.

## Overview

- **Slimmer bar:** 36 px instead of 48 px on desktop, in the main area and the right panel together.
  Phones and tablets keep 48 px plus the safe area.
- **Auto-hide (off by default):** the bar leaves the layout and slides over the content when the
  pointer reaches the top edge. All desktop sessions and views in the lesson layout.
- **PDF Copy:** the area selection's action bar can copy the picture.

## Top bar behavior

1. A pin button in the bar and a switch in Settings change the same device-local choice.
2. While hidden, the content takes the full height. Revealing the bar never resizes the content, so
   terminals get no resize. Both halves reveal and hide together.
3. A thin strip at the top edge reveals it after a short delay; leaving the bar hides it.
4. It stays open while focus is inside it, one of its menus is open, or a session is being renamed.
   Keyboard focus moving into the bar reveals it.
5. Reconnecting, plugin and other notices stay in the layout and visible while the bar is hidden.
6. Turning auto-hide off puts the bar back in the layout. Terminals resize once then.

## PDF copy behavior

1. **Copy** puts the crop on the clipboard as a PNG image, from the same render as Ask. No text.
2. The rectangle stays and the button confirms the copy. A failure shows its reason in the bar.
3. It works with a text-only model. **Select area** therefore no longer depends on Drawing Pad in
   Code sessions and syllabus pages.
4. The clipboard write must start within the click, because rendering the crop takes time.
5. Where the browser offers no image clipboard (a plain HTTP remote client), Copy is hidden.

## Tests

- Vitest: reveal, delay, hide, held open by focus, menus and rename; the saved choice; Copy success,
  failure and missing clipboard; Select area in a Code session without Drawing Pad.
- Verify flows: the bar pinned, hidden and revealed in a lesson and a Code session, with unchanged
  terminal dimensions; Copy in `pdf-area-selection`.
- By hand in the installed app: pasting a copied area into another program, which Chromium flows
  cannot prove for QtWebEngine.

## Docs

`docs/status.md`, `docs/architecture/frontend-shell.md`, the feature map, and `docs/decisions.md`:
add the auto-hiding bar, and replace the entry that ties Select area to Drawing Pad.
