# Workspace UX

Make a session easier to start, find and work in. The sidebar owns navigation, the centre owns
the current task, and the panel owns reference material and side work. Keep the lesson, graph,
file access, save, sync and model contracts intact. No migration. The user delegated the design
and requested one PR with scoped UI verification.

## Research and design tests

- [Linear's interface refresh](https://linear.app/now/behind-the-latest-design-refresh) and
  [redesign process](https://linear.app/now/how-we-redesigned-the-linear-ui) separate location
  from local actions. Check a populated sidebar beside an active task. Muted text still needs
  contrast. Change semantic surfaces together in both themes and reserve strong fills for
  decisions.
- [Obsidian's explorer](https://obsidian.md/help/plugins/file-explorer) distinguishes creating
  in a chosen folder from default creation. Keep the object visible, put its commands on it,
  and give keyboard and touch users a way to discover the context menu.
- [Zotero's redesign](https://www.zotero.org/blog/zotero-7/) keeps identity visible while
  details collapse. At narrow widths preserve the document, active tab and save state. Check
  many tabs, a deep path and a very short filename as well as a long one.
- [Xournal++'s manual](https://github.com/xournalpp/xournalpp/wiki/User-Manual) distinguishes
  frequent document tools from file operations. Keep page navigation, search and zoom together
  in the reader, scoped to the open PDF.
- [T3 Code's sidebar](https://github.com/pingdotgg/t3code/blob/main/docs/user/thread-sidebar.md)
  separates priority from recency. A learner can pin ongoing work without moving it out of its
  course folder. Avoid automatic archiving or expiring lessons.
- [ChatGPT's archive](https://help.openai.com/en/articles/8809935-how-to-delete-and-archive-chats-in-chatgpt)
  keeps conversations searchable when they leave the main list. For Verstehen, keep Archived
  in the sidebar itself, automatically show matching archived results, and make Restore a
  session action. This only changes the sidebar on the current device.
- [GNOME header bars](https://developer.gnome.org/hig/patterns/containers/header-bars.html)
  favour few predictable actions. [WAI menu buttons](https://www.w3.org/WAI/ARIA/apg/patterns/menu-button/)
  need keyboard entry, focus and a clear open state. [WCAG 2.2](https://www.w3.org/TR/WCAG22/)
  gives a 24 CSS pixel minimum target with exceptions. Aim for 28–36 for frequent desktop
  controls and larger touch targets. Check focus, long labels and zoom separately from colour.

## Walkthrough and intervention

| Task | Friction and consequence | Change or constraint |
|---|---|---|
| Start a session | The selected mode, its explanation and the first input are scattered across the screen. Teach alone has no icon. An empty tools pane can steal a quarter of the space. | Group the mode, prompt, graph context and composer. Keep drafts on mode change. Show session tools once there is a session. |
| Resume, search, organise | Activity order buries recurring sessions. A nearly invisible filter change or hidden folder menu leaves users guessing. | Pin shortcuts locally, archive finished work, keep search results unique, expose reset and menu actions, separate deletion. Keep folder inheritance, folder tools and drag semantics. |
| Read and answer | Uppercase metadata, high contrast boxes and a green navigation button compete with actual feedback. Tiny inline targets make secondary actions difficult. | Make the question and next action lead. Keep answer, confidence, reveal, fold, dismiss, retry, revert, keyboard and sibling behaviour. Distinguish outcomes by label and icon too. |
| Consult another tool | Opening Files takes two clicks. An unused Activity tab and offscreen labels cost space. Nothing yet gives no recovery path. | One-step entry where space allows, adaptive labeled or icon tabs, actionable empty states and a clearer resizer. Preserve panel preferences. |
| Find and manage files | Up to four hidden actions reserve space in a 144px tree. Detach sits beside creation. Empty state repeats controls. | One row menu with named commands, distinct attachment actions and no removal from inherited rows. Keep missing-file information and copy feedback. |
| Read a PDF, switch documents | Several rows of tiny peer controls, arbitrary wrapping and two nested sidebars can squeeze the document out. | Group page, zoom, search and contextual actions. Use the full width in narrow panels. Keep the active tab visible and reading position intact. |
| Write notes | Folder management competes with writing. New and Open repeat on an empty editor. A narrow toolbar can hide save state. | Share browsing and tab conventions, keep save/conflict feedback and editing actions near the editor. Preserve AI preview, extraction, symbols and autosave. |
| Ask on the side or inspect work | Sharing is explained only on hover. The background work list can be blank. | Explain delivery at the point of use, identify empty states and separate stop targets from inspection. |
| Change settings | A flat list of unrelated sections, low contrast switches and weak theme selection make orientation hard. | Group destinations, distinguish selection without colour alone and preserve direct links, dialog return and immediate saves. |
| Plan, graph, syllabus, stations | Spatial relationships and status already carry meaning. Small controls and repeated heavy emphasis make them harder to scan. | Retain pan, zoom, navigation, coverage and practice rules. Use shared control sizing and surfaces. Keep state colours meaningful. |
| Code, setup, plugins, sync | Destructive actions, platform restrictions and connection states have consequences beyond the current view. | Keep permissions, confirmations, local-only tools and connection flows. Apply the same navigation and control conventions. |

## Implementation and evidence

Work in the lesson layout, shared controls and theme, session list and new session, Files and
Notes trees, tabs and PDF toolbar, and the interaction components above. Compare with LearnHarness
`069a6a11` in `components/sidebar.tsx`, `composer.tsx` and `question-dock.tsx`. File and note
workspaces are Verstehen features. Record exceptions in decisions. Use component tests for
selection and persistence, and feature-map flows for representative session, sidebar, Files,
Notes, teaching, practice, settings and narrow-window tasks. Inspect dark and light screenshots.
