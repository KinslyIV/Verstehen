# Mobile layout follow-up

Keep quiz feedback readable, submission reachable, and graph and practice actions clear on
touch screens. This changes presentation only. Grading, question state, graph data and saved
drafts keep their existing behavior. No storage changes or migration.

- Teaching — let the result tag share space with long options in `answered-card.svelte`
  without squeezing the answer. In `question-dock.svelte`, keep submission reachable at a
  keyboard-reduced height while keeping the whole question readable by scrolling.
  Preserve [question behavior](../learnharness/question-tools.md#ui-presentation).
- Session and practice — keep the jump-to-latest control clear of the practice recap actions
  in the session thread. Preserve scroll position and access to the latest message.
- Graph — fit selection, clearing and both session launch actions in `graph-page.svelte`.
  Fit the counts and search in `chain-table.svelte` and enlarge touch controls in the source
  rows. Preserve [graph selection and navigation](../learnharness/knowledge-graph.md#graph-ui).
- Verification — cover phone widths of 320, 360 and 390 CSS pixels, a 360 × 420 viewport,
  and tablet portrait and landscape with touch input. Check actual bounds and hit targets,
  inspect screenshots, and record the affected question, practice and graph flows in the
  [feature map](../feature-map.md). Keep desktop controls usable.
- Tablet follow-up — the drawer trigger disappears at 768–1279 px when the desktop sidebar
  preference is open. In the lesson layout, expose the drawer and its close control regardless
  of that preference. Check both saved states and confirm that lesson and Side chat drafts
  survive rotation between 800 × 1280 and 1280 × 800.
