# Folder files

## Overview

**What changes.** A sidebar folder can have attached folders and files, like a session. Every
Teaching, Practice, or Chat session placed in that folder, or in any folder below it, can read
them: the tutor's file tools and job workers, the turn instructions, and the session's Files panel.
Nothing is copied: a session reads its folder chain's attachments live, so moving a session into or
out of a folder changes what it sees at once. LearnHarness has no session or folder files; this is
Verstehen-only, like [session files](../architecture/session.md).

**Structure afterwards.**

```
folder_files (new, laptop-only)      session_files (existing, laptop-only)
        │  folder_id                         │  session_id
        └──────────────┬─────────────────────┘
                       ▼
   effective attachments(session) = own + inherited (nearest folder outward, de-duplicated)
        │                       │                         │
 session_source_access   attached_files_block     SessionFilesService
 (agent tools, jobs)     (turn instructions)      (tree, content, tab pruning)
```

The chain comes from the shared source organization (`graph_source_placements`,
`graph_source_folders`), read with targeted queries, never the whole ledger.

**What the learner notices.** A folder's right-click menu gains **Files…** (desktop only), a dialog
that lists the folder's attachments with **+ Folder**, **+ File**, and a detach button. A session's
Files panel lists inherited roots under their own heading, **From {folder name}**, browsable and
openable but without detach.

**Non-obvious effects.** Attaching to a folder changes the instructions of every session below it,
so each one's next turn is uncached once (same as attaching to a session). Renaming a folder never
changes a prompt: the instruction lines carry only paths. Folder attachments are never synced; on
other devices folders show no **Files…** item, as session files are hidden there.

## Tasks

1. **Store.** Migration `0020_folder_files.sql`:
   `folder_files(folder_id TEXT PRIMARY KEY, attachments TEXT NOT NULL, updated_at TEXT NOT NULL)`.
   Regenerate `migrations.lock`. `FolderFilesStore` (`store/folder_files.py`): `get`, `save`
   (refuses when the folder does not exist), `delete_in_transaction(connection, folder_ids)`.
   `SessionFilesStore.inherited(session_id)` returns `InheritedPath(path, kind, folder_id,
   folder_name)` for the session's folder chain, nearest first, reading only the placement, the
   folders, and `folder_files`; rows of folders no longer in the organization are ignored.
2. **Effective roots.** One function builds own + inherited, de-duplicated by path, own first.
   `session_source_access`, `TurnService.attached_files_block`, and `SessionFilesService`
   (`list_tree`, `read_content`, viewer-state pruning, `detach`) use it. Code sessions never get
   inherited roots.
3. **Cleanup.** The organization actions `delete-folder` and `delete-folder-tree` delete the removed
   folders' `folder_files` rows in the same graph transaction.
4. **API** (desktop or verification mode only, like session files): `GET /api/files/folders/{id}`,
   `POST /api/files/folders/{id}/attachments` `{paths}`, `DELETE
   /api/files/folders/{id}/attachments?path=`; 404 for an unknown folder; same validation and
   64-path limit as sessions. `GET /api/files/sessions/{id}` gains `inherited`. Regenerate
   `schema.d.ts`.
5. **UI.** **Files…** in the folder menu opens the folder files dialog; after a change it fires a
   `folder-files-changed` window event. The Files panel shows **From {folder}** groups and
   refetches on `folder-files-changed`, `graph-changed`, and `sessions-changed`.
6. **Tests and verify.** Backend: inheritance through ancestors, a move changes access and the
   instructions, orphan rows ignored, cleanup on delete, code sessions excluded, API refusals.
   Vitest for the dialog and the panel's inherited group. Flow `folder-files-attach` (session
   area): attach a fake folder to a sidebar folder, open a session inside it, open a file from the
   inherited root.
