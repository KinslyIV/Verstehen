<script lang="ts">
	import { MessageScroller as MessageScrollerPrimitive } from '@shadcn-svelte/primitives/message-scroller';
	import { getRowState } from './deferred.js';
	import { cn } from '#lib/utils.js';

	let {
		ref = $bindable(null),
		class: className,
		scrollAnchor = false,
		children,
		...restProps
	}: MessageScrollerPrimitive.ItemProps = $props();
	const row = getRowState();
</script>

<MessageScrollerPrimitive.Item
	bind:ref
	data-slot="message-scroller-item"
	data-entry-id={row?.().entryId}
	data-waiting={row?.().deferred ? '' : undefined}
	aria-live={row?.().quiet ? 'off' : undefined}
	{scrollAnchor}
	class={cn(
		'min-w-0 shrink-0 [contain-intrinsic-size:auto_10rem]',
		!row?.().eager && '[content-visibility:auto]',
		row?.().deferred && 'min-h-40',
		className
	)}
	{...restProps}
>
	{#if !row?.().deferred}{@render children?.()}{/if}
</MessageScrollerPrimitive.Item>
