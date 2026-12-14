# Desktop Markdown notes

Add Notes beside Files in the desktop session panel. Each session remembers its open paths
and active note locally. The Markdown files belong to the user and survive closing tabs and
deleting sessions. Opening the same path from another session edits the same file.

1. Extend the desktop picker and session API with native open and save dialogs, protected local
   Markdown access, relative image display and pasted or dropped image storage. Keep note access
   separate from tutor file grants. Persist tab state locally in the store, outside sync.
2. In the lesson layout and Files tree, add Notes and the Markdown context action **Edit in Notes**.
   Keep the reading view. Use Milkdown Crepe with source preservation, math, code, tables, lists,
   floating formatting and slash commands. Autosave without clobbering external edits or losing
   pending work on switches. Store portable image links.
3. Only **Extract** sends the saved text to the existing notes importer. Show success or failure.
   Follow LearnHarness 069a6a11 src/agent/subagents/extraction.ts importNotes for whole-file,
   cumulative extraction. No automatic extraction, image analysis or automatic attachments.
4. Test file isolation, conflicts, persistence and extraction offline. Verify creating, editing,
   reopening, switching sessions, Files context action, image rendering and explicit extraction
   with the fake model. Inspect screenshots and map the flows in docs/feature-map.md.
