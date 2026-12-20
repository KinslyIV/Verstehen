<script lang="ts">
	import { ChevronDown, ChevronRight, FilePlus, Folder, FolderPlus } from '@lucide/svelte';
	import type { Snippet } from 'svelte';
	import * as ContextMenu from '#lib/components/ui/context-menu/index.js';
	import { cn } from '#lib/utils.js';
	import CopyPathButton from './copy-path-button.svelte';
	import type { FolderCreation, NewEntryKind } from './folder-creation.svelte.js';
	import { directoryKey, type SessionFilesController } from './store.svelte.js';

	let {
		files,
		creation,
		root,
		directory,
		name,
		depth,
		exists = true,
		isRoot = false,
		trailing
	}: {
		files: SessionFilesController;
		/** Offers **New note** and **New folder** inside this folder when set. */
		creation?: FolderCreation;
		root: string;
		directory: string;
		name: string;
		depth: number;
		exists?: boolean;
		isRoot?: boolean;
		trailing?: Snippet;
	} = $props();
	const expanded = $derived(files.expanded.has(directoryKey(root, directory)));
	const canCreate = $derived(!!creation && exists);
	const hoverAction =
		'inline-flex shrink-0 items-center justify-center rounded-sm p-1 text-muted-foreground opacity-0 group-hover:opacity-100 hover:bg-accent hover:text-foreground focus-visible:opacity-100 coarse:size-11 coarse:opacity-100';

	function create(kind: NewEntryKind) {
		creation?.start(root, directory, kind);
	}
</script>

{#snippet row()}
	<button
		type="button"
		class="flex min-w-0 flex-1 items-center gap-1.5 rounded-sm px-1.5 py-1 text-left text-xs hover:bg-accent"
		style:padding-left="{depth * 12 + 6}px"
		disabled={!exists}
		aria-expanded={expanded}
		onclick={() => void files.toggleDir(root, directory)}
	>
		{#if expanded}<ChevronDown class="size-3 shrink-0" aria-hidden="true" />{:else}<ChevronRight
				class="size-3 shrink-0"
				aria-hidden="true"
			/>{/if}
		<Folder class="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
		<span class={cn('truncate', isRoot && 'font-medium')}>{name}</span>
	</button>
{/snippet}

<div class="group flex items-center" title={directory} data-testid="folder-row">
	{#if canCreate}
		<ContextMenu.Root>
			<ContextMenu.Trigger class="flex min-w-0 flex-1">{@render row()}</ContextMenu.Trigger>
			<ContextMenu.Content
				data-testid="file-context-menu"
				onCloseAutoFocus={(event) => {
					if (creation?.target) event.preventDefault();
				}}
			>
				<ContextMenu.Item onclick={() => create('note')}>New note here</ContextMenu.Item>
				<ContextMenu.Item onclick={() => create('folder')}>New folder here</ContextMenu.Item>
			</ContextMenu.Content>
		</ContextMenu.Root>
		<button
			type="button"
			class={hoverAction}
			aria-label="New note in {name}"
			title="New note"
			onclick={() => create('note')}
		>
			<FilePlus class="size-3" aria-hidden="true" />
		</button>
		<button
			type="button"
			class={hoverAction}
			aria-label="New folder in {name}"
			title="New folder"
			onclick={() => create('folder')}
		>
			<FolderPlus class="size-3" aria-hidden="true" />
		</button>
	{:else}
		{@render row()}
	{/if}
	<CopyPathButton
		path={directory}
		{name}
		class="opacity-0 group-hover:opacity-100 focus-visible:opacity-100 coarse:opacity-100"
	/>
	{@render trailing?.()}
</div>
