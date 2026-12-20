# Usability refresh

Make the session tree easier to scan, make the scope of model changes clear, and let learners
organize Markdown notes without leaving the editor. Start with the sidebar and scrollbars, then
the picker, then Notes and Files. Keep the lesson, practice and graph behavior from LearnHarness
069a6a11. See [providers](../learnharness/providers.md), [teaching](../learnharness/teaching-flow.md)
and [the graph](../learnharness/knowledge-graph.md). The desktop file explorer and Notes editor
are Verstehen features. These changes do not change sync or grant the tutor additional access.

## Visual choices across the three stages

| Choice | Design | Where it applies |
|---|---|---|
| 1A | Soft corners | Use consistent softly rounded actions and chips, including Pick nodes, graph actions and model selection. Keep round radios and square checkboxes. |
| 2A | Subtle color | Pair restrained red and green feedback with icons and explicit labels for the learner’s selection and correct answer. Keep missed correct answers readable and ungraded selections neutral. |
| 3A | Neutral slider | Show the confidence percentage beside the slider and label it “Your confidence” after submission. |
| 4 | Floating dock | Remove the gradient, full-width divider and opaque backdrop cover so the composer, question and practice cards float directly over the chat transcript. |
| 5A | Outlined options | Give each answer a visible border and distinguish the selection with a neutral fill and selection marker before grading. |
| 6B | Inset panel | Present the existing explanation in a subtly shaded, collapsible panel labelled “Explanation” with a chevron. Preserve when it can be revealed. |
| 7A | Model visible | Keep the model selector beside Submit on small screens. Allow room for the confidence control and thinking field by hiding desktop shortcut hints on touch screens. |
| 8A | Compact labels | Use small uppercase labels, a prominent question and quieter supporting text. |
| 9A | One strong action | Emphasize Submit or Save. Keep secondary actions quiet. |
| A + C | Neutral Cancel | Keep Cancel neutral when closing a dialog. Use red for Stop, Discard and Delete. |

Apply these choices in the shared controls, `session-thread.svelte`, `question-dock.svelte`,
`dock-footer.svelte`, `answered-card.svelte` and confidence controls. Preserve the confidence
stops, default, grading, reveal rules and keyboard controls from
[question tools](../learnharness/question-tools.md).

Test wrong answers at high confidence, correct answers at low confidence, partial multi-select,
unknown and ungraded answers. Check the last line at scroll end, scrolling back, resizing and
jumping to latest with the composer, questions and practice. Check touch and keyboard access.
Verify with question-probe-answer, question-layout-columns, question-layout-phone,
question-layout-reading-position, question-dock-height and practice-session. Inspect both
themes and update the feature map.

## 1. Sidebar and scrolling

- In the lesson layout replace the four creation buttons with a split **New session** control.
  The main click opens the empty Chat form. The arrow shows Teaching, Practice, Chat and Code.
  Keep Code desktop-only. Keep the mode switch in the form and existing explicit links.
  Group Knowledge graph and Station Practice directly below, with compact rows and active states.
- In `sidebar-folder-row.svelte` use **New session here** with a submenu of the same labelled
  icons. Keep the folder target. Preserve long press, keyboard access and existing folder actions.
- In `session-list.svelte` and `session-list-model.ts`, replace the permanent filter strip with
  a filter in search. Show any selected types as removable chips. Match any selected type,
  or all when empty. Preserve saved single filters. Clear a conflicting selection after successful
  creation, never on opening the form, cancellation or failure. Keep search text independent.
- Use one line per session with an icon, title, relative time and a menu available on hover or
  keyboard focus. Preserve access to the full title, touch actions, drag, rename and right-click.
  Add nesting guides. Check long titles and timestamps at narrow widths.
- In `layout.css` use subtle always-visible scrollbars on overflowing surfaces, targeting 6px
  with transparent tracks, rounded thumbs and stronger hover contrast. Preserve touch, keyboard
  scrolling, usable drag targets and system accessibility settings.
- Test saved filters, combinations, remote availability and successful creation. Update the
  feature map and verify shell-layout, sidebar-folders, mobile-lesson-turn, chat-session,
  code-session and code-terminal-settings, including a long scrollable session list.

## 2. Model selection

- In `model-controls.svelte`, `model-menu.svelte` and `settings-models.svelte` use a searchable
  list grouped by account. Indicate the selected model and use buttons for supported thinking
  levels. Hide the control when unavailable. Preserve keyboard shortcuts and account restrictions.
- Keep Main, Cheap and Vision in the composer. Label scope. Main changes the current session or
  draft, with **Use for new sessions** to save an eligible default. Cheap and Vision save globally.
  Settings saves all three immediately, including thinking level, without a second confirmation.
  Show failed saves and keep the last saved value. Preserve vision capability filtering.
- Test search across accounts, duplicate model names, scope, errors and thinking levels. Cover
  Settings and the composer in the feature map and settings and shell-layout flows.

## 3. Notes and Files

- In `note-editor.svelte` show only the rendered result for valid saved preview blocks including
  Mermaid and display math. Expose Edit on hover, focus and touch. Show live source and preview
  while editing. Collapse on leaving the block if valid. Keep new, invalid and ordinary code
  blocks editable. Preserve source, undo, autosave and the math picker.
- Share folder browsing and inline **New folder** and **New note** at any depth between
  `file-tree.svelte` and a collapsible tree in `notes-panel.svelte`. Notes shows directories and
  Markdown only, including attached roots and the personal collection. Reflect changes in both
  views. Keep personal notes separate from session attachments.
- Add a local **Settings → Notes** location with Open folder, Move existing notes and Use existing
  folder. Default to the notes subdirectory of the configured app data directory. Switching leaves
  the previous collection intact. Moving includes every file and subfolder. Show both paths and
  warn about unrelated files, removal of the original folder and links that may break. Update
  open note paths across sessions. Protect unsaved edits and avoid overwrites.
  Check destination safety and recover from failed moves before removing any originals.
- Extend the desktop picker, session notes API, notes service and local store. Keep file operations
  within authorized directories and preserve protected paths. Test with temporary roots, including
  collisions, links, cancellation, move failures, open tabs, image links and restart.
- Cover editing, browsing, creation, switching and moving in the feature map and notes-edit-extract,
  session-files-attach-view, folder-files-attach and settings flows. Inspect light and dark screenshots.
  Update the frontend shell, session, store and provider docs as the corresponding changes land.
