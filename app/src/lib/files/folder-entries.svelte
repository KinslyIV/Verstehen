<script lang="ts">
	import { Folder, LoaderCircle } from '@lucide/svelte';
	import type { TreeEntry } from '#lib/api/client.js';
	import FileIcon from './file-icon.svelte';
	import FileRow from './file-row.svelte';
	import FolderEntries from './folder-entries.svelte';
	import type { FolderCreation } from './folder-creation.svelte.js';
	import FolderRow from './folder-row.svelte';
	import { previewKindFromPath } from './preview.js';
	import { directoryKey, type SessionFilesController } from './store.svelte.js';

	let {
		files,
		creation,
		root,
		directory,
		depth,
		chain = [],
		markdownOnly = false,
		activePath,
		onopen,
		oneditnote
	}: {
		files: SessionFilesController;
		creation?: FolderCreation;
		root: string;
		directory: string;
		depth: number;
		/** The folders above this one, so a folder that links back to them is not opened again. */
		chain?: string[];
		/** Lists folders and Markdown files only, as Notes does. */
		markdownOnly?: boolean;
		activePath: string | null;
		onopen: (path: string) => void;
		oneditnote?: (path: string) => void;
	} = $props();
	const listing = $derived(files.directories.get(directoryKey(root, directory)));
	const shown = (entry: TreeEntry) =>
		!markdownOnly ||
		entry.kind === 'folder' ||
		(entry.preview ?? previewKindFromPath(entry.path)) === 'markdown';
	const entries = $derived(listing?.status === 'ready' ? listing.entries.filter(shown) : []);
	const creatingHere = $derived(!!creation?.isIn(root, directory));
	const indent = $derived(`${depth * 12 + 24}px`);

	async function commit(input: HTMLInputElement) {
		if (!(await creation?.commit())) input.focus();
	}
</script>

{#if creation && creatingHere}
	<div class="py-0.5" data-testid="new-entry-row">
		<div
			class="flex min-h-8 items-center gap-1.5 rounded-md bg-accent/60 pr-2 ring-1 ring-ring/50 coarse:min-h-11"
			style:padding-left={indent}
		>
			{#if creation.target?.kind === 'folder'}
				<Folder class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
			{:else}
				<FileIcon kind="markdown" />
			{/if}
			<input
				bind:value={creation.name}
				{@attach (input) => input.focus()}
				data-testid="new-entry-input"
				aria-label={creation.target?.kind === 'folder' ? 'New folder name' : 'New note name'}
				placeholder={creation.target?.kind === 'folder' ? 'Folder name' : 'note.md'}
				class="block h-5 w-full min-w-0 border-0 bg-transparent p-0 text-[13px] leading-5 shadow-none outline-none focus:ring-0"
				onblur={(event) => void commit(event.currentTarget)}
				onkeydown={(event) => {
					if (event.key === 'Escape') {
						event.preventDefault();
						event.stopPropagation();
						creation.cancel();
					} else if (event.key === 'Enter') {
						event.preventDefault();
						event.stopPropagation();
						void commit(event.currentTarget);
					}
				}}
			/>
		</div>
		{#if creation.error}
			<p role="alert" class="mt-1 text-xs text-destructive" style:padding-left={indent}>
				{creation.error}
			</p>
		{/if}
	</div>
{/if}
{#if listing?.status === 'loading'}
	<p
		class="flex items-center gap-1.5 py-1.5 text-xs text-muted-foreground"
		style:padding-left={indent}
	>
		<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" /> Loading…
	</p>
{:else if listing?.status === 'error'}
	<p role="alert" class="py-1.5 text-xs text-destructive" style:padding-left={indent}>
		{listing.message}
	</p>
{:else if listing?.status === 'ready'}
	{#each entries as entry (entry.path)}
		{#if entry.kind === 'folder'}
			<FolderRow {files} {creation} {root} directory={entry.path} name={entry.name} {depth} />
			{#if files.expanded.has(directoryKey(root, entry.path)) && !chain.includes(entry.path)}
				<FolderEntries
					{files}
					{creation}
					{root}
					directory={entry.path}
					depth={depth + 1}
					chain={[...chain, directory]}
					{markdownOnly}
					{activePath}
					{onopen}
					{oneditnote}
				/>
			{/if}
		{:else}
			<FileRow
				path={entry.path}
				name={entry.name}
				kind={entry.preview ?? previewKindFromPath(entry.path)}
				{depth}
				active={activePath === entry.path}
				{onopen}
				{oneditnote}
			/>
		{/if}
	{:else}
		{#if !creatingHere}
			<p class="py-1.5 text-xs text-muted-foreground" style:padding-left={indent}>Empty</p>
		{/if}
	{/each}
{/if}
