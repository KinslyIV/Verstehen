<script lang="ts">
	import { onMount } from 'svelte';
	import { FolderInput, FolderOpen, FolderSync } from '@lucide/svelte';
	import {
		getNotesCollection,
		moveNotesFolder,
		pickSessionFolder,
		showNotesFolder,
		useNotesFolder,
		type NotesCollectionInfo
	} from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import {
		refreshNotesFolders,
		reloadOpenNotes,
		remapFolderNotePaths,
		settleOpenNotes
	} from '#lib/files/notes.svelte.js';

	let collection = $state<NotesCollectionInfo>();
	let moveTarget = $state<string | null>(null);
	let busy = $state(false);
	let error = $state<string | null>(null);
	let status = $state<string | null>(null);

	const messageOf = (cause: unknown) => (cause instanceof Error ? cause.message : String(cause));

	onMount(() => {
		getNotesCollection()
			.then((info) => (collection = info))
			.catch((cause) => (error = messageOf(cause)));
	});

	async function run(action: () => Promise<void>) {
		busy = true;
		error = null;
		status = null;
		try {
			await action();
		} catch (cause) {
			error = messageOf(cause);
		} finally {
			busy = false;
		}
	}

	function adopt(info: NotesCollectionInfo, message: string, refresh: () => void) {
		collection = info;
		status = info.warning ?? message;
		refresh();
	}

	const openFolder = () => run(() => showNotesFolder());

	const chooseExisting = () =>
		run(async () => {
			moveTarget = null;
			const path = await pickSessionFolder();
			if (path)
				adopt(await useNotesFolder(path), `Notes are now kept in ${path}.`, refreshNotesFolders);
		});

	const chooseMoveTarget = () =>
		run(async () => {
			moveTarget = await pickSessionFolder();
		});

	const confirmMove = () =>
		run(async () => {
			const target = moveTarget;
			if (!target) return;
			if (!(await settleOpenNotes())) {
				error = 'Save or resolve your open notes before moving them.';
				return;
			}
			const previousPath = collection?.path;
			moveTarget = null;
			const moved = await moveNotesFolder(target);
			if (previousPath) remapFolderNotePaths(previousPath, moved.path);
			adopt(moved, `Your notes were moved to ${target}.`, reloadOpenNotes);
		});
</script>

<div class="mt-6 space-y-4" data-testid="settings-notes">
	<div class="space-y-3 rounded-xl border bg-card p-4">
		<div>
			<h3 class="text-sm font-medium">Notes folder</h3>
			<p class="text-sm text-muted-foreground">
				My notes in the Notes tab are Markdown files here, on this computer only. Your tutor doesn't
				read them.
			</p>
		</div>
		<p
			class="truncate rounded-md bg-muted px-2 py-1.5 font-mono text-xs"
			title={collection?.path}
			data-testid="notes-folder-path"
		>
			{collection?.path ?? 'Loading…'}{collection?.is_default ? ' (default)' : ''}
		</p>
		<div class="flex flex-wrap gap-2">
			<Button variant="outline" size="sm" disabled={!collection || busy} onclick={openFolder}>
				<FolderOpen aria-hidden="true" />Open folder
			</Button>
			<Button variant="outline" size="sm" disabled={!collection || busy} onclick={chooseMoveTarget}>
				<FolderSync aria-hidden="true" />Move existing notes
			</Button>
			<Button variant="outline" size="sm" disabled={!collection || busy} onclick={chooseExisting}>
				<FolderInput aria-hidden="true" />Use existing folder
			</Button>
		</div>
		{#if moveTarget && collection}
			<div
				role="alertdialog"
				aria-label="Move notes"
				class="space-y-2 rounded-lg border bg-background p-3 text-sm"
				data-testid="notes-move-confirm"
			>
				<p class="font-medium">Move all files and folders, including unrelated files?</p>
				<dl class="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs">
					<dt class="text-muted-foreground">From</dt>
					<dd class="font-mono wrap-anywhere">{collection.path}</dd>
					<dt class="text-muted-foreground">To</dt>
					<dd class="font-mono wrap-anywhere">{moveTarget}</dd>
				</dl>
				<p>
					The original folder will be removed. Open notes follow the move. Attachments and links to
					the old location may stop working.
				</p>
				<div class="flex gap-2">
					<Button size="sm" disabled={busy} onclick={confirmMove}>Move notes</Button>
					<Button variant="outline" size="sm" disabled={busy} onclick={() => (moveTarget = null)}>
						Cancel
					</Button>
				</div>
			</div>
		{/if}
		{#if error}
			<p role="alert" class="text-sm text-destructive">{error}</p>
		{:else if status}
			<p role="status" class="text-sm text-muted-foreground" data-testid="notes-folder-status">
				{status}
			</p>
		{/if}
	</div>
</div>
