<script lang="ts">
	import { untrack } from 'svelte';
	import { MessageScroller as MessageScrollerPrimitive } from '@shadcn-svelte/primitives/message-scroller';
	import { getRowState, getRowWindow } from './row-window.js';
	import { cn } from '#lib/utils.js';

	/** A shell's height before its content was ever drawn. */
	const UNSEEN_HEIGHT = 160;

	let {
		ref = $bindable(null),
		class: className,
		scrollAnchor = false,
		children,
		...restProps
	}: MessageScrollerPrimitive.ItemProps = $props();
	const row = getRowState();
	const rowWindow = getRowWindow();
	// Derived, so a streamed delta does not re-run every row's effect.
	const kept = $derived(row?.().kept ?? false);
	let mounted = $state(untrack(() => !rowWindow || kept));
	let height = $state(UNSEEN_HEIGHT);

	// A row that stops being kept stays mounted until the window finds it far and unused.
	$effect.pre(() => {
		if (kept) mounted = true;
	});

	$effect(() => {
		if (!ref || !rowWindow) return;
		return rowWindow.add({
			element: ref,
			entryId: () => row?.().entryId,
			kept: () => kept,
			mounted: () => mounted,
			mount: () => (mounted = true),
			unmount: (last) => {
				height = last;
				mounted = false;
			}
		});
	});
</script>

<MessageScrollerPrimitive.Item
	bind:ref
	data-slot="message-scroller-item"
	data-unmounted={mounted ? undefined : ''}
	style={mounted ? undefined : `height: ${height}px`}
	{scrollAnchor}
	class={cn('min-w-0 shrink-0', className)}
	{...restProps}
>
	{#if mounted}{@render children?.()}{/if}
</MessageScrollerPrimitive.Item>
