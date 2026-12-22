<script lang="ts">
	import type { Snippet } from 'svelte';
	import { Check, Copy, Ellipsis, FilePenLine, FilePlus, FolderPlus, Unlink } from '@lucide/svelte';
	import * as ContextMenu from '#lib/components/ui/context-menu/index.js';
	import { pathClipboard } from './copy-path.svelte.js';
	import { cn } from '#lib/utils.js';
	import { openRowMenu } from '#lib/components/row-menu.js';
	import type { NewEntryKind } from './folder-creation.svelte.js';

	let {
		path,
		name,
		active = false,
		oneditnote,
		oncreate,
		ondetach,
		keepFocusOnClose = false,
		testId,
		children
	}: {
		path: string;
		name: string;
		active?: boolean;
		/** Adds **Edit in Notes** to Markdown files shown in the Files viewer. */
		oneditnote?: () => void;
		/** Adds **New note here** and **New folder here** to existing folders. */
		oncreate?: (kind: NewEntryKind) => void;
		/** Adds destructive **Detach** to own attached roots. */
		ondetach?: () => void;
		/** Keeps focus on an inline input opened from the menu instead of restoring it to the row. */
		keepFocusOnClose?: boolean;
		testId?: string;
		children: Snippet;
	} = $props();

	let menuOpen = $state(false);
	const clipboard = pathClipboard();
	const copied = $derived(clipboard.message === 'Copied');
</script>

<ContextMenu.Root bind:open={menuOpen}>
	<ContextMenu.Trigger
		data-testid={testId}
		title={path}
		class={cn(
			'group/row relative flex min-h-8 items-center rounded-md pr-1.5 transition-colors focus-within:pr-9 hover:bg-accent/70 hover:pr-9 coarse:min-h-11 coarse:pr-12',
			active && 'bg-accent font-medium text-foreground hover:bg-accent',
			menuOpen && 'bg-accent/70 pr-9'
		)}
	>
		{@render children()}
		{#if clipboard.message}
			<span
				role="status"
				data-testid="copy-path-feedback"
				class={cn(
					'flex shrink-0 items-center gap-1 px-1 text-xs font-normal',
					copied ? 'text-success' : 'text-destructive'
				)}
			>
				{#if copied}<Check class="size-3.5 shrink-0" aria-hidden="true" />{/if}
				<span>{clipboard.message}</span>
			</span>
		{/if}
		<button
			type="button"
			data-testid="tree-row-menu"
			aria-label="More actions for {name}"
			aria-haspopup="menu"
			aria-expanded={menuOpen}
			class={cn(
				'absolute top-1/2 right-0 flex size-8 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground opacity-0 transition-opacity group-focus-within/row:opacity-100 group-hover/row:opacity-100 hover:bg-accent hover:text-foreground focus-visible:opacity-100 focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:outline-none focus-visible:ring-inset coarse:size-11 coarse:opacity-100',
				menuOpen && 'text-foreground opacity-100'
			)}
			onclick={openRowMenu}
		>
			<Ellipsis class="size-4" aria-hidden="true" />
		</button>
	</ContextMenu.Trigger>
	<ContextMenu.Content
		data-testid="file-context-menu"
		onCloseAutoFocus={(event) => {
			if (keepFocusOnClose) event.preventDefault();
		}}
	>
		{#if oneditnote}
			<ContextMenu.Item onclick={oneditnote}>
				<FilePenLine class="size-3.5 text-muted-foreground" aria-hidden="true" />
				Edit in Notes
			</ContextMenu.Item>
		{/if}
		{#if oncreate}
			<ContextMenu.Item onclick={() => oncreate('note')}>
				<FilePlus class="size-3.5 text-muted-foreground" aria-hidden="true" />
				New note here
			</ContextMenu.Item>
			<ContextMenu.Item onclick={() => oncreate('folder')}>
				<FolderPlus class="size-3.5 text-muted-foreground" aria-hidden="true" />
				New folder here
			</ContextMenu.Item>
		{/if}
		<ContextMenu.Item onclick={() => void clipboard.copy(path)}>
			{#if copied}
				<Check class="size-3.5 text-success" aria-hidden="true" />
			{:else}
				<Copy class="size-3.5 text-muted-foreground" aria-hidden="true" />
			{/if}
			Copy path
		</ContextMenu.Item>
		{#if ondetach}
			<ContextMenu.Separator />
			<ContextMenu.Item variant="destructive" onclick={ondetach}>
				<Unlink class="size-3.5" aria-hidden="true" />
				Detach
			</ContextMenu.Item>
		{/if}
	</ContextMenu.Content>
</ContextMenu.Root>
