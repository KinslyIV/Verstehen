# Code terminal keepalive

Keep each opened Code pane's xterm and WebSocket alive when the learner switches tabs or sessions.
The pane reattaches the existing terminal on return, with its current output and input state.
First attach and reconnect keep the existing scrollback replay and sizing protocol.

- A live-xterm module in `app/src/lib/code/` owns the terminal, addons, socket, replay and reconnect.
  `terminal-pane.svelte` attaches and detaches its view. The terminal sends a resize only when
  dimensions change for its socket. WebGL is active only during attachment, with DOM fallback.
- `live-terminals.svelte.ts` handles exits and disposal on layout removal, terminal replacement
  and session deletion. A clean exit closes the pane and reconciles the layout. Other exits mark
  the pane. Viewing a sixth session evicts the least recently viewed unmounted session's xterms.
- Theme, colors, fonts and ligatures update hidden terminals. Settings → Terminal adds
  **Screen reader support**, off by default, stored as `terminal.screen_reader` in the typed local
  settings and generated API types. The Chat agent's proposals stay as they are.
- Cover reuse, disposal, hidden exits, eviction, screen reader updates and attached-only WebGL
  with Vitest, and screen reader defaults and persistence with pytest. Extend `code-session` and
  `code-terminal-settings` verification and their feature map entries. Measure full-scrollback
  return latency on the original and updated builds using a temporary local flow.
- Update the terminal architecture and status docs. Code sessions have no LearnHarness equivalent.
