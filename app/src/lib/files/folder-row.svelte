<script lang="ts">
	import { ChevronRight, Folder, FolderOpen, TriangleAlert } from '@lucide/svelte';
	import { cn } from '#lib/utils.js';
	import type { FolderCreation, NewEntryKind } from './folder-creation.svelte.js';
	import { directoryKey, type SessionFilesController } from './store.svelte.js';
	import TreeRowMenu from './tree-row-menu.svelte';

	let {
		files,
		creation,
		root,
		directory,
		name,
		depth,
		exists = true,
		isRoot = false,
		ondetach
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
		/** Adds destructive **Detach** to own attached root folders. */
		ondetach?: () => void;
	} = $props();
	const expanded = $derived(files.expanded.has(directoryKey(root, directory)));
	const canCreate = $derived(!!creation && exists);

	function create(kind: NewEntryKind) {
		creation?.start(root, directory, kind);
	}
</script>

<TreeRowMenu
	path={directory}
	{name}
	testId="folder-row"
	oncreate={canCreate ? create : undefined}
	{ondetach}
	keepFocusOnClose={Boolean(creation?.target)}
>
	<button
		type="button"
		class="flex min-h-8 min-w-0 flex-1 items-center gap-1 rounded-md py-1.5 pr-1.5 text-left text-[13px] leading-5 focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:outline-none focus-visible:ring-inset disabled:pointer-events-none disabled:opacity-60 coarse:min-h-11"
		style:padding-left="{depth * 12 + 6}px"
		disabled={!exists}
		aria-expanded={expanded}
		onclick={() => void files.toggleDir(root, directory)}
	>
		<ChevronRight
			class={cn(
				'size-3.5 shrink-0 text-muted-foreground/80 transition-transform',
				expanded && 'rotate-90'
			)}
			aria-hidden="true"
		/>
		{#if expanded}
			<FolderOpen class="mr-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
		{:else}
			<Folder class="mr-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
		{/if}
		<span class={cn('truncate', isRoot && 'font-medium')}>{name}</span>
	</button>
	{#if !exists}
		<span
			class="flex shrink-0 items-center gap-1 px-1 text-xs font-normal text-destructive"
			title="Missing on disk"
		>
			<TriangleAlert class="size-3.5 shrink-0" aria-hidden="true" />
			<span>Missing</span>
		</span>
	{/if}
</TreeRowMenu>
