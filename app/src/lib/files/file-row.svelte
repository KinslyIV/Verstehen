<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { PreviewKind } from '#lib/api/client.js';
	import * as ContextMenu from '#lib/components/ui/context-menu/index.js';
	import { cn } from '#lib/utils.js';
	import CopyPathButton from './copy-path-button.svelte';
	import FileIcon from './file-icon.svelte';

	let {
		path,
		name,
		kind,
		depth,
		active,
		disabled = false,
		isRoot = false,
		onopen,
		oneditnote,
		trailing
	}: {
		path: string;
		name: string;
		kind: PreviewKind | null | undefined;
		depth: number;
		active: boolean;
		disabled?: boolean;
		isRoot?: boolean;
		onopen: (path: string) => void;
		/** Adds **Edit in Notes** to Markdown files shown in the Files viewer. */
		oneditnote?: (path: string) => void;
		trailing?: Snippet;
	} = $props();
</script>

{#snippet row()}
	<button
		type="button"
		class={cn(
			'flex min-w-0 flex-1 items-center gap-1.5 rounded-sm px-1.5 py-1 text-left text-xs hover:bg-accent',
			active && 'bg-accent text-foreground'
		)}
		style:padding-left="{depth * 12 + 6}px"
		title={path}
		{disabled}
		aria-current={active ? 'true' : undefined}
		onclick={() => onopen(path)}
	>
		<FileIcon {kind} />
		<span class={cn('truncate', isRoot && 'font-medium')}>{name}</span>
	</button>
{/snippet}

<div class="group flex items-center" data-testid="file-row">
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
	<CopyPathButton
		{path}
		{name}
		class="opacity-0 group-hover:opacity-100 focus-visible:opacity-100 coarse:opacity-100"
	/>
	{@render trailing?.()}
</div>
