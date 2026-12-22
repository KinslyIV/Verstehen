<script lang="ts">
	import type { AttachedItem } from '#lib/api/client.js';
	import FileRow from './file-row.svelte';
	import FolderEntries from './folder-entries.svelte';
	import { FolderCreation } from './folder-creation.svelte.js';
	import FolderRow from './folder-row.svelte';
	import type { SessionNotesController } from './notes.svelte.js';
	import { directoryKey, type SessionFilesController } from './store.svelte.js';

	let { files, notes }: { files: SessionFilesController; notes: SessionNotesController } = $props();
	const open = (path: string) => void notes.open(path);
	const creation = $derived(new FolderCreation(files, open));
	const attached = $derived(
		[...files.attachments, ...files.inherited].filter(
			(item, index, all) =>
				(item.kind === 'folder' || item.preview === 'markdown') &&
				all.findIndex((other) => other.path === item.path) === index
		)
	);

	let openedCollection: string | null = null;

	$effect(() => {
		const root = files.collection;
		if (!root || root === openedCollection) return;
		openedCollection = root;
		if (!files.expanded.has(directoryKey(root, root))) void files.toggleDir(root, root);
	});
</script>

{#snippet folderRoot(root: string, name: string, exists: boolean)}
	<FolderRow {files} {creation} {root} directory={root} {name} depth={0} {exists} isRoot />
	{#if files.expanded.has(directoryKey(root, root))}
		<FolderEntries
			{files}
			{creation}
			{root}
			directory={root}
			depth={1}
			markdownOnly
			activePath={notes.activePath}
			onopen={open}
		/>
	{/if}
{/snippet}

{#snippet attachedRoot(item: AttachedItem)}
	{#if item.kind === 'folder'}
		{@render folderRoot(item.path, item.name, item.exists)}
	{:else}
		<FileRow
			path={item.path}
			name={item.name}
			kind="markdown"
			depth={0}
			active={notes.activePath === item.path}
			disabled={!item.exists}
			isRoot
			onopen={open}
		/>
	{/if}
{/snippet}

<nav class="flex flex-col gap-0.5 p-1.5" aria-label="Notes folders" data-testid="notes-tree">
	{#if files.collection}
		{@render folderRoot(files.collection, 'My notes', true)}
	{/if}
	{#if attached.length}
		<p class="truncate px-1.5 pt-2 text-[11px] font-medium text-muted-foreground">
			{files.owner.kind === 'folder' ? 'Folder files' : 'Session files'}
		</p>
		{#each attached as item (item.path)}
			{@render attachedRoot(item)}
		{/each}
	{/if}
</nav>
