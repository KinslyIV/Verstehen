<script lang="ts">
	import {
		ChevronDown,
		ChevronRight,
		Folder,
		LoaderCircle,
		TriangleAlert,
		X
	} from '@lucide/svelte';
	import type { Snippet } from 'svelte';
	import * as ContextMenu from '#lib/components/ui/context-menu/index.js';
	import CopyPathButton from './copy-path-button.svelte';
	import FileIcon from './file-icon.svelte';
	import { directoryKey, type SessionFilesController } from './store.svelte.js';
	import { previewKindFromPath } from './preview.js';
	import type { AttachedItem, InheritedItem, TreeEntry } from '#lib/api/client.js';

	let {
		files,
		oneditnote
	}: { files: SessionFilesController; oneditnote?: (path: string) => void } = $props();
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
	const rowClass =
		'flex min-w-0 flex-1 items-center gap-1.5 rounded-sm px-1.5 py-1 text-left text-xs hover:bg-accent';
	const hoverAction =
		'opacity-0 group-hover:opacity-100 focus-visible:opacity-100 coarse:opacity-100';
</script>

{#snippet noteMenu(path: string, kind: TreeEntry['preview'], row: Snippet)}
	{#if oneditnote && kind === 'markdown'}
		<ContextMenu.Root>
			<ContextMenu.Trigger class="flex min-w-0 flex-1">{@render row()}</ContextMenu.Trigger>
			<ContextMenu.Content data-testid="file-context-menu">
				<ContextMenu.Item onclick={() => oneditnote(path)}>Edit in Notes</ContextMenu.Item>
			</ContextMenu.Content>
		</ContextMenu.Root>
	{:else}
		{@render row()}
	{/if}
{/snippet}

{#snippet directoryRows(root: string, directory: string, depth: number, chain: string[])}
	{@const state = files.directories.get(directoryKey(root, directory))}
	{#if state?.status === 'loading'}
		<p
			class="flex items-center gap-1.5 py-1 text-xs text-muted-foreground"
			style:padding-left="{depth * 12 + 8}px"
		>
			<LoaderCircle class="size-3 animate-spin" aria-hidden="true" /> Loading…
		</p>
	{:else if state?.status === 'error'}
		<p role="alert" class="py-1 text-xs text-destructive" style:padding-left="{depth * 12 + 8}px">
			{state.message}
		</p>
	{:else if state?.status === 'ready'}
		{#each state.entries as entry (entry.path)}
			{@render entryRow(root, entry, depth, [...chain, directory])}
		{:else}
			<p class="py-1 text-xs text-muted-foreground" style:padding-left="{depth * 12 + 8}px">
				Empty
			</p>
		{/each}
	{/if}
{/snippet}

{#snippet entryRow(root: string, entry: TreeEntry, depth: number, chain: string[])}
	{#if entry.kind === 'folder'}
		<div class="group flex items-center" title={entry.path}>
			<button
				type="button"
				class={rowClass}
				style:padding-left="{depth * 12 + 6}px"
				aria-expanded={files.expanded.has(directoryKey(root, entry.path))}
				onclick={() => void files.toggleDir(root, entry.path)}
			>
				{#if files.expanded.has(directoryKey(root, entry.path))}<ChevronDown
						class="size-3 shrink-0"
						aria-hidden="true"
					/>{:else}<ChevronRight class="size-3 shrink-0" aria-hidden="true" />{/if}
				<Folder class="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
				<span class="truncate">{entry.name}</span>
			</button>
			<CopyPathButton path={entry.path} name={entry.name} class={hoverAction} />
		</div>
		{#if files.expanded.has(directoryKey(root, entry.path)) && !chain.includes(entry.path)}{@render directoryRows(
				root,
				entry.path,
				depth + 1,
				chain
			)}{/if}
	{:else}
		{@render fileRow(entry.path, entry.name, entry.preview, depth)}
	{/if}
{/snippet}

{#snippet fileRow(path: string, name: string, preview: TreeEntry['preview'], depth: number)}
	{@const kind = preview ?? previewKindFromPath(path)}
	<div class="group flex items-center">
		{#snippet row()}
			<button
				type="button"
				class="{rowClass} {files.activePath === path ? 'bg-accent text-foreground' : ''}"
				style:padding-left="{depth * 12 + 6}px"
				title={path}
				aria-current={files.activePath === path ? 'true' : undefined}
				onclick={() => files.openTab(path)}
			>
				<FileIcon {kind} />
				<span class="truncate">{name}</span>
			</button>
		{/snippet}
		{@render noteMenu(path, kind, row)}
		<CopyPathButton {path} {name} class={hoverAction} />
	</div>
{/snippet}

{#snippet attachedRow(item: AttachedItem, detachable: boolean)}
	<div class="group flex items-center" data-testid="attached-item" title={item.path}>
		{#if item.kind === 'folder'}
			<button
				type="button"
				class={rowClass}
				disabled={!item.exists}
				aria-expanded={files.expanded.has(directoryKey(item.path, item.path))}
				onclick={() => void files.toggleDir(item.path, item.path)}
			>
				{#if files.expanded.has(directoryKey(item.path, item.path))}<ChevronDown
						class="size-3 shrink-0"
						aria-hidden="true"
					/>{:else}<ChevronRight class="size-3 shrink-0" aria-hidden="true" />{/if}
				<Folder class="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
				<span class="truncate font-medium">{item.name}</span>
			</button>
		{:else}
			{#snippet row()}
				<button
					type="button"
					class="{rowClass} {files.activePath === item.path ? 'bg-accent text-foreground' : ''}"
					disabled={!item.exists}
					onclick={() => files.openTab(item.path)}
				>
					<FileIcon kind={item.preview} />
					<span class="truncate font-medium">{item.name}</span>
				</button>
			{/snippet}
			{@render noteMenu(item.path, item.exists ? item.preview : null, row)}
		{/if}
		{#if !item.exists}
			<span
				class="flex shrink-0 items-center gap-1 px-1 text-xs text-destructive"
				title="Missing on disk"
			>
				<TriangleAlert class="size-3" aria-hidden="true" /> Missing
			</span>
		{/if}
		<CopyPathButton path={item.path} name={item.name} class={hoverAction} />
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
	</div>
	{#if item.kind === 'folder' && files.expanded.has(directoryKey(item.path, item.path))}
		{@render directoryRows(item.path, item.path, 1, [])}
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
