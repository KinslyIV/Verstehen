<script lang="ts">
	import { TriangleAlert, X } from '@lucide/svelte';
	import type { AttachedItem, InheritedItem } from '#lib/api/client.js';
	import FileRow from './file-row.svelte';
	import FolderEntries from './folder-entries.svelte';
	import { FolderCreation } from './folder-creation.svelte.js';
	import FolderRow from './folder-row.svelte';
	import { directoryKey, type SessionFilesController } from './store.svelte.js';

	let {
		files,
		oneditnote
	}: { files: SessionFilesController; oneditnote?: (path: string) => void } = $props();
	const creation = $derived(oneditnote ? new FolderCreation(files, oneditnote) : undefined);
	const groups = $derived(
		files.inherited.reduce<{ folderId: string; name: string; items: InheritedItem[] }[]>(
			(found, item) => {
				const group = found.find((candidate) => candidate.folderId === item.folder_id);
				if (group) group.items.push(item);
				else found.push({ folderId: item.folder_id, name: item.folder_name, items: [item] });
				return found;
			},
			[]
		)
	);
	const hoverAction =
		'opacity-0 group-hover:opacity-100 focus-visible:opacity-100 coarse:opacity-100';
	const open = (path: string) => files.openTab(path);
</script>

{#snippet rootStatus(item: AttachedItem, detachable: boolean)}
	{#if !item.exists}
		<span
			class="flex shrink-0 items-center gap-1 px-1 text-xs text-destructive"
			title="Missing on disk"
		>
			<TriangleAlert class="size-3" aria-hidden="true" /> Missing
		</span>
	{/if}
	{#if detachable}
		<button
			type="button"
			class="inline-flex shrink-0 items-center justify-center rounded-sm p-1 text-muted-foreground {hoverAction} hover:bg-accent hover:text-foreground coarse:size-11"
			aria-label="Detach {item.name}"
			onclick={() => void files.detach(item.path)}
		>
			<X class="size-3" aria-hidden="true" />
		</button>
	{/if}
{/snippet}

{#snippet attachedRow(item: AttachedItem, detachable: boolean)}
	<div data-testid="attached-item" title={item.path}>
		{#if item.kind === 'folder'}
			<FolderRow
				{files}
				{creation}
				root={item.path}
				directory={item.path}
				name={item.name}
				depth={0}
				exists={item.exists}
				isRoot
			>
				{#snippet trailing()}{@render rootStatus(item, detachable)}{/snippet}
			</FolderRow>
		{:else}
			<FileRow
				path={item.path}
				name={item.name}
				kind={item.exists ? item.preview : null}
				depth={0}
				active={files.activePath === item.path}
				disabled={!item.exists}
				isRoot
				onopen={open}
				{oneditnote}
			>
				{#snippet trailing()}{@render rootStatus(item, detachable)}{/snippet}
			</FileRow>
		{/if}
	</div>
	{#if item.kind === 'folder' && files.expanded.has(directoryKey(item.path, item.path))}
		<FolderEntries
			{files}
			{creation}
			root={item.path}
			directory={item.path}
			depth={1}
			activePath={files.activePath}
			onopen={open}
			{oneditnote}
		/>
	{/if}
{/snippet}

<nav class="flex flex-col gap-0.5 p-1.5" aria-label="Attached files" data-testid="file-tree">
	{#each files.attachments as item (item.path)}
		{@render attachedRow(item, true)}
	{/each}
	{#each groups as group (group.folderId)}
		<p
			class="truncate px-1.5 pt-2 text-[11px] font-medium text-muted-foreground"
			data-testid="inherited-group"
		>
			From {group.name}
		</p>
		{#each group.items as item (item.path)}
			{@render attachedRow(item, false)}
		{/each}
	{/each}
</nav>
