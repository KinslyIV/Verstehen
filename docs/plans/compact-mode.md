# Compact mode

Approved by the user on 2026-12-31. Frontend only, Verstehen-only (LearnHarness has neither an
auto-hiding bar nor an auto-hiding sidebar). It replaces the "Hide the top bar" setting from
[the slimmer top bar](top-bar-and-pdf-copy.md). Modeled on Zen's compact mode.

## Behavior

1. **One switch.** Settings → Appearance → **Compact mode** replaces **Hide the top bar**. Off by
   default, on this device, desktop tier with a fine pointer only (`topBar.compact` today). A device
   that already had the top bar hidden starts in compact mode.
2. **Both leave the layout.** The left sidebar and the top bars hide; the content takes the space.
3. **Each edge opens its own side.** The left edge slides in only the sidebar, the top edge only the
   top bars. Neither reveals the other. Same delays as the top bar (150 ms in, 250 ms out).
4. **Nothing resizes** on reveal or hide: the sidebar floats over the content, so terminals get no
   resize. Turning the mode on or off resizes them once.
5. **The sidebar stays open** while the pointer is on it, a menu or dialog it opened is open, a field
   in it is being edited (search, rename, new folder), a drag in it is running, or keyboard focus is
   in it. It hides afterwards. Focus left by a mouse click does not hold it.
6. **The edge never swallows input** and never reveals while a button is held, with the same frame
   handling as the top edge (an inline demo or plugin view that starts at the left edge).
7. **Keyboard.** `Ctrl+B` shows or hides the floating sidebar; opened this way it stays until
   `Ctrl+B` again, a click outside, `Escape`, or the pointer entering and leaving it.
   `Ctrl+Shift+F` reveals it with the search field focused. Tab reaches its controls while hidden and
   reveals it (an open question takes `Tab` first, as in LearnHarness). The sidebar buttons in the bar and in the sidebar do the same as `Ctrl+B`.
8. **`Ctrl+B` belongs to bold in Notes**, in and out of compact mode: it never toggles the sidebar
   while a rich-text editor has focus, nor in a terminal, which needs it for Neovim and tmux.
9. **Pin.** The pin in the top bar shows only in compact mode. It turns the mode off, bringing back
   the top bar and the sidebar, open or closed as it was before (`sidebar_state` is untouched by
   compact mode). With compact mode off, in Settings or from the pin, no pin shows.
10. Phones and tablets keep their drawer and tall bar.

## Checks

- Vitest for each rule above. The `compact-mode` flow (renamed from `top-bar`) covers both sides: hidden, sidebar revealed alone,
  top bar revealed alone, unchanged terminal size, pin and Settings. `Ctrl+B` bolds in Notes with the
  sidebar unchanged.
- Docs: `frontend-shell.md`, `decisions.md`, feature map, `status.md`.
