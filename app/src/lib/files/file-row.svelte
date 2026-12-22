<script lang="ts">
	import { TriangleAlert } from '@lucide/svelte';
	import type { PreviewKind } from '#lib/api/client.js';
	import { cn } from '#lib/utils.js';
	import FileIcon from './file-icon.svelte';
	import TreeRowMenu from './tree-row-menu.svelte';

	let {
		path,
		name,
		kind,
		depth,
		active,
		disabled = false,
		missing = false,
		isRoot = false,
		onopen,
		oneditnote,
		ondetach
	}: {
		path: string;
		name: string;
		kind: PreviewKind | null | undefined;
		depth: number;
		active: boolean;
		disabled?: boolean;
		missing?: boolean;
		isRoot?: boolean;
		onopen: (path: string) => void;
		/** Adds **Edit in Notes** to Markdown files shown in the Files viewer. */
		oneditnote?: (path: string) => void;
		/** Adds destructive **Detach** to own attached root files. */
		ondetach?: () => void;
	} = $props();
</script>

<TreeRowMenu
	{path}
	{name}
	{active}
	testId="file-row"
	oneditnote={oneditnote && kind === 'markdown' && !disabled ? () => oneditnote(path) : undefined}
	{ondetach}
>
	<button
		type="button"
		class="flex min-h-8 min-w-0 flex-1 items-center gap-1.5 rounded-md py-1.5 pr-1.5 text-left text-[13px] leading-5 focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:outline-none focus-visible:ring-inset disabled:pointer-events-none disabled:opacity-60 coarse:min-h-11"
		style:padding-left="{depth * 12 + 24}px"
		{disabled}
		aria-current={active ? 'true' : undefined}
		onclick={() => onopen(path)}
	>
		<FileIcon {kind} class={active ? 'text-foreground' : undefined} />
		<span class={cn('truncate', isRoot && 'font-medium')}>{name}</span>
	</button>
	{#if missing}
		<span
			class="flex shrink-0 items-center gap-1 px-1 text-xs font-normal text-destructive"
			title="Missing on disk"
		>
			<TriangleAlert class="size-3.5 shrink-0" aria-hidden="true" />
			<span>Missing</span>
		</span>
	{/if}
</TreeRowMenu>
